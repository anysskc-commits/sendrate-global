#!/usr/bin/env python3
"""Fetch published provider exchange rates and fees for every covered corridor.

Builds on scripts/fetch_gulf_rates.py, which still produces the Gulf -> Nepal
rates exactly as before (web/data/gulf-rates.json). This script reuses those
same page downloads and writes the global board to web/data/published-rates.json,
mirrored to docs/data/published-rates.json.

Rules:
  * robots.txt is checked before every request; identifiable User-Agent
  * every rate must be within 5% of a free reference rate
    (Nepal Rastra Bank for NPR, otherwise ExchangeRate-API, Frankfurter or Bank of Canada)
  * fees are only recorded when the provider itself publishes them
"""
import argparse
import datetime as dt
import json
import math
import re
import sys
import time
from pathlib import Path
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_gulf_rates as G
import admin_approval as A  # noqa: E402
import quote_model as QM  # noqa: E402

from fetch_gulf_rates import (  # noqa: E402
    ParseError, clean, iso, parse_iso, page_text, tables, table_with, local_time, find_time, load_json,
)

ROOT = G.ROOT
OUT = ROOT / "web" / "data" / "published-rates.json"
MIRROR = ROOT / "docs" / "data" / "published-rates.json"
LABEL = "Published exchange rates · fees shown where the provider publishes them · not a live executable quote"

COUNTRIES = dict(G.COUNTRIES)
COUNTRIES.update({
    "JP": ("Japan", "JPY", 9),
    "KR": ("South Korea", "KRW", 9),
    "MY": ("Malaysia", "MYR", 8),
    "GB": ("United Kingdom", "GBP", 0),
    "AU": ("Australia", "AUD", 11),
    "US": ("United States", "USD", -5),
})

ER_API = "https://open.er-api.com/v6/latest/USD"
FRANKFURTER_API = "https://api.frankfurter.dev/v2/rates?base=USD"
BOC_API = "https://www.bankofcanada.ca/valet/observations/group/FX_RATES_DAILY/json?recent=1"

# Currency names and country names used on pages that do not print ISO codes.
NAMES = {
    "INDIAN RUPEE": "INR", "SRILANKAN RUPEE": "LKR", "SRI LANKAN RUPEE": "LKR", "PHILIPPINE PESO": "PHP",
    "PAKISTAN RUPEE": "PKR", "PAKISTANI RUPEE": "PKR", "INDONESIAN RUPIAH": "IDR", "BANGLADESH TAKA": "BDT",
    "BANGLADESHI TAKA": "BDT", "NEPAL RUPEE": "NPR", "NEPALESE RUPEE": "NPR", "EURO": "EUR",
    "GREAT BRITISH POUND": "GBP", "CANADIAN DOLLOR": "CAD", "CANADIAN DOLLAR": "CAD", "SWISS FRANC": "CHF",
    "UNITED STATES DOLLOR": "USD", "UNITED STATES DOLLAR": "USD", "EGYPTIAN POUND": "EGP",
    "SAUDI ARABIA": "SAR", "UAE": "AED", "USA": "USD", "UNITED KINGDOM": "GBP", "INDIA": "INR",
    "BANGLADESH": "BDT", "PAKISTAN": "PKR", "PHILIPPINES": "PHP", "NEPAL": "NPR", "SRI LANKA": "LKR",
    "THAILAND": "THB", "SINGAPORE": "SGD", "MALAYSIA": "MYR", "BAHRAIN": "BHD", "KUWAIT": "KWD",
    "QATAR": "QAR", "TANZANIA": "TZS", "KENYA": "KES", "INDONESIA": "IDR", "EGYPT": "EGP",
    "CHINA": "CNY", "HONG KONG": "HKD", "JAPAN": "JPY", "SOUTH KOREA": "KRW", "VIETNAM": "VND",
    "SRI LANKA RUPEE": "LKR", "PHILIPPINESS": "PHP",
}
ALIASES = {"PAK": "PKR"}


def rate_num(s):
    """Positive decimal with full precision (small rates such as JPY -> USD)."""
    if isinstance(s, bool) or s is None:
        raise ParseError("missing rate")
    if isinstance(s, (int, float)):
        v = float(s)
    else:
        t = clean(str(s)).replace(",", "")
        if not re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)", t):
            raise ParseError(f"not a number: {t[:40]!r}")
        v = float(t)
    if not math.isfinite(v) or v <= 0:
        raise ParseError("non-positive rate")
    return float(f"{v:.8g}")


def money(s):
    """Non-negative amount, allowing zero fees."""
    if isinstance(s, bool) or s is None:
        raise ParseError("missing amount")
    if isinstance(s, (int, float)):
        v = float(s)
    else:
        t = clean(str(s)).replace(",", "")
        if not re.fullmatch(r"\d+(?:\.\d+)?", t):
            raise ParseError(f"not an amount: {t[:40]!r}")
        v = float(t)
    if not math.isfinite(v) or v < 0:
        raise ParseError("invalid amount")
    return v


def code_of(s):
    s = clean(s).upper()
    s = ALIASES.get(s, s)
    if s in NAMES:
        return NAMES[s]
    return s if re.fullmatch(r"[A-Z]{3}", s) else None


def collect(pairs):
    """[(currency, raw rate, publishedAt)] -> {currency: (rate, publishedAt)}; drops bad or conflicting rows."""
    out, bad = {}, set()
    for cur, raw, when in pairs:
        cur = code_of(cur) if isinstance(cur, str) else None
        if not cur:
            continue
        try:
            r = rate_num(raw)
        except ParseError:
            continue
        if cur in out and out[cur][0] != r:
            bad.add(cur)
        out.setdefault(cur, (r, when))
    for cur in bad:
        out.pop(cur, None)
    if not out:
        raise ParseError("no rates found")
    return out


def between(text, start, end=None):
    i = text.find(start)
    if i < 0:
        raise ParseError(f"section {start!r} not found")
    j = text.find(end, i + len(start)) if end else -1
    return text[i:j] if j > 0 else text[i:]


# ---------------------------------------------------------------- Gulf multi-currency parsers
# Each returns {destination currency: (rate, publishedAt)}.

def g_global(doc):
    text = page_text(doc)
    i = text.lower().find("last updated:")
    if i < 0:
        raise ParseError("rate board not found")
    board = text[i:]
    when = find_time(r"Last updated:\s*([A-Za-z]+ \d{1,2}, \d{4}, \d{1,2}:\d{2} [AP]M)", board, "%B %d, %Y, %I:%M %p", 3)
    return collect((c, r, when) for c, r in re.findall(r"\b([A-Z]{3})\s*/\s*QAR\s+(\d+(?:\.\d+)?)\b", board))


def g_national(doc):
    rows = table_with(doc, ["FLAG", "COUNTRY", "Currency", "FCY-BUY", "FCY-SELL", "Transfer Rate"])
    return collect((r[2], r[5], None) for r in rows if len(r) == 6)


def g_city(doc):
    rows = table_with(doc, ["Country", "Currency", "Remittance", "Forex"])
    when = find_time(r"Last updated On:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", page_text(doc), "%Y-%m-%d %H:%M:%S", 3)
    return collect((r[1], r[2], when) for r in rows if len(r) == 5)


def g_alzaman(doc):
    rows = table_with(doc, ["CURRENCY NAME", "BUY RATE", "SELL RATE", "TT SELL RATE"])
    return collect((r[0], r[3], None) for r in rows if len(r) == 4)


def g_federal(doc):
    text = page_text(doc)
    if "Money transfer rate" not in text:
        raise ParseError("transfer-rate label missing")
    m = re.search(r"Today.s Rate 1\.00 AED", text)
    if not m:
        raise ParseError("rate board not found")
    seg = text[m.start():]
    k = seg.find("Our Services")
    seg = seg[:k] if k > 0 else seg[:2000]
    return collect((c, r, None) for r, c in re.findall(r"[A-Z][A-Z ]+?\s(\d+(?:\.\d+)?)\s([A-Z]{3})\b", seg))


def g_sharaf(doc):
    text = page_text(doc)
    if "1 AED equals" not in text:
        raise ParseError("rate basis missing")
    i = text.find("1 AED equals")
    seg = text[i:]
    k = seg.find("View All")
    seg = seg[:k] if k > 0 else seg
    return collect((c, r, None) for c, r, c2 in re.findall(r"\b([A-Z]{3}) - [A-Z][A-Z .']*?\s(\d+(?:\.\d+)?)\s([A-Z]{3})\b", seg) if c == c2)


def g_multinet(doc):
    rows = table_with(doc, ["CF", "CODE", "T.T RATE", "FC BUY", "FC SELL"])
    return collect((r[1], r[2], None) for r in rows if len(r) == 5)


def g_progoti(doc):
    if "Bank Transfer Rate" not in page_text(doc):
        raise ParseError("transfer-rate label missing")
    rows = table_with(doc, ["Country", "Currency", "Rate (1 AED)"])
    pairs = []
    for r in rows:
        m = re.match(r"1 AED =\s*(\d+(?:\.\d+)?)\b", r[2]) if len(r) == 3 else None
        if m:
            pairs.append((r[1], m.group(1), None))
    return collect(pairs)


