#!/usr/bin/env python3
"""Fetch published Gulf -> Nepal provider exchange rates for SendRate.

Polite, dependency-free fetcher:
  * one data request per source per run (plus one robots.txt check per host)
  * identifiable User-Agent, timeouts and a response-size cap
  * strict per-source parsers
  * rates more than 5% away from the Nepal Rastra Bank reference are rejected

Writes web/data/gulf-rates.json and mirrors it to docs/data/gulf-rates.json.
"""
import argparse
import datetime as dt
import html
import json
import math
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "data" / "gulf-rates.json"
MIRROR = ROOT / "docs" / "data" / "gulf-rates.json"

USER_AGENT = "SendRateBot/1.0 (+https://anysskc-commits.github.io/sendrate-global/)"
ROBOT_NAME = "sendratebot"
TIMEOUT = 25
MAX_BYTES = 4_000_000
MAX_DEVIATION = 0.05
STALE_HOURS = 12
HIDE_HOURS = 48
REFRESH_HOURS = 0.5
UTC = dt.timezone.utc

COUNTRIES = {
    "QA": ("Qatar", "QAR", 3),
    "AE": ("United Arab Emirates", "AED", 4),
    "SA": ("Saudi Arabia", "SAR", 3),
    "KW": ("Kuwait", "KWD", 3),
    "OM": ("Oman", "OMR", 4),
    "BH": ("Bahrain", "BHD", 3),
}
CURRENCY_COUNTRY = {v[1]: k for k, v in COUNTRIES.items()}
NRB_PAGE = "https://www.nrb.org.np/forex/"
NRB_API = "https://www.nrb.org.np/api/forex/v1/rates"


class ParseError(ValueError):
    pass


# ---------------------------------------------------------------- helpers