def g_hadi(doc):
    text = page_text(doc)
    if "Money Transfer Rate" not in text:
        raise ParseError("transfer-rate label missing")
    m = re.search(r"Today.s Exchange Rates", text)
    if not m:
        raise ParseError("rate board not found")
    seg = text[m.end():]
    k = seg.find("Rates are indicative")
    seg = seg[:k] if k > 0 else seg[:1000]
    return collect((c, r, None) for r, c in re.findall(r"(\d+(?:\.\d+)?)\s([A-Z]{3})\b", seg))


def g_onyx(doc):
    text = page_text(doc)
    seg = between(text, "Todays Transfer Rate", "Buy Foreign Currency")
    return collect((c, r, None) for r, c in re.findall(r"(\d+(?:\.\d+)?)\s([A-Z]{3})\b", seg))


def g_orient(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or d.get("titleText") != "Transfer Rates" or not isinstance(d.get("rateList"), list):
        raise ParseError("unexpected Orient payload")
    return collect((x.get("CurrencyCode"), x.get("Rate"),
                    local_time(x.get("LastUpdatedOnDateFormattedString") or d.get("lastUpdatedOnDate") or "", "%d %b %Y %I.%M %p", 4))
                   for x in d["rateList"] if isinstance(x, dict))


def _iso_or_none(v):
    t = parse_iso(v)
    return iso(t) if t else None


def g_universal(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or not isinstance(d.get("result"), list):
        raise ParseError("unexpected Universal payload")
    return collect((x.get("currency"), x.get("transferRate"), _iso_or_none(x.get("_updatedAt"))) for x in d["result"] if isinstance(x, dict))


def g_kbe(doc):
    rows = table_with(doc, ["Currency", "Rate per unit", "Rate per KD", "Last Updated"])
    return collect((r[0], r[2], local_time(r[3], "%d-%m-%Y %I:%M:%p", 3)) for r in rows if len(r) == 4)


def g_pk(doc):
    rows = table_with(doc, ["Country", "Remittance", "FOREX"])
    if not rows or [c.lower() for c in rows[0]] != ["", "tt", "cash pay", "buy", "sell"]:
        raise ParseError("unexpected PK sub-header")
    m = re.search(r"Today.s Exchange Rates\s+(\d{2}/\d{2}/\d{4})", page_text(doc))
    when = None
    if m:
        try:
            when = dt.datetime.strptime(m.group(1), "%d/%m/%Y").date().isoformat()
        except ValueError:
            when = None
    return collect((r[0], r[1], when) for r in rows[1:] if len(r) == 5)


def g_ajx(doc):
    d = load_json(doc)
    if not isinstance(d, list):
        raise ParseError("unexpected Al Jadeed payload")
    return collect((x.get("currency_code"), x.get("tt_rate"), _iso_or_none(x.get("updated_at"))) for x in d if isinstance(x, dict))


def ime_japan(doc):
    rows = table_with(doc, ["Sn", "Flag", "Country Name", "Currency", "Rates"])
    hits = [r for r in rows if len(r) == 5 and r[3].upper() == "JPY" and r[2].lower() == "japan"]
    if len(hits) != 1:
        raise ParseError("no single Japan JPY row")
    return rate_num(hits[0][4])


UNIVERSAL_ALL = "https://zlkh0802.apicdn.sanity.io/v2021-10-21/data/query/production?query=" + urlparse.quote(
    '*[_type=="exchange-rates"]{country,currency,transferRate,_updatedAt}', safe="")

GULF_MULTI = {
    "global-exchange-qa": g_global, "national-exchange-qa": g_national, "city-exchange-qa": g_city,
    "al-zaman-qa": g_alzaman, "federal-ae": g_federal, "sharaf-ae": g_sharaf, "multinet-ae": g_multinet,
    "progoti-ae": g_progoti, "hadi-ae": g_hadi, "onyx-ae": g_onyx, "orient-ae": g_orient,
    "universal-ae": g_universal, "kbe-kw": g_kbe, "pk-om": g_pk, "ajx-om": g_ajx,
}


# ---------------------------------------------------------------- fees

def band(lo, hi, fixed, percent=0.0):
    b = {"min": lo, "max": hi, "fixed": round(fixed, 4)}
    if percent:
        b["percent"] = percent
    return b


def fee_bands(bands, source, note=None, maximum=False, vat=None):
    if not bands:
        raise ParseError("no fee bands")
    bands = sorted(bands, key=lambda b: b["min"])
    for a, b in zip(bands, bands[1:]):
        if a["max"] is None or b["min"] < a["max"]:
            raise ParseError("overlapping fee bands")
    for b in bands:
        if b["max"] is not None and b["max"] < b["min"]:
            raise ParseError("inverted fee band")
    f = {"kind": "bands", "bands": bands, "sourceUrl": source}
    if note:
        f["note"] = note
    if maximum:
        f["maximum"] = True
    if vat:
        f["vatPercent"] = vat
    return f


def fee_info(text, source):
    return {"kind": "info", "text": text, "sourceUrl": source}


def fee_samples(samples, source, note=None):
    f = {"kind": "samples", "samples": [{"amount": a, "fee": v} for a, v in samples], "sourceUrl": source}
    if note:
        f["note"] = note
    return f


def fee_for(fee, amount):
    """Verified fee for a send amount, or None. Mirrors the browser logic."""
    if not isinstance(fee, dict):
        return None
    if fee.get("kind") == "bands":
        for b in fee.get("bands") or []:
            if amount >= b["min"] and (b.get("max") is None or amount <= b["max"]):
                v = b["fixed"] + amount * (b.get("percent") or 0) / 100
                if fee.get("vatPercent"):
                    v *= 1 + fee["vatPercent"] / 100
                return round(v, 2)
        return None
    if fee.get("kind") == "samples":
        for s in fee.get("samples") or []:
            if abs(s["amount"] - amount) < 1e-9:
                return s["fee"]
    return None


SHARAF_FEES = "https://www.sharafexchange.ae/service-charges"


def f_sharaf(doc):
    parts = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', doc)
    body = "".join(json.loads(p) for p in parts) if parts else doc
    i = body.find("Direct Banks")
    if i < 0:
        raise ParseError("Direct Banks section not found")
    j = body.find("<table", i)
    k = body.find("</table>", j)
    if j < 0 or k < 0:
        raise ParseError("fee table not found")
    t = tables(body[j:k + 8])[0]
    if [c.lower() for c in t[0]] != ["country", "currency", "principal amount slab", "fees (excluding vat) max *"]:
        raise ParseError("unexpected Sharaf fee header")
    vat = re.search(r"exclusive of (\d+(?:\.\d+)?)% VAT", body)
    if not vat:
        raise ParseError("VAT note missing")
    vat = float(vat.group(1))
    per, cur = {}, None
    for r in t[1:]:
        if len(r) == 4:
            cur, slab, val = r[1], r[2], r[3]
        elif len(r) == 3:
            cur, slab, val = r[0], r[1], r[2]
        elif len(r) == 2:
            slab, val = r
        else:
            cur = None
            continue
        if not cur or not re.fullmatch(r"[A-Z]{3}", cur) or cur == "USD":
            continue
        m = re.fullmatch(r"AED ([\d,]+(?:\.\d+)?)", val)
        if not m:
            raise ParseError(f"unexpected Sharaf fee {val!r}")
        v = money(m.group(1))
        s = slab.strip()
        if s.lower() == "any amount":
            b = band(0, None, v)
        elif (mm := re.fullmatch(r"Up to AED ([\d,]+)", s, re.I)):
            b = band(0, money(mm.group(1)), v)
        elif (mm := re.fullmatch(r"Above AED ([\d,]+)", s, re.I)):
            b = band(money(mm.group(1)) + 0.01, None, v)
        elif (mm := re.fullmatch(r"AED ([\d,]+)\s*-\s*([\d,]+)", s, re.I)):
            b = band(money(mm.group(1)) - 0.99, money(mm.group(2)), v)
        else:
            raise ParseError(f"unexpected Sharaf slab {s!r}")
        per.setdefault(cur, []).append(b)
    if not per:
        raise ParseError("no Sharaf fees")
    return {c: fee_bands(bs, SHARAF_FEES, f"Maximum direct-bank fee incl. {vat:g}% VAT", maximum=True, vat=vat) for c, bs in per.items()}


IME_FEES = "https://imeremit.com.np/service-charge/"
IME_COUNTRY = {"UAE": "AE", "QATAR": "QA", "KUWAIT": "KW", "BAHRAIN": "BH", "JAPAN": "JP"}


def f_ime(doc):
    rows = table_with(doc, ["Country", "Service charge per transaction"])
    out = {}
    for r in rows:
        if len(r) == 3 and r[0].upper() in IME_COUNTRY:
            cc = IME_COUNTRY[r[0].upper()]
            cur = COUNTRIES[cc][1]

            def amt(s):
                m = re.fullmatch(r"([\d,.]+)\s*(fills|fils|KD|[A-Z]{3})", s.strip(), re.I)
                if not m:
                    raise ParseError(f"unexpected IME charge {s!r}")
                v, u = money(m.group(1)), m.group(2).upper()
                if u in ("FILLS", "FILS"):
                    if cur != "KWD":
                        raise ParseError("unexpected fils")
                    return v / 1000
                if u == "KD":
                    u = "KWD"
                if u != cur:
                    raise ParseError("IME charge currency mismatch")
                return v
            lo, hi = amt(r[1]), amt(r[2])
            if lo > hi:
                raise ParseError("inverted IME range")
            out[cc] = fee_info(f"Published fee range {lo:g}–{hi:g} {cur} per transfer", IME_FEES)
    if not out:
        raise ParseError("no IME charges")
    return out


# ---------------------------------------------------------------- other sources
# A quote is a dict: toCurrency, rate, publishedAt, toCountry?, fee?, rateType?

def Q(cur, rate, when=None, country=None, fee=None, kind=None):
    q = {"toCurrency": cur, "rate": rate, "publishedAt": when}
    if country:
        q["toCountry"] = country
    if fee:
        q["fee"] = fee
    if kind:
        q["rateType"] = kind
    return q


DCOM_RATES = "https://sendmoney.co.jp/en/fx-rate"
DCOM_FEES = "https://sendmoney.co.jp/en/fee-rate"
DCOM_DEST = {
    "VIETNAM": "VND", "INDONESIA": "IDR", "PHILIPPINES": "PHP", "SRI-LANKA": "LKR", "SRI LANKA": "LKR",
    "PAKISTAN": "PKR", "INDIA": "INR", "BANGLADESH": "BDT", "THAILAND": "THB", "MYANMAR": "MMK",
    "CAMBODIA": "KHR", "MALAYSIA": "MYR", "SINGAPORE": "SGD", "NEPAL": "NPR", "REPUBLIC OF KOREA": "KRW",
    "AUSTRALIA": "AUD", "BRAZIL": "BRL",
}
YEN = r"\d{1,3}(?:,\d{3})+|\d+"


def p_dcom(doc):
    text = page_text(doc)
    seg = between(text, "JPY = X X = JPY", "->Top page")
    when = find_time(r"Last updated on:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", text, "%Y-%m-%d %H:%M", 9)
    return collect((c, r, when) for c0, c, r in re.findall(r"\(([A-Z]{3})\)\s+([A-Z]{3})\s+(\d+(?:\.\d+)?)\s+JPY\s+\d", seg) if c0 == c)


def promo_active(text, now):
    """True when a 'no service fee' promotion is running or cannot be dated."""
    for m in re.finditer(r"no service fee", text, re.I):
        tail = text[m.end():m.end() + 120]
        d = re.search(r"(\d{1,2}) ([A-Za-z]+)\s*[–-]\s*(\d{1,2}) ([A-Za-z]+) (\d{4})", tail)
        if not d:
            return True
        try:
            end = dt.datetime.strptime(f"{d.group(3)} {d.group(4)} {d.group(5)}", "%d %B %Y").date()
        except ValueError:
            return True
        if now.date() <= end:
            return True
    return False


def f_dcom(doc, now):
    body = G.strip_markup(doc)
    heads = list(re.finditer(r"SEND (?:MONEY )?TO ([A-Z][A-Z ,&\-]+?)\s*(?:<|\()", body))
    if not heads:
        raise ParseError("no DCOM fee sections")
    out = {}
    for n, h in enumerate(heads):
        end = heads[n + 1].start() if n + 1 < len(heads) else len(body)
        chunk = body[h.end():end]
        chunk = chunk.split("DCOM PREMIER")[0]
        dests = [DCOM_DEST.get(x.strip()) for x in re.split(r"[,&]", h.group(1)) if x.strip()]
        ts = tables(chunk)
        if not ts or not ts[0] or [c.lower() for c in ts[0][0][:2]] != ["sending amount", "service fee"]:
            continue
        t = ts[0]
        bands, col = [], 1
        if len(t) > 1 and t[1] and t[1][0].lower().startswith("cash pickup"):
            col = 2  # Account Deposit/Credit
        for r in t[1:]:
            if len(r) <= col:
                continue
            m = re.fullmatch(rf"({YEN})\s*-\s*({YEN})(?:\s*\(\*\))?", r[0])
            v = re.fullmatch(rf"¥\s*({YEN})", r[col])
            if m and v:
                bands.append(band(money(m.group(1)), money(m.group(2)), money(v.group(1))))
        if not bands:
            continue
        promo = promo_active(page_text(chunk), now)
        for c in dests:
            if not c:
                continue
            if promo:
                out[c] = fee_info("A no-fee promotion is listed; confirm the fee with the provider", DCOM_FEES)
            else:
                out[c] = fee_bands(bands, DCOM_FEES, "Account deposit fee")
    if not out:
        raise ParseError("no DCOM fees")
    return out


SMTJ_HOME = "https://www.smtj.co.jp/"
SMTJ_FEES = "https://www.smtj.co.jp/services/remittance-fee/"


def p_smtj(doc):
    text = page_text(doc)
    seg = between(text, "Bank Transfer / Walk-in", "*rates may change")
    return collect((c, r, None) for c, r in re.findall(r"\bJPY/([A-Z]{3})\s+(\d+(?:\.\d+)?)\b", seg))


def f_smtj(doc):
    out = {}
    for t in tables(doc):
        if len(t) < 3 or len(t[0]) < 2:
            continue
        m = re.fullmatch(r"YEN-TO-([A-Z]+)", t[0][1])
        if not m or [c.upper() for c in t[1][:2]] != ["REMITTANCE AMOUNT", "REMITTANCE FEE"]:
            continue
        cur = {"PESO": "PHP"}.get(m.group(1), m.group(1))
        if not re.fullmatch(r"[A-Z]{3}", cur) or cur in ("USD", "YEN"):
            continue
        bands = []
        for r in t[2:]:
            if len(r) < 2:
                continue
            a = re.fullmatch(rf"¥\s*({YEN})\s*[–-]\s*({YEN})", r[0])
            v = re.fullmatch(rf"¥\s*({YEN})", r[1])
            if a and v:
                bands.append(band(money(a.group(1)), money(a.group(2)), money(v.group(1))))
        if bands:
            out[cur] = fee_bands(bands, SMTJ_FEES, "Cash pickup / credit to account fee")
    if not out:
        raise ParseError("no SMTJ fees")
    return out


CROSS = {"nepal": ("NP", "NPR"), "philippines": ("PH", "PHP"), "thailand": ("TH", "THB"), "vietnam": ("VN", "VND")}


def cross_url(slug):
    return f"https://www.crossenf.com/en/remittance/{slug}"


def p_cross(doc, slug):
    cc, cur = CROSS[slug]
    text = page_text(doc)
    m = re.search(rf"Today's rate Send ([\d,]+) KRW, receive ([\d,.]+) {cur} ([\d,]+) {cur} = ([\d,.]+) KRW As of (\d{{4}}-\d{{2}}-\d{{2}} \d{{2}}:\d{{2}}) KST", text)
    if not m:
        raise ParseError("CROSS rate not found")
    sent, got, unit, krw = (rate_num(x) for x in m.groups()[:4])
    rate = float(f"{got / sent:.8g}")
    if abs(rate - unit / krw) / rate > 0.005:
        raise ParseError("CROSS rate figures disagree")
    when = local_time(m.group(5), "%Y-%m-%d %H:%M", 9)
    fee = None
    f = re.search(r"At a glance Fee ([\d,]+) KRW per transfer", text)
    b = re.search(r"Bank account Amount you can send ([\d,]+) (KRW|" + cur + r")\s*[–-]\s*([\d,]+) \2 Fee ([\d,]+) KRW", text)
    if f and b and money(f.group(1)) == money(b.group(4)):
        lo, hi = money(b.group(1)), money(b.group(3))
        if b.group(2) != "KRW":
            lo, hi = math.ceil(lo / rate), math.floor(hi / rate)
        fee = fee_bands([band(lo, hi, money(f.group(1)))], cross_url(slug), "Bank account fee")
    return Q(cur, rate, when, cc, fee)


EL_PAGE = "https://www.expresslinksintl.com/"
EL_API = "https://app.expresslinksintl.com/api/SendMoney/"


def p_expresslinks(q):
    if not isinstance(q, dict) or "SellRates" not in q:
        raise ParseError("unexpected Express Links payload")
    rate = rate_num(q["SellRates"])
    bands = []
    for f in q.get("Fees") or []:
        bands.append(band(money(f.get("InitValue")), money(f.get("EndValue")), money(f.get("Value")), money(f.get("Percentage") or 0)))
    return rate, bands


SPEEDFAST = "https://speedfast.co.uk/"


def p_speedfast(doc):
    m = re.search(r'base:\s*"GBP".*?countries:\s*\[(.*?)\]', doc, re.S)
    if not m:
        raise ParseError("SpeedFast calculator not found")
    pairs = []
    for c, r, img in re.findall(r'money:\s*"([A-Za-z]+)",\s*rate:\s*([\d.]+),\s*image:\s*"([^"]+)"', m.group(1)):
        if c == "PNL" and "poland" in img:
            c = "PLN"
        if re.fullmatch(r"[A-Z]{3}", c):
            pairs.append((c, r, None))
    return collect(pairs)


UNITY_PAGE = "https://unitylink.com/"
UNITY_API = "https://unitylink.com/api/apps/691058edb9dfb78f26d16725/functions/getExchangeRate"
UNITY_DEST = [("GH", "GHS"), ("NG", "NGN"), ("KE", "KES"), ("UG", "UGX"), ("IN", "INR"), ("PK", "PKR")]
UNITY_AMOUNTS = (100, 500, 1000)


def unity_body(cc, cur, amount):
    return {"amount": amount, "reverse": False, "sourceCurrency": "GBP", "sendCountry": "GB",
            "destinationCurrency": cur, "receiveCountry": cc}


def p_unity(d, amount):
    if not isinstance(d, dict) or "exchangeRate" not in d:
        raise ParseError("unexpected UnityLink payload")
    rate = rate_num(d["exchangeRate"])
    got = rate_num(d.get("amountReceived"))
    if abs(got - amount * rate) / (amount * rate) > 0.01:
        raise ParseError("UnityLink figures disagree")
    fee = money(d.get("fee")) if d.get("fee") is not None else None
    return rate, fee, str(d.get("payoutType") or "")


SYD_PAGE = "https://www.sydneyforex.com.au/"
SYD_FEES = "https://www.sydneyforex.com.au/terms.aspx"
SYD_CHARGES = "https://www.sydneyforex.com.au/m/ServiceandCharges.aspx"


def p_sydney(doc):
    text = page_text(doc)
    if "The above exchange rates are equal to 1 AUD" not in text:
        raise ParseError("rate basis missing")
    rows = table_with(doc, ["Date", "Country", "Currency", "Code", "Account Deposit in any Bank", "Cash Pickup (Meezan)", "Cash Pickup (UBL Bank)"])
    best = {}
    for r in rows:
        if len(r) != 7:
            continue
        when = local_time(r[0], "%d-%m-%Y %H:%M", 11)
        if when and (r[3] not in best or when > best[r[3]][1]):
            best[r[3]] = (r[4], when)
    return collect((c, r, w) for c, (r, w) in best.items())


def f_sydney(terms, charges):
    t, c = page_text(terms), page_text(charges)
    a = re.search(r"Transfers above AUD (\d+): No service fee", t)
    b = re.search(r"Transfers below AUD (\d+): AUD (\d+(?:\.\d+)?) fee", t)
    if not a or not b or a.group(1) != b.group(1):
        raise ParseError("Sydney Forex fee wording not found")
    lim = money(a.group(1))
    if not re.search(rf"\${int(lim)} or Above NIL", c):
        raise ParseError("Sydney Forex charges page disagrees")
    return fee_bands([band(0, lim - 0.01, money(b.group(2))), band(lim, None, 0.0)], SYD_FEES, "Bank deposit fee")


KANG_PAGE = "https://www.kangaroo-service.com/au/countries"
KANG_FAQ = "https://www.kangaroo-service.com/au/faq"
KANG_API = "https://helix-api.kangaroo-service.com/api/local/v1/quote"
KANG_DEST = [
    ("ID", "IDR", "Indonesia"), ("PH", "PHP", "Philippines"), ("CN", "CNY", "China"), ("KR", "KRW", "South Korea"),
    ("IN", "INR", "India"), ("JP", "JPY", "Japan"), ("VN", "VND", "Vietnam"), ("MY", "MYR", "Malaysia"),
    ("TH", "THB", "Thailand"), ("HK", "HKD", "Hong Kong"), ("SG", "SGD", "Singapore"), ("PK", "PKR", "Pakistan"),
    ("DE", "EUR", "Germany"), ("FR", "EUR", "France"), ("IT", "EUR", "Italy"), ("NL", "EUR", "Netherlands"),
    ("PL", "EUR", "Poland"), ("DK", "EUR", "Denmark"),
]


def kang_body(cc, cur, amount=1000):
    return {"sourceCountry": "AU", "destinationCountry": cc, "destinationCurrency": cur, "amount": amount, "amountType": "SOURCE"}


def f_kangaroo(doc):
    out = {}
    for m in re.finditer(r"Fees for sending to ([A-Za-z ]+?) are flat and shown before you confirm:(?=(.{0,200}))", doc):
        name, rest = m.group(1), m.group(2)
        rest = rest.split("The total cost")[0]
        a = re.search(r"From Australia: \$(\d+(?:\.\d+)?) per transfer", rest) or re.match(r"\s*AUD (\d+(?:\.\d+)?) per transfer", rest)
        if a:
            out[name] = money(a.group(1))
    if not out:
        raise ParseError("no Kangaroo fees")
    return out


def p_kangaroo(d, cc, cur, amount=1000):
    if not isinstance(d, dict) or d.get("sourceCurrencyCode") != "AUD" or d.get("targetCurrencyCode") != cur or d.get("targetCountryCode") != cc:
        raise ParseError("unexpected Kangaroo payload")
    rate = rate_num(d.get("rate"))
    methods = [m for m in d.get("paymentMethods") or [] if isinstance(m, dict) and not m.get("disabled")]
    if not methods:
        raise ParseError("no Kangaroo payment method")
    m = methods[0]
    fee = money((m.get("fee") or {}).get("totalFee"))
    if abs(rate_num(m.get("amountToConvert")) - (amount - fee)) > 0.01:
        raise ParseError("Kangaroo fee model changed")
    lim = d.get("limits") or {}
    return rate, fee, money(lim.get("sourceMinAmount") or 0), money(lim.get("sourceMaxAmount"))


FELIX_PAGE = "https://www.felixpago.com/en"
FELIX_API = "https://fx-engine.prod.fpago.com/v1/public/rates"


def felix_config(doc):
    i = doc.find("const countries = {")
    j = doc.find("window.felixCountryConfig", i)
    if i < 0 or j < 0:
        raise ParseError("Felix country config not found")
    seg = doc[i:j]
    heads = list(re.finditer(r"\n\s*([a-z]{2})(?:_[a-z]{3})?:\s*\{\s*currency:\s*\"([A-Z]{3})\"", seg))
    out = {}
    cap_m = re.search(r"DEFAULT_USD_AMOUNT_CAP = (\d+);", doc)
    cap = money(cap_m.group(1)) if cap_m else None
    for n, h in enumerate(heads):
        chunk = seg[h.end():heads[n + 1].start() if n + 1 < len(heads) else len(seg)]
        cc, cur = h.group(1).upper(), h.group(2)
        if cur == "USD":
            continue
        fee = None
        b = re.search(r"fees:\s*\{.*?bank:\s*\{\s*fee_type:\s*'(\w+)'(.*)", chunk, re.S)
        if b and cap:
            kind, rest = b.group(1), b.group(2)
            if kind == "fixed":
                v = re.match(r",\s*value_usd:\s*([\d.]+)\s*\}", rest)
                if v:
                    fee = fee_bands([band(0, cap, money(v.group(1)))], FELIX_PAGE, "Bank deposit fee")
            elif kind == "fixed_plus_percentage":
                v = re.match(r",\s*value_usd:\s*([\d.]+),\s*percent:\s*([\d.]+)\s*\}", rest)
                if v:
                    fee = fee_bands([band(0, cap, money(v.group(1)), round(money(v.group(2)) * 100, 6))], FELIX_PAGE, "Bank deposit fee")
            elif kind == "tiered":
                tiers = re.findall(r"\{\s*max:\s*([\d.]+),\s*value_usd:\s*([\d.]+)\s*\}", rest.split("]")[0])
                bands, lo = [], 0.0
                for mx, v in tiers:
                    mx = money(mx)
                    bands.append(band(lo, mx, money(v)))
                    lo = round(mx + 0.01, 2)
                if bands:
                    fee = fee_bands(bands, FELIX_PAGE, "Bank deposit fee")
        out[cur] = (cc, fee)
    if not out:
        raise ParseError("no Felix countries")
    return out


def p_felix(d):
    if not isinstance(d, dict) or not isinstance(d.get("rates"), dict):
        raise ParseError("unexpected Felix payload")
    return collect((c, r.get("base"), None) for c, r in d["rates"].items() if isinstance(r, dict) and "base" in r)


# ---------------------------------------------------------------- network

def http_post(url, body):
    req = urlrequest.Request(url, data=json.dumps(body).encode(), method="POST",
                             headers={"User-Agent": G.USER_AGENT, "Accept": "application/json", "Content-Type": "application/json"})
    with urlrequest.urlopen(req, timeout=G.TIMEOUT) as resp:
        raw = resp.read(G.MAX_BYTES + 1)
        if len(raw) > G.MAX_BYTES:
            raise ValueError("response too large")
        return raw.decode("utf-8", "replace")


RETRIES, RETRY_WAIT, MAX_RETRIES_PER_RUN = 1, 3.0, 10


class Net:
    """Caches GETs and enforces robots.txt."""

    def __init__(self, get=G.http_get, post=http_post, delay=0.0, sleep=None):
        self._get, self._post, self.delay = get, post, delay
        self.sleep, self.retried = sleep or (time.sleep if delay else lambda _: None), 0
        self.cache, self.count = {}, 0
        self.robots = G.Robots(self.raw)

    def raw(self, url):
        if url not in self.cache:
            for attempt in range(1 + RETRIES):
                self._pace()
                try:
                    self.cache[url] = (True, self._get(url))
                    break
                except urlerror.HTTPError as e:
                    e.close()
                    self.cache[url] = (False, ("http", e.code))
                    # A refusal (401, 403, 404, 429) is an answer: never ask again.
                    again = e.code in (500, 502, 503, 504)
                except Exception as e:
                    self.cache[url] = (False, ("err", f"{type(e).__name__}: {e}"))
                    again = isinstance(e, OSError)
                # At most MAX_RETRIES_PER_RUN in total, so an outage cannot use up the job's time limit.
                if not again or attempt == RETRIES or self.retried >= MAX_RETRIES_PER_RUN:
                    break
                self.retried += 1
                self.sleep(RETRY_WAIT)
        ok, v = self.cache[url]
        if not ok:
            if v[0] == "http":
                raise urlerror.HTTPError(url, v[1], "error", None, None)
            raise OSError(v[1])
        return v

    def _pace(self):
        if self.delay and self.count:
            time.sleep(self.delay)
        self.count += 1

    def check(self, url):
        if not self.robots.allowed(url):
            raise PermissionError(self.robots.reason(url))

    def get(self, url):
        self.check(url)
        return self.raw(url)

    def post(self, url, body):
        self.check(url)
        self._pace()
        return load_json(self._post(url, body))


# ---------------------------------------------------------------- reference rates

def parse_er(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or d.get("result") != "success" or d.get("base_code") != "USD" or not isinstance(d.get("rates"), dict):
        raise ParseError("unexpected ExchangeRate-API payload")
    rates = {k: float(v) for k, v in d["rates"].items() if isinstance(v, (int, float)) and v > 0}
    when = dt.datetime.fromtimestamp(d.get("time_last_update_unix") or 0, G.UTC).date().isoformat()
    return rates, when


def parse_frankfurter(doc, now):
    d = load_json(doc)
    if not isinstance(d, list):
        raise ParseError("unexpected Frankfurter payload")
    rates, dates = {"USD": 1.0}, []
    for r in d:
        if not isinstance(r, dict) or r.get("base") != "USD" or not isinstance(r.get("rate"), (int, float)) or r["rate"] <= 0:
            continue
        day = r.get("date") or ""
        if day < (now.date() - dt.timedelta(days=14)).isoformat():
            continue
        rates[r["quote"]] = float(r["rate"])
        dates.append(day)
    if len(rates) < 10:
        raise ParseError("Frankfurter returned too few rates")
    return rates, max(dates)


def parse_boc(doc, now):
    d = load_json(doc)
    obs = d.get("observations") if isinstance(d, dict) else None
    if not obs:
        raise ParseError("unexpected Bank of Canada payload")
    cad, dates = {"CAD": 1.0}, []
    for o in obs:
        day = o.get("d", "")
        if day < (now.date() - dt.timedelta(days=14)).isoformat():
            continue
        for k, v in o.items():
            m = re.fullmatch(r"FX([A-Z]{3})CAD", k)
            if m and isinstance(v, dict):
                try:
                    cad[m.group(1)] = float(v["v"])
                    dates.append(day)
                except (KeyError, ValueError):
                    pass
    if "USD" not in cad:
        raise ParseError("Bank of Canada has no recent USD rate")
    usd = cad["USD"]
    return {k: usd / v for k, v in cad.items() if v > 0}, max(dates)


REFERENCES = [
    ("ExchangeRate-API", "https://www.exchangerate-api.com", ER_API, lambda doc, now: parse_er(doc)),
    ("Frankfurter", "https://frankfurter.dev", FRANKFURTER_API, parse_frankfurter),
    ("Bank of Canada", "https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/", BOC_API, parse_boc),
]


ER_API_MIN_INTERVAL = dt.timedelta(minutes=60)  # open ExchangeRate-API asks for at most hourly requests


def market_reference(net, previous, now, log):
    old_market = (previous or {}).get("marketReference") or {}
    references = REFERENCES
    if old_market.get("name") == "ExchangeRate-API" and old_market.get("rates") and old_market.get("status") == "ok":
        try:
            age = now - dt.datetime.fromisoformat(str(old_market.get("fetchedAt")).replace("Z", "+00:00"))
        except ValueError:
            age = None
        if age is not None and dt.timedelta(0) <= age < ER_API_MIN_INTERVAL:
            log("ExchangeRate-API reference reused from the previous run (requested at most once per hour)")
            return dict(old_market)
    for name, page, url, parser in references:
        try:
            rates, day = parser(net.get(url), now)
            return {"name": name, "basis": "Indicative market reference", "sourceUrl": page, "status": "ok",
                    "fetchedAt": iso(now), "date": day, "base": "USD", "rates": rates}
        except Exception as e:
            log(f"{name} reference failed: {e}")
    old = (previous or {}).get("marketReference") or {}
    if old.get("rates"):
        return {**old, "status": "stale"}
    return {"name": "Market reference", "basis": "Indicative market reference", "sourceUrl": None, "status": "failed",
            "fetchedAt": None, "date": None, "base": "USD", "rates": {}}


def nrb_all(doc):
    d = load_json(doc)
    day = max(d["data"]["payload"], key=lambda p: p.get("date", ""))
    out = {}
    for r in day.get("rates", []):
        c = r.get("currency") or {}
        try:
            out[c["iso3"]] = {"rate": float(f"{rate_num(r['buy']) / rate_num(c.get('unit', 1)):.8g}"), "date": day["date"]}
        except (KeyError, ParseError):
            continue
    return out


def reference_for(src, dst, nrb, market):
    if dst == "NPR" and src in nrb:
        return nrb[src]["rate"], "nrb"
    m = market.get("rates") or {}
    if src in m and dst in m:
        return float(f"{m[dst] / m[src]:.8g}"), "market"
    return None, None


# ---------------------------------------------------------------- source runners

def safe(fn, log, what, default=None):
    try:
        return fn()
    except Exception as e:
        log(f"{what}: {type(e).__name__}: {e}"[:200])
        return default


def run_dcom(net, now, log):
    rates = p_dcom(net.get(DCOM_RATES))
    fees = safe(lambda: f_dcom(net.get(DCOM_FEES), now), log, "dcom fees", {})
    return [Q(c, r, w, fee=fees.get(c)) for c, (r, w) in rates.items()]


def run_smtj(net, now, log):
    rates = p_smtj(net.get(SMTJ_HOME))
    fees = safe(lambda: f_smtj(net.get(SMTJ_FEES)), log, "smtj fees", {})
    return [Q(c, r, w, fee=fees.get(c)) for c, (r, w) in rates.items()]


def run_cross(net, now, log):
    out = []
    for slug in CROSS:
        q = safe(lambda: p_cross(net.get(cross_url(slug)), slug), log, f"cross {slug}")
        if q:
            q["sourceUrl"] = cross_url(slug)
            out.append(q)
    return out


def run_expresslinks(net, now, log):
    net.check(EL_PAGE)
    frm = [x for x in load_json(net.get(EL_API + "GetCurrenciesFrom")) if x.get("CurrencyInitial") == "GBP"]
    if len(frm) != 1:
        raise ParseError("Express Links GBP origin missing")
    dests = load_json(net.get(EL_API + f"GetCurrenciesTo?countryFrom={int(frm[0]['CountryId'])}&currencyFrom=GBP"))
    out = []
    for d in dests[:12]:
        def one(d=d):
            br = int(d["CurrencyBranchId"])
            types = load_json(net.get(EL_API + f"GetDeliveryTypes/{br}"))
            t = types[0]
            rate, bands = p_expresslinks(load_json(net.get(EL_API + f"GetBestQuotation/{br}/{int(t['DeliveryTypeId'])}")))
            name = clean(str(t.get("Name") or ""))[:30]
            fee = fee_bands(bands, EL_PAGE, f"{name} delivery fee".strip()) if bands else None
            return Q(d["CurrencyInitial"], rate, None, str(d["CountryISO"]).upper(), fee)
        q = safe(one, log, f"expresslinks {d.get('CountryName')}")
        if q:
            out.append(q)
    return out


def run_speedfast(net, now, log):
    return [Q(c, r, w) for c, (r, w) in p_speedfast(net.get(SPEEDFAST)).items()]


def run_unity(net, now, log):
    net.check(UNITY_PAGE)
    out = []
    for cc, cur in UNITY_DEST:
        def one(cc=cc, cur=cur):
            samples, rate, kinds = [], None, set()
            for a in UNITY_AMOUNTS:
                r, f, k = p_unity(net.post(UNITY_API, unity_body(cc, cur, a)), a)
                if rate is not None and r != rate:
                    raise ParseError("UnityLink rate varies with amount")
                rate = r
                kinds.add(k)
                if f is not None:
                    samples.append((a, f))
            fee = fee_samples(samples, UNITY_PAGE, "Calculator fee for this exact amount") if samples else None
            return Q(cur, rate, None, cc, fee)
        q = safe(one, log, f"unitylink {cc}")
        if q:
            out.append(q)
    return out


def run_sydney(net, now, log):
    rates = p_sydney(net.get(SYD_PAGE))
    fee = safe(lambda: f_sydney(net.get(SYD_FEES), net.get(SYD_CHARGES)), log, "sydney fees")
    return [Q(c, r, w, "PK" if c == "PKR" else None, fee if c == "PKR" else None) for c, (r, w) in rates.items()]


def run_kangaroo(net, now, log):
    net.check(KANG_PAGE)
    fees = safe(lambda: f_kangaroo(net.get(KANG_FAQ)), log, "kangaroo fees", {})
    out = []
    for cc, cur, name in KANG_DEST:
        def one(cc=cc, cur=cur, name=name):
            rate, fee, lo, hi = p_kangaroo(net.post(KANG_API, kang_body(cc, cur)), cc, cur)
            f = None
            if fees.get(name) == fee:
                f = fee_bands([band(lo, hi, fee)], KANG_FAQ, "Flat fee per transfer")
            return Q(cur, rate, None, cc, f)
        q = safe(one, log, f"kangaroo {cc}")
        if q:
            out.append(q)
    return out


def run_felix(net, now, log):
    cfg = felix_config(net.get(FELIX_PAGE))
    rates = p_felix(load_json(net.get(FELIX_API)))
    return [Q(c, rates[c][0], None, cc, fee) for c, (cc, fee) in cfg.items() if c in rates]


# ---------------------------------------------------------------- Gulf providers added 30 Dec 2026
# Eastern Exchange (Qatar), Musandam Exchange (Oman), BIIECO (Bahrain). None publishes a fee.

EASTERN_HOME = "https://easternexchange.com.qa/"


def p_eastern(doc):
    """Homepage 'Today's Rate' slider: <h5>RATE <sub>CUR</sub></h5>, quoted per 1.00 QAR."""
    doc = G.strip_markup(doc)
    i = doc.find('class="rates-block"')
    if i < 0:
        raise ParseError("Eastern rate block not found")
    j = doc.find("</section>", i)
    seg = doc[i:j] if j > 0 else doc[i:]
    text = page_text(seg)
    if not re.search(r"Today.s Rate", text) or not re.search(r"\b1\.00\s*QAR\b", text):
        raise ParseError("Eastern rate basis missing")
    pairs = []
    for rate, cur in re.findall(r"<h5>\s*([\d.,]*)\s*<sub>\s*([A-Z]{3})\s*</sub>\s*</h5>", seg):
        if cur != "QAR":
            pairs.append((cur, rate, None))
    return collect(pairs)


MUSANDAM_HOME = "https://www.musandamexchange.om/"
MUSANDAM_RATE = "https://www.musandamexchange.om/remittance/"


def musandam_options(doc):
    """[(id, currency)] from the 'Direct Bank Credit Rate' dropdown, plus the rate shown for the first option."""
    doc = G.strip_markup(doc)
    i = doc.find("Direct Bank Credit Rate")
    if i < 0:
        raise ParseError("Musandam 'Direct Bank Credit Rate' tab not found")
    seg = doc[i:]
    k = seg.find('id="tab2"')
    seg = seg[:k] if k > 0 else seg
    m = re.search(r'<select[^>]*exchangeRateDropdown[^>]*>(.*?)</select>', seg, re.S)
    if not m:
        raise ParseError("Musandam currency dropdown not found")
    opts = []
    for oid, name in re.findall(r'<option\s+value="(\d+)"[^>]*>\s*([^<]+?)\s*</option>', m.group(1)):
        cur = code_of(name)
        if not cur:
            raise ParseError(f"unknown Musandam currency {name!r}")
        opts.append((oid, cur))
    if not opts or len({o for o, _ in opts}) != len(opts) or len({c for _, c in opts}) != len(opts):
        raise ParseError("unexpected Musandam dropdown")
    shown = re.search(r'id="exchange_remittance_rate"[^>]*>\s*([\d.,]+)\s*<', seg)
    return opts, (shown.group(1) if shown else None)


def p_musandam_rate(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or "value" not in d:
        raise ParseError("unexpected Musandam payload")
    return rate_num(d["value"])


BIIECO_HOME = "https://biieco.com/"


def p_biieco(doc):
    """'Latest Remittance Rate' table; uses the 'Credit to Account' column."""
    doc = G.strip_markup(doc)
    i = doc.find("Latest Remittance Rate")
    if i < 0:
        raise ParseError("BIIECO remittance table not found")
    found = []
    for t in tables(doc[i:i + 20000]):
        if t and len(t[0]) == 5 and [c.lower() for c in t[0]] == ["currency", "", "credit to account", "cash pick-up", "mobile wallet"]:
            found.append(t[1:])
    if len(found) != 1:
        raise ParseError(f"expected one BIIECO remittance table, found {len(found)}")
    pairs = []
    for r in found[0]:
        if len(r) != 5 or not re.fullmatch(r"[A-Z]{3}", r[1]):
            raise ParseError(f"unexpected BIIECO row {r!r}")
        pairs.append((r[1], r[2], None))
    return collect(pairs)


def run_eastern(net, now, log):
    return [Q(c, r, w, kind="Today's remittance rate") for c, (r, w) in p_eastern(net.get(EASTERN_HOME)).items()]


def run_musandam(net, now, log):
    opts, shown = musandam_options(net.get(MUSANDAM_HOME))
    out = []
    for n, (oid, cur) in enumerate(opts):
        rate = safe(lambda: p_musandam_rate(net.get(MUSANDAM_RATE + oid)), log, f"musandam {cur}")
        if rate is None:
            continue
        if n == 0 and shown is not None:
            try:
                if rate_num(shown) != rate:
                    log(f"musandam {cur}: homepage shows {shown}, endpoint {rate}; skipped")
                    continue
            except ParseError:
                pass
        out.append(Q(cur, rate, None, kind="Direct bank credit rate"))
    return out


def run_biieco(net, now, log):
    return [Q(c, r, w, kind="Credit to account rate") for c, (r, w) in p_biieco(net.get(BIIECO_HOME)).items()]




LOTUS_URL = "https://www.lotusremit.com/transaction-fees"
LOTUS_DEST = {
    "NEPAL": ("NPR", "NP"),
    "INDIA": ("INR", "IN"),
    "BANGLADESH": ("BDT", "BD"),
    "INDONESIA": ("IDR", "ID"),
    "PAKISTAN": ("PKR", "PK"),
    "PHILIPPINES": ("PHP", "PH"),
    "SRI LANKA": ("LKR", "LK"),
}


def p_lotus(doc):
    """Parse Lotus Remit /transaction-fees schema.org JSON-LD blocks."""
    rates = {}
    fees = {}
    for raw in re.findall(r"""<script[^>]*type=["']application/ld\+json["'][^>]*>(.*?)</script>""", doc, re.S | re.I):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        t = obj.get("@type")
        if t == "ExchangeRateSpecification":
            cur = str(obj.get("currency") or "").upper()
            cer = obj.get("currentExchangeRate") or {}
            if cur and str(cer.get("unitCode") or "").upper() == "MYR":
                val = cer.get("price")
                if val is not None:
                    rates[cur] = rate_num(str(val))
        elif t == "Service":
            name = str(obj.get("name") or "")
            m = re.search(r"Malaysia\s+to\s+([A-Za-z ]+)$", name, re.I)
            if not m:
                continue
            dest = m.group(1).strip().upper()
            if dest not in LOTUS_DEST:
                continue
            cur, _ = LOTUS_DEST[dest]
            offer = obj.get("offers") or {}
            if str(offer.get("priceCurrency") or "").upper() == "MYR" and offer.get("price") is not None:
                fees[cur] = float(offer["price"])
    if not rates:
        raise ParseError("Lotus Remit JSON-LD rates missing")
    pkr_free_above = bool(re.search(r"No service charge for Pakistan transfers above RM\s*850", doc, re.I))
    out = []
    for dest, (cur, cc) in LOTUS_DEST.items():
        if cur not in rates:
            continue
        fee = None
        if cur in fees:
            fv = fees[cur]
            if cur == "PKR" and pkr_free_above:
                fee = fee_bands(
                    [{"min": 0, "max": 850, "fixed": fv}, {"min": 850.01, "max": None, "fixed": 0}],
                    LOTUS_URL,
                    "No service charge for Pakistan transfers above RM850",
                )
            else:
                fee = fee_bands([{"min": 0, "max": None, "fixed": fv}], LOTUS_URL, "Published per-transfer transaction fee")
        out.append(Q(cur, rates[cur], None, cc, fee, "Published exchange rate"))
    return out


def run_lotus(net, now, log):
    return p_lotus(net.get(LOTUS_URL))


SBI_URL = "https://www.sbicosmoney.com/?lang=en"
SBI_ISO = {
    "NEPAL": "NP", "VIETNAM": "VN", "CHINA": "CN", "PHILIPPINES": "PH",
    "CAMBODIA": "KH", "INDONESIA": "ID", "USA": "US", "CANADA": "CA",
    "AUSTRALIA": "AU", "UK": "GB", "SINGAPORE": "SG", "MALAYSIA": "MY",
    "THAILAND": "TH", "MYANMAR": "MM", "SRI LANKA": "LK", "MONGOLIA": "MN",
}


def p_sbicosmoney(doc):
    """Parse SBI Cosmoney homepage embedded country/rate/fee JSON array."""
    idx = doc.find('[{"countryName"')
    if idx < 0:
        raise ParseError("SBI Cosmoney rate array missing")
    try:
        arr, _ = json.JSONDecoder().raw_decode(doc, idx)
    except json.JSONDecodeError as e:
        raise ParseError(f"SBI Cosmoney JSON decode failed: {e}")
    if not isinstance(arr, list) or not arr:
        raise ParseError("SBI Cosmoney rate array empty")
    kst = dt.timezone(dt.timedelta(hours=9))
    out = []
    for c in arr:
        cid = str(c.get("countryId") or "").strip().upper()
        cur = str(c.get("currencyText") or "").strip().upper()
        amt1000 = c.get("cp1000Amount")
        if not cur or amt1000 is None:
            continue
        try:
            rate = float(amt1000) / 1000.0
        except (TypeError, ValueError):
            continue
        if rate <= 0:
            continue
        when = None
        lock = str(c.get("lockId") or "").strip()
        if re.fullmatch(r"\d{12}", lock):
            try:
                t = dt.datetime.strptime(lock, "%Y%m%d%H%M").replace(tzinfo=kst)
                when = iso(t.astimezone(dt.timezone.utc))
            except ValueError:
                when = None
        policies = [p for p in (c.get("partnerPolicyList") or []) if p.get("policyType") == "FEE_OUT"]
        method = None
        for pref in ("BANK", "CUPCARD", "CASH", "MWALLET"):
            if any(p.get("remitMethod") == pref for p in policies):
                method = pref
                break
        fee = None
        if method:
            raw_bands = []
            seen = set()
            for p_item in policies:
                if p_item.get("remitMethod") != method:
                    continue
                lo = float(p_item.get("amountFrom") or 0)
                hi_raw = p_item.get("amountTo")
                hi = None if (hi_raw is None or float(hi_raw) >= 9_000_000_000) else float(hi_raw)
                val = float(p_item.get("value") or 0)
                fr = str(p_item.get("fixedRate") or "F").upper()
                key = (lo, hi, val, fr)
                if key in seen:
                    continue
                seen.add(key)
                b = {"min": lo, "max": hi, "fixed": val if fr == "F" else 0}
                if fr == "R":
                    b["percent"] = val
                raw_bands.append(b)
            if raw_bands:
                label = "Bank transfer fee" if method == "BANK" else f"{method.title()} transfer fee"
                try:
                    fee = fee_bands(raw_bands, SBI_URL, label)
                except ParseError:
                    fee = None
        out.append(Q(cur, rate, when, SBI_ISO.get(cid), fee, "Calculator rate"))
    if not out:
        raise ParseError("SBI Cosmoney produced no valid quotes")
    return out


def run_sbicosmoney(net, now, log):
    return p_sbicosmoney(net.get(SBI_URL))


OMT_API = "https://onlinemoneytransfer.co.uk/api/v1/rates/"
OMT_DEST = {"IN": "india", "PK": "pakistan", "PH": "philippines", "NG": "nigeria", "ZA": "south-africa", "PL": "poland",
            "AE": "united-arab-emirates", "US": "united-states"}
# Taptap Send's terms do not allow its rates to be republished, whoever collected them.
OMT_SKIP = {"taptapsend"}


def p_omt(d, cc, now):
    """Current, non-promotional quotes of one corridor of OnlineMoneyTransfer.co.uk's free rates API.

    Its terms allow commercial reuse with a visible link to the matching corridor, the capture time and the evidence status.
    Rows it copied from the Wise comparison are skipped: the site already asks that feed itself.
    """
    c, link = d["corridor"], (d.get("useTerms") or {}).get("requiredLink") or ""
    if d.get("apiVersion") != "1.0" or c["fromCurrency"] != "GBP" or not link.startswith("https://onlinemoneytransfer.co.uk/"):
        raise ParseError("unexpected OnlineMoneyTransfer response")
    out = []
    for r in (d.get("current") or {}).get("rates") or []:
        basis, when = str(r.get("pricingBasis") or "").lower(), parse_iso(r.get("capturedAt"))
        if (r.get("promotion") is not False or r.get("status") == "stale" or r.get("quoteType") not in ("verified", "indicative")
                or r.get("providerSlug") in OMT_SKIP or "mid-market" in basis or "wise comparison" in basis
                or when is None or now - when > dt.timedelta(hours=36)
                or r.get("sourceCurrency") != "GBP" or r.get("recipientCurrency") != c["toCurrency"]):
            continue
        amount, fee = float(r["sourceAmount"]), r.get("feeAmount")
        q = Q(c["toCurrency"], rate_num(str(r["exchangeRate"])), iso(when), cc,
              fee_samples([(amount, float(fee))], link) if r.get("feeCurrency") == "GBP" and isinstance(fee, (int, float)) and fee >= 0 else None,
              ("Completed quote" if r["quoteType"] == "verified" else "Indicative rate") + " checked by OnlineMoneyTransfer.co.uk")
        q.update(provider=clean(str(r["provider"]))[:60], via="OnlineMoneyTransfer.co.uk", sourceUrl=link)
        if r.get("payoutMethod") == "bank deposit":
            q["payoutMethod"] = "bank_deposit"
        out.append(q)
    return out


def run_omt(net, now, log):
    out, answered = [], 0
    for cc, slug in OMT_DEST.items():
        found = safe(lambda: p_omt(load_json(net.get(f"{OMT_API}uk-to-{slug}")), cc, now), log, f"omt-gb {slug}")
        answered += found is not None
        out += found or []
    if answered and not out:
        raise ParseError("the service answered but has no current quotes")
    return out


def S(id, provider, country, url, run, kind):
    return dict(id=id, provider=provider, country=country, url=url, run=run, kind=kind)


SOURCES = [
    S("dcom-jp", "DCOM Money Express", "JP", DCOM_RATES, run_dcom, "Daily exchange rate"),
    S("smtj-jp", "Speed Money Transfer Japan", "JP", SMTJ_HOME, run_smtj, "Bank transfer / walk-in rate"),
    S("cross-kr", "CROSS", "KR", "https://www.crossenf.com/en/remittance", run_cross, "Today's rate"),
    S("expresslinks-gb", "Express Links", "GB", EL_PAGE, run_expresslinks, "Calculator rate"),
    S("speedfast-gb", "SpeedFast", "GB", SPEEDFAST, run_speedfast, "Calculator rate"),
    S("unitylink-gb", "UnityLink", "GB", UNITY_PAGE, run_unity, "Calculator rate"),
    S("sydneyforex-au", "Sydney Forex", "AU", SYD_PAGE, run_sydney, "Account deposit rate"),
    S("kangaroo-au", "Kangaroo Service", "AU", KANG_PAGE, run_kangaroo, "Calculator rate"),
    S("felix-us", "Félix", "US", FELIX_PAGE, run_felix, "Standard exchange rate"),
    S("eastern-qa", "Eastern Exchange", "QA", EASTERN_HOME, run_eastern, "Today's remittance rate"),
    S("musandam-om", "Musandam Exchange", "OM", MUSANDAM_HOME, run_musandam, "Direct bank credit rate"),
    S("biieco-bh", "BIIECO", "BH", BIIECO_HOME, run_biieco, "Credit to account rate"),
    S("lotus-my", "Lotus Remit", "MY", LOTUS_URL, run_lotus, "Published exchange rate"),
    S("sbicosmoney-kr", "SBI Cosmoney", "KR", SBI_URL, run_sbicosmoney, "Calculator rate"),
    S("omt-gb", "OnlineMoneyTransfer.co.uk", "GB", "https://onlinemoneytransfer.co.uk/api", run_omt, "Third-party check"),
]


# ---------------------------------------------------------------- build

def freshness(entry, now):
    fetched = parse_iso(entry.get("fetchedAt"))
    if entry.get("rate") is None or fetched is None:
        return "failed", False
    age = (now - fetched).total_seconds() / 3600
    status = entry.get("status") or "ok"
    if age > G.STALE_HOURS:
        status = "stale"
    rankable = age <= G.HIDE_HOURS
    pub = entry.get("publishedAt")
    if pub and re.fullmatch(r"\d{4}-\d{2}-\d{2}", pub):
        tz = dt.timezone(dt.timedelta(hours=COUNTRIES[entry["country"]][2]))
        p = dt.datetime.fromisoformat(pub).replace(tzinfo=tz) + dt.timedelta(days=1)
    else:
        p = parse_iso(pub)
    if p is not None and (now - p).total_seconds() / 3600 > G.HIDE_HOURS:
        status, rankable = "stale", False
    return status, rankable


def implausible(rate, reference, old):
    """Why a new rate cannot be believed, or None. Only compared with a recent good rate."""
    if not old or old.get("status") != "ok" or not old.get("rate") or not old.get("referenceRate") or not reference:
        return None
    move = (rate / old["rate"]) / (reference / old["referenceRate"]) - 1
    return f"rate moved {move * 100:+.1f}% against the market since the last refresh" if abs(move) > QM.MAX_MOVE else None


def entry_id(sid, cc, cur, dst=None):
    return f"{sid}-{cc.lower()}-{cur.lower()}" + (f"-{dst.lower()}" if dst else "")


def build(previous, now, get=G.http_get, post=http_post, sources=SOURCES, gulf_sources=G.SOURCES,
          gulf_previous=None, delay=0.0, log=print, approval_registry="default"):
    previous = previous or {}
    if approval_registry == "default":
        try:
            approval_registry = A.load_registry()
        except (ValueError, OSError) as exc:
            log(f"approval registry unreadable ({exc}); failing closed")
            approval_registry = None
        if approval_registry is None:
            approval_registry = {"schema": 1, "approved": {}, "pending": {}, "rejected": {}}
    gulf_sources, q_gulf = A.filter_approved_sources(gulf_sources, approval_registry, log=log)
    sources, q_pub = A.filter_approved_sources(sources, approval_registry, log=log)
    quarantined = q_gulf + q_pub
    net = Net(get, post, delay)
    stamp = iso(now)
    errors, millis, say = {}, {}, log

    def log(message):
        """Pass the message on and keep the first one per source, so the admin pages can show why it failed."""
        say(message)
        found = re.match(r"([a-z0-9-]+)(?: [a-z ]+)?: (.+)", message)
        if found:
            key = max((i for i in known_ids if found[1] == i or found[1].startswith(i + "-")), key=len, default=None)
            if key:
                errors.setdefault(key, found[2][:160])

    known_ids = {s["id"] for s in gulf_sources} | {s["id"] for s in sources}
    gulf = G.build(gulf_previous or {}, now, get=net.raw, sources=gulf_sources, log=log)

    market = market_reference(net, previous, now, log)
    nrb = safe(lambda: nrb_all(net.get(G.nrb_url(now))), log, "NRB (all currencies)", {})
    if not nrb:
        nrb = previous.get("nrbRates") or {}
    for c, r in (gulf["reference"].get("rates") or {}).items():
        nrb[c] = {"rate": r["rate"], "date": r["date"]}

    prev = {e.get("id"): e for e in previous.get("providers") or [] if isinstance(e, dict)}
    entries, seen = [], set()

    def stamp_fee(fee):
        return {**fee, "fetchedAt": stamp} if fee else None

    def add(sid, provider, cc, url, kind, q):
        src = COUNTRIES[cc][1]
        dst = q["toCurrency"]
        if dst == src or not re.fullmatch(r"[A-Z]{3}", dst):
            return
        name = re.sub(r"[^a-z0-9]+", "-", provider.lower()).strip("-") if q.get("via") else ""
        eid = entry_id(f"{sid}-{name}" if name else sid, cc, dst, q.get("toCountry"))
        if eid in seen:
            return
        ref, ref_kind = reference_for(src, dst, nrb, market)
        if not G.within_bounds(q["rate"], ref):
            log(f"{eid}: rate {q['rate']} outside 5% of reference {ref}")
            return
        problem = implausible(q["rate"], ref, prev.get(eid))
        bad = QM.problems(QM.from_published({"provider": provider, "country": cc, "currency": src, "toCurrency": dst, "toCountry": q.get("toCountry"),
                                             "rate": q["rate"], "sourceUrl": q.get("sourceUrl") or url, "fetchedAt": stamp, "payoutMethod": q.get("payoutMethod"), "via": q.get("via")}), now)
        if problem or bad:
            log(f"{eid}: {problem or 'failed the checks: ' + ', '.join(bad)}")
            return
        e = {"id": eid, "sourceId": sid, "provider": provider, "country": cc, "currency": src, "toCurrency": dst}
        if q.get("toCountry"):
            e["toCountry"] = q["toCountry"]
        e.update(rateType=q.get("rateType") or kind, sourceUrl=q.get("sourceUrl") or url, rate=q["rate"],
                 referenceRate=ref, reference=ref_kind, publishedAt=q.get("publishedAt"), fetchedAt=stamp,
                 status="ok", fee=stamp_fee(q.get("fee")))
        for k in ("via", "payoutMethod"):
            if q.get(k):
                e[k] = q[k]
        e["status"], e["rankable"] = freshness(e, now)
        entries.append(e)
        seen.add(eid)

    # Gulf -> Nepal: reuse the legacy results unchanged.
    sharaf = safe(lambda: f_sharaf(net.get(SHARAF_FEES)), log, "sharaf fees", {}) if any(s["id"] == "sharaf-ae" for s in gulf_sources) else {}
    ime = safe(lambda: f_ime(net.get(IME_FEES)), log, "ime fees", {}) if any(s["id"] == "ime" for s in gulf_sources) else {}
    by_id = {s["id"]: s for s in gulf_sources}
    for g in gulf["providers"]:
        sid = g["id"] if g["id"] in by_id else g["id"].rsplit("-", 1)[0]
        fee = sharaf.get("NPR") if sid == "sharaf-ae" else ime.get(g["country"]) if sid == "ime" else None
        ref = (nrb.get(g["currency"]) or {}).get("rate")
        e = {"id": g["id"], "sourceId": sid, "provider": g["provider"], "country": g["country"], "currency": g["currency"],
             "toCurrency": "NPR", "toCountry": "NP", "rateType": g["rateType"], "sourceUrl": g["sourceUrl"],
             "rate": g["rate"], "referenceRate": ref, "reference": "nrb", "publishedAt": g["publishedAt"],
             "fetchedAt": g["fetchedAt"], "status": g["status"], "rankable": g["rankable"], "fee": stamp_fee(fee)}
        entries.append(e)
        seen.add(e["id"])

    ran = []
    for s in gulf_sources:
        sid = s["id"]
        if sid == "ime":
            ran.append((sid, "JP"))
            r = safe(lambda: ime_japan(net.get(s["fetch"])), log, "ime japan")
            if r:
                add(sid, s["provider"], "JP", s["url"], s["kind"], Q("NPR", r, None, "NP", ime.get("JP")))
            continue
        parser = GULF_MULTI.get(sid)
        if not parser:
            continue
        cc = G.CURRENCY_COUNTRY[s["currencies"][0]]
        ran.append((sid, cc))
        url = UNIVERSAL_ALL if sid == "universal-ae" else s["fetch"]
        rates = safe(lambda: parser(net.get(url)), log, f"{sid} all currencies", {})
        for c, (r, w) in rates.items():
            if c == "NPR":
                continue
            fee = sharaf.get(c) if sid == "sharaf-ae" else None
            add(sid, s["provider"], cc, s["url"], s["kind"], Q(c, r, w, fee=fee))

    for s in sources:
        ran.append((s["id"], s["country"]))
        began = time.monotonic()
        quotes = safe(lambda: s["run"](net, now, log), log, s["id"], [])
        millis[s["id"]] = round((time.monotonic() - began) * 1000)
        for q in quotes:
            add(s["id"], q.get("provider") or s["provider"], s["country"], s["url"], s["kind"], q)

    # Keep the last good value for anything that failed this run.
    active = set(ran)
    for eid, old in prev.items():
        if eid in seen or (old.get("sourceId"), old.get("country")) not in active or old.get("rate") is None:
            continue
        e = {**old, "status": "stale"}
        ref, kind = reference_for(e["currency"], e["toCurrency"], nrb, market)
        if ref:
            e["referenceRate"], e["reference"] = ref, kind
        e["status"], e["rankable"] = freshness(e, now)
        if e["rankable"]:
            entries.append(e)
            seen.add(eid)

    countries = {}
    for cc, (name, cur, _) in COUNTRIES.items():
        mine = [e for e in entries if e["country"] == cc]
        countries[cc] = {"name": name, "currency": cur, "sources": len({e["sourceId"] for e in mine}),
                         "destinations": sorted({e["toCurrency"] for e in mine})}
    used = {e["currency"] for e in entries} | {e["toCurrency"] for e in entries}
    market = {**market, "rates": {k: v for k, v in sorted(market["rates"].items()) if k in used or k == "USD"}}
    data = {
        "schema": 2,
        "generatedAt": stamp,
        "refreshHours": G.REFRESH_HOURS,
        "staleAfterHours": G.STALE_HOURS,
        "hideAfterHours": G.HIDE_HOURS,
        "disclaimer": LABEL,
        "reference": gulf["reference"],
        "nrbRates": nrb,
        "marketReference": market,
        "approval": {
            "enforced": approval_registry is not None,
            "approvedSourceCount": len(gulf_sources) + len(sources),
            "quarantined": quarantined,
        },
        "collection": {
            "retries": net.retried,
            "sources": {i: {k: v for k, v in (("error", errors.get(i)), ("ms", millis.get(i))) if v is not None}
                        for i in sorted(known_ids) if i in errors or i in millis},
        },
        "countries": countries,
        "providers": entries,
    }
    return data, gulf


def coverage(data):
    """{(country, toCurrency): (providers, providers with a verified fee)}"""
    seen, paid = {}, {}
    for e in data["providers"]:
        if not e.get("rankable"):
            continue
        k = (e["country"], e["toCurrency"])
        seen.setdefault(k, set()).add(e["sourceId"])
        if isinstance(e.get("fee"), dict) and e["fee"].get("kind") in ("bands", "samples"):
            paid.setdefault(k, set()).add(e["sourceId"])
    return {k: (len(v), len(paid.get(k, ()))) for k, v in seen.items()}


def write(data, out=OUT, mirror=MIRROR):
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    for p in (out, mirror):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between requests")
    args = ap.parse_args(argv)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    gulf_prev = json.loads(G.OUT.read_text(encoding="utf-8")) if G.OUT.exists() else {}
    now = dt.datetime.now(G.UTC)
    data, gulf = build(previous, now, gulf_previous=gulf_prev, delay=args.delay, log=lambda m: print(m, file=sys.stderr))
    G.write(gulf)
    write(data)
    cov = coverage(data)
    for (cc, cur), (n, f) in sorted(cov.items()):
        print(f"{cc} -> {cur}: {n} providers, {f} with published fee")
    ok = sum(e["status"] == "ok" for e in data["providers"])
    print(f"{ok}/{len(data['providers'])} rates ok across {len(cov)} corridors; reference {data['marketReference']['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