def iso(t):
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(s):
    if not s or not isinstance(s, str):
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def number(s):
    s = clean(str(s)).replace(",", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?", s):
        raise ParseError(f"not a number: {s[:40]!r}")
    v = float(s)
    if not math.isfinite(v) or v <= 0:
        raise ParseError("non-positive rate")
    return round(v, 4)


def strip_markup(doc):
    doc = re.sub(r"(?s)<!--.*?-->", " ", doc)
    doc = re.sub(r"(?s)<\?.*?\?>", " ", doc)
    doc = re.sub(r"(?is)<(script|style|noscript|template|svg)\b[^>]*>.*?</\1\s*>", " ", doc)
    return doc


def page_text(doc):
    return clean(re.sub(r"<[^>]+>", " ", strip_markup(doc)))


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack = [], []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            t = []
            self.tables.append(t)
            self.stack.append(t)
        elif tag == "tr" and self.stack:
            self.stack[-1].append([])
        elif tag in ("td", "th") and self.stack:
            if not self.stack[-1]:
                self.stack[-1].append([])
            self.cell = []
        elif tag in ("br", "span", "div", "p") and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.stack:
            self.stack[-1][-1].append(clean("".join(self.cell)))
            self.cell = None
        elif tag == "table" and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def tables(doc):
    p = _Tables()
    p.feed(strip_markup(doc))
    p.close()
    return p.tables


def table_with(doc, header):
    want = [h.lower() for h in header]
    found = []
    for t in tables(doc):
        for i, row in enumerate(t[:3]):
            if [c.lower() for c in row] == want:
                found.append(t[i + 1:])
                break
    if len(found) != 1:
        raise ParseError(f"expected one table with header {header}, found {len(found)}")
    return found[0]


def row_where(rows, col, value, width):
    hits = [r for r in rows if len(r) > col and r[col].strip().upper() == value.upper()]
    if len(hits) != 1:
        raise ParseError(f"expected one {value} row, found {len(hits)}")
    if len(hits[0]) != width:
        raise ParseError(f"unexpected {value} row width {len(hits[0])}")
    return hits[0]


def one_match(pattern, text, flags=re.I):
    hits = re.findall(pattern, text, flags)
    if not hits:
        raise ParseError("rate pattern not found")
    if len(set(hits)) != 1:
        raise ParseError("conflicting rates on page")
    return hits[0]


def local_time(s, fmt, offset):
    try:
        t = dt.datetime.strptime(clean(s), fmt)
    except ValueError:
        return None
    return iso(t.replace(tzinfo=dt.timezone(dt.timedelta(hours=offset))))


def find_time(pattern, text, fmt, offset):
    m = re.search(pattern, text, re.I)
    return local_time(m.group(1), fmt, offset) if m else None


def load_json(doc):
    try:
        return json.loads(doc)
    except ValueError as e:
        raise ParseError("invalid JSON") from e


def single(items):
    items = list(items)
    if len(items) != 1:
        raise ParseError(f"expected one NPR entry, found {len(items)}")
    return items[0]


# ---------------------------------------------------------------- parsers
# Each parser returns {currency: (rate, publishedAt or None)}.

def p_global(doc):
    text = page_text(doc)
    i = text.lower().find("last updated:")
    if i < 0:
        raise ParseError("rate board not found")
    board = text[i:]
    rate = number(one_match(r"\bNPR\s*/\s*QAR\s+(\d+(?:\.\d+)?)\b", board))
    when = find_time(r"Last updated:\s*([A-Za-z]+ \d{1,2}, \d{4}, \d{1,2}:\d{2} [AP]M)", board, "%B %d, %Y, %I:%M %p", 3)
    return {"QAR": (rate, when)}


def p_national(doc):
    rows = table_with(doc, ["FLAG", "COUNTRY", "Currency", "FCY-BUY", "FCY-SELL", "Transfer Rate"])
    return {"QAR": (number(row_where(rows, 2, "NPR", 6)[5]), None)}


def p_city(doc):
    rows = table_with(doc, ["Country", "Currency", "Remittance", "Forex"])
    rate = number(row_where(rows, 1, "NPR", 5)[2])
    when = find_time(r"Last updated On:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", page_text(doc), "%Y-%m-%d %H:%M:%S", 3)
    return {"QAR": (rate, when)}


def p_alzaman(doc):
    rows = table_with(doc, ["CURRENCY NAME", "BUY RATE", "SELL RATE", "TT SELL RATE"])
    return {"QAR": (number(row_where(rows, 0, "NEPAL RUPEE", 4)[3]), None)}


def p_ime(doc):
    rows = table_with(doc, ["Sn", "Flag", "Country Name", "Currency", "Rates"])
    out = {}
    for cur in CURRENCY_COUNTRY:
        hits = [r for r in rows if len(r) == 5 and r[3].upper() == cur]
        if len(hits) > 1:
            raise ParseError(f"duplicate {cur} rows")
        if hits:
            out[cur] = (number(hits[0][4]), None)
    if not out:
        raise ParseError("no Gulf rates found")
    return out


def p_federal(doc):
    text = page_text(doc)
    if "Money transfer rate" not in text:
        raise ParseError("transfer-rate label missing")
    return {"AED": (number(one_match(r"NEPALESE RUPEE\s+(\d+(?:\.\d+)?)\s+NPR\b", text)), None)}


def p_sharaf(doc):
    text = page_text(doc)
    if "1 AED equals" not in text:
        raise ParseError("rate basis missing")
    return {"AED": (number(one_match(r"NPR - NEPAL\s+(\d+(?:\.\d+)?)\s+NPR\b", text)), None)}


def p_multinet(doc):
    rows = table_with(doc, ["CF", "CODE", "T.T RATE", "FC BUY", "FC SELL"])
    return {"AED": (number(row_where(rows, 1, "NPR", 5)[2]), None)}


def p_progoti(doc):
    if "Bank Transfer Rate" not in page_text(doc):
        raise ParseError("transfer-rate label missing")
    rows = table_with(doc, ["Country", "Currency", "Rate (1 AED)"])
    cell = row_where(rows, 1, "NPR", 3)[2]
    m = re.match(r"1 AED =\s*(\d+(?:\.\d+)?)\b", cell)
    if not m:
        raise ParseError("unexpected rate cell")
    return {"AED": (number(m.group(1)), None)}


def p_hadi(doc):
    text = page_text(doc)
    if "Money Transfer Rate" not in text:
        raise ParseError("transfer-rate label missing")
    return {"AED": (number(one_match(r"Nepalese rupee\s+(\d+(?:\.\d+)?)\s+NPR\b", text)), None)}


def p_onyx(doc):
    text = page_text(doc)
    if "Todays Transfer Rate" not in text:
        raise ParseError("transfer-rate label missing")
    return {"AED": (number(one_match(r"Nepalese Rupee\s+(\d+(?:\.\d+)?)\s+NPR\b", text)), None)}


def p_orient(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or d.get("titleText") != "Transfer Rates" or not isinstance(d.get("rateList"), list):
        raise ParseError("unexpected Orient payload")
    e = single(x for x in d["rateList"] if isinstance(x, dict) and x.get("CurrencyCode") == "NPR")
    when = local_time(e.get("LastUpdatedOnDateFormattedString") or d.get("lastUpdatedOnDate") or "", "%d %b %Y %I.%M %p", 4)
    return {"AED": (number(e.get("Rate")), when)}


def p_universal(doc):
    d = load_json(doc)
    if not isinstance(d, dict) or not isinstance(d.get("result"), list):
        raise ParseError("unexpected Universal payload")
    e = single(x for x in d["result"] if isinstance(x, dict) and x.get("currency") == "NPR")
    t = parse_iso(e.get("_updatedAt"))
    return {"AED": (number(e.get("transferRate")), iso(t) if t else None)}


def p_kbe(doc):
    rows = table_with(doc, ["Currency", "Rate per unit", "Rate per KD", "Last Updated"])
    r = row_where(rows, 0, "NPR", 4)
    when = local_time(r[3], "%d-%m-%Y %I:%M:%p", 3)
    return {"KWD": (number(r[2]), when)}


def p_pk(doc):
    rows = table_with(doc, ["Country", "Remittance", "FOREX"])
    if not rows or [c.lower() for c in rows[0]] != ["", "tt", "cash pay", "buy", "sell"]:
        raise ParseError("unexpected PK sub-header")
    rate = number(row_where(rows, 0, "NEPAL", 5)[1])
    m = re.search(r"Today.s Exchange Rates\s+(\d{2}/\d{2}/\d{4})", page_text(doc))
    when = None
    if m:
        try:
            when = dt.datetime.strptime(m.group(1), "%d/%m/%Y").date().isoformat()
        except ValueError:
            when = None
    return {"OMR": (rate, when)}


def p_ajx(doc):
    d = load_json(doc)
    if not isinstance(d, list):
        raise ParseError("unexpected Al Jadeed payload")
    e = single(x for x in d if isinstance(x, dict) and x.get("currency_code") == "NPR")
    t = parse_iso(e.get("updated_at"))
    return {"OMR": (number(e.get("tt_rate")), iso(t) if t else None)}


def S(id, provider, url, parser, currencies, kind, fetch=None):
    return dict(id=id, provider=provider, url=url, fetch=fetch or url, parser=parser, currencies=currencies, kind=kind)


UNIVERSAL_QUERY = urlparse.quote('*[_type=="exchange-rates"&&currency=="NPR"]{currency,transferRate,_updatedAt}', safe="")

SOURCES = [
    S("global-exchange-qa", "Global Exchange", "https://www.globalexchange.com.qa/", p_global, ["QAR"], "Published exchange rate"),
    S("national-exchange-qa", "National Exchange", "https://nationalexchangeqatar.com/", p_national, ["QAR"], "Transfer rate"),
    S("city-exchange-qa", "City Exchange", "https://cityexchange.qa/currency_rate", p_city, ["QAR"], "Remittance rate"),
    S("al-zaman-qa", "Al Zaman Exchange", "https://alzamanexchange.com.qa/live-currency-rates/", p_alzaman, ["QAR"], "TT sell rate"),
    S("ime", "IME Remit", "https://imeremit.com.np/exchange-rate/", p_ime, ["QAR", "AED", "KWD", "BHD"], "Remittance rate"),
    S("federal-ae", "Federal Exchange", "https://federalexchange.ae/", p_federal, ["AED"], "Money transfer rate"),
    S("sharaf-ae", "Sharaf Exchange", "https://www.sharafexchange.ae/", p_sharaf, ["AED"], "Published exchange rate"),
    S("multinet-ae", "Multinet Trust Exchange", "https://www.multinettrust.com/rates/", p_multinet, ["AED"], "T.T rate"),
    S("progoti-ae", "Progoti Exchange", "https://www.progotiexchange.com/", p_progoti, ["AED"], "Bank transfer rate"),
    S("hadi-ae", "Hadi Express Exchange", "https://hadiexchange.ae/", p_hadi, ["AED"], "Money transfer rate"),
    S("onyx-ae", "Onyx Exchange", "https://onyx-exchange.com/", p_onyx, ["AED"], "Transfer rate"),
    S("orient-ae", "Orient Exchange", "https://www.orientexchange.com/Orient/CurrencyRates", p_orient, ["AED"], "Transfer rate",
      "https://www.orientexchange.com/Orient/GetExchangeRates"),
    S("universal-ae", "Universal Exchange Center", "https://www.universalexchange.net/transfer-rates", p_universal, ["AED"], "Bank transfer rate",
      "https://zlkh0802.apicdn.sanity.io/v2021-10-21/data/query/production?query=" + UNIVERSAL_QUERY),
    S("kbe-kw", "Kuwait Bahrain Exchange (KBE)", "https://kbe.com.kw/currencyrate.php", p_kbe, ["KWD"], "Transfer rate"),
    S("pk-om", "Purshottam Kanji Exchange", "https://www.pkexchange.com.om/rates/", p_pk, ["OMR"], "Remittance TT rate"),
    S("ajx-om", "Al Jadeed Exchange", "https://aljadeedexchange.com.om/rate", p_ajx, ["OMR"], "TT rate",
      "https://api.aljadeedexchange.com.om/api/currency-rates/"),
]


# ---------------------------------------------------------------- network

def http_get(url):
    req = urlrequest.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"})
    with urlrequest.urlopen(req, timeout=TIMEOUT) as resp:
        body = resp.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("response too large")
        charset = resp.headers.get_content_charset() or "utf-8"
        return body.decode(charset, "replace")


def robots_allows(text, path):
    """RFC 9309 matching: most specific group, longest rule wins, Allow wins ties."""
    groups, agents, rules, in_rules = [], [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, val = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(val.lower())
        elif key in ("allow", "disallow"):
            in_rules = True
            if val:
                rules.append((key == "allow", val))
    if agents:
        groups.append((agents, rules))
    chosen = [r for a, r in groups if ROBOT_NAME in a] or [r for a, r in groups if "*" in a]
    best = (-1, True)
    for group in chosen:
        for allow, pat in group:
            rx = re.escape(pat).replace(r"\*", ".*")
            if rx.endswith(r"\$"):
                rx = rx[:-2] + "$"
            if re.match(rx, path):
                cand = (len(pat), allow)
                if cand > best:
                    best = cand
    return best[1]


class Robots:
    def __init__(self, get=http_get):
        self.get, self.cache, self.errors = get, {}, {}

    def allowed(self, url):
        u = urlparse.urlsplit(url)
        host = f"{u.scheme}://{u.netloc}"
        if host not in self.cache:
            try:
                self.cache[host] = self.get(host + "/robots.txt")
            except urlerror.HTTPError as e:
                # 4xx: no robots file. 5xx: treat as disallowed (RFC 9309).
                self.cache[host] = "" if 400 <= e.code < 500 and e.code != 429 else None
                self.errors[host] = f"HTTP {e.code}"
            except Exception as e:
                self.cache[host] = None
                self.errors[host] = f"{type(e).__name__}: {e}"[:80]
        text = self.cache[host]
        if text is None:
            return False
        if "<html" in text[:2000].lower() or "<!doctype" in text[:2000].lower():
            return True
        return robots_allows(text, (u.path or "/") + ("?" + u.query if u.query else ""))

    def reason(self, url):
        u = urlparse.urlsplit(url)
        host = f"{u.scheme}://{u.netloc}"
        if self.cache.get(host, "") is None:
            return f"robots.txt unavailable ({self.errors.get(host, 'unknown')})"
        return "blocked by robots.txt"


# ---------------------------------------------------------------- NRB

def parse_nrb(doc):
    d = load_json(doc)
    try:
        payload = d["data"]["payload"]
    except (KeyError, TypeError) as e:
        raise ParseError("unexpected NRB payload") from e
    if not payload:
        raise ParseError("NRB returned no days")
    day = max(payload, key=lambda p: p.get("date", ""))
    out = {}
    for r in day.get("rates", []):
        c = r.get("currency") or {}
        cur = c.get("iso3")
        if cur in CURRENCY_COUNTRY:
            unit = number(c.get("unit", 1))
            buy, sell = number(r.get("buy")), number(r.get("sell"))
            out[cur] = {
                "rate": round(buy / unit, 4),
                "buy": round(buy / unit, 4),
                "sell": round(sell / unit, 4),
                "date": day["date"],
                "publishedOn": day.get("published_on"),
            }
    missing = set(CURRENCY_COUNTRY) - set(out)
    if missing:
        raise ParseError(f"NRB missing {sorted(missing)}")
    return out


def nrb_url(now):
    today = (now + dt.timedelta(hours=5, minutes=45)).date()
    q = urlparse.urlencode({"from": (today - dt.timedelta(days=7)).isoformat(), "to": today.isoformat(), "page": 1, "per_page": 10})
    return f"{NRB_API}?{q}"


def within_bounds(rate, reference):
    if not reference or reference <= 0 or not rate or rate <= 0:
        return False
    return abs(rate - reference) / reference <= MAX_DEVIATION


# ---------------------------------------------------------------- freshness

def published_time(value, country):
    """Timestamp used to judge a provider's own publication time."""
    if not value:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        tz = dt.timezone(dt.timedelta(hours=COUNTRIES[country][2]))
        return dt.datetime.fromisoformat(value).replace(tzinfo=tz) + dt.timedelta(days=1)
    return parse_iso(value)


def freshness(entry, now):
    fetched = parse_iso(entry.get("fetchedAt"))
    if entry.get("rate") is None or fetched is None:
        return "failed", False
    age = (now - fetched).total_seconds() / 3600
    status = entry.get("status") or "ok"
    if age > STALE_HOURS:
        status = "stale"
    rankable = age <= HIDE_HOURS
    pub = published_time(entry.get("publishedAt"), entry["country"])
    if pub is not None and (now - pub).total_seconds() / 3600 > HIDE_HOURS:
        status, rankable = "stale", False
    return status, rankable


# ---------------------------------------------------------------- build

def build(previous, now, get=http_get, sources=SOURCES, delay=0.0, log=print):
    previous = previous or {}
    prev_entries = {e["id"]: e for e in previous.get("providers", []) if isinstance(e, dict) and "id" in e}
    prev_ref = (previous.get("reference") or {}).get("rates") or {}
    robots = Robots(get)
    stamp = iso(now)

    ref_url = nrb_url(now)
    try:
        if not robots.allowed(ref_url):
            raise PermissionError("robots.txt disallows NRB API")
        ref_rates = parse_nrb(get(ref_url))
        reference = {"status": "ok", "fetchedAt": stamp, "rates": ref_rates}
    except Exception as e:
        log(f"NRB failed: {e}")
        old = previous.get("reference") or {}
        reference = {"status": "stale" if prev_ref else "failed", "fetchedAt": old.get("fetchedAt"), "rates": prev_ref}
    reference = {"name": "Nepal Rastra Bank", "basis": "Official buy rate", "sourceUrl": NRB_PAGE, **reference}

    entries = []
    for n, src in enumerate(sources):
        if delay and n:
            time.sleep(delay)
        parsed, err = {}, None
        try:
            for target in (src["url"], src["fetch"]):
                if not robots.allowed(target):
                    raise PermissionError(robots.reason(target))
            parsed = src["parser"](get(src["fetch"]))
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:160]
        for cur in src["currencies"]:
            country = CURRENCY_COUNTRY[cur]
            eid = src["id"] if len(src["currencies"]) == 1 else f"{src['id']}-{cur.lower()}"
            base = {"id": eid, "provider": src["provider"], "country": country, "currency": cur,
                    "rateType": src["kind"], "sourceUrl": src["url"], "fee": None}
            problem = err
            if not problem and cur not in parsed:
                problem = "currency not listed"
            if not problem:
                rate, published = parsed[cur]
                ref = (reference["rates"].get(cur) or {}).get("rate")
                if not within_bounds(rate, ref):
                    problem = f"rate {rate} outside 5% of NRB reference {ref}"
            if not problem:
                entry = {**base, "rate": rate, "publishedAt": published, "fetchedAt": stamp, "status": "ok"}
            else:
                old = prev_entries.get(eid)
                if old and old.get("rate") is not None:
                    entry = {**base, "rate": old["rate"], "publishedAt": old.get("publishedAt"),
                             "fetchedAt": old.get("fetchedAt"), "status": "stale"}
                else:
                    entry = {**base, "rate": None, "publishedAt": None, "fetchedAt": None, "status": "failed"}
                log(f"{eid}: {problem}")
            entry["status"], entry["rankable"] = freshness(entry, now)
            entries.append(entry)

    countries = {}
    for cc, (name, cur, _) in COUNTRIES.items():
        countries[cc] = {"name": name, "currency": cur,
                         "sources": sum(1 for e in entries if e["country"] == cc)}
    return {
        "schema": 1,
        "generatedAt": stamp,
        "refreshHours": REFRESH_HOURS,
        "staleAfterHours": STALE_HOURS,
        "hideAfterHours": HIDE_HOURS,
        "disclaimer": "Published exchange rates · fees not included · not a live executable quote",
        "reference": reference,
        "countries": countries,
        "providers": entries,
    }


def write(data, out=OUT, mirror=MIRROR):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    for p in (out, mirror):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between sources")
    args = ap.parse_args(argv)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    now = dt.datetime.now(UTC)
    data = build(previous, now, delay=args.delay, log=lambda m: print(m, file=sys.stderr))
    write(data)
    for e in data["providers"]:
        print(f"{e['country']} {e['currency']} {e['provider']:<32} {e['rate']!s:>10} {e['status']}")
    ok = sum(e["status"] == "ok" for e in data["providers"])
    print(f"{ok}/{len(data['providers'])} provider rates ok; NRB {data['reference']['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
