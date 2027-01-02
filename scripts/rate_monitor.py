#!/usr/bin/env python3
"""Turn each rate refresh into monitoring data. Standard library only, no network.

Reads  web/data/published-rates.json, config/provider-research.json, web/providers-db.js
Writes (to web/data/ and docs/data/)
  providers.json       every known provider with its integration and verification status
  coverage.json        sending country -> receiving country matrix
  history-XX.json      one rate per provider corridor per UTC day, by sending country
  source-health.json   per-source success, last error, consecutive failures and rate discrepancies
  acquisition.json     how each provider's prices are, or could be, obtained

Run after scripts/fetch_published_rates.py. With --alert-file it also writes a
Markdown report when a source has newly crossed the failure limit.
"""
import argparse
import datetime as dt
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquisition_matrix as M  # noqa: E402
import admin_approval as A  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "data"
DOCS = ROOT / "docs" / "data"
UTC = dt.timezone.utc

HISTORY_DAYS = 400
MAX_EVENTS = 200
FAIL_LIMIT = 6            # consecutive failed refreshes (about 3 hours) before an alert
OUTLIER_PCT = 1.5         # away from the corridor median (needs 3+ providers)
JUMP_PCT = 1.5            # day-on-day move not explained by the reference rate

REASONS = {
    "terms_restrict": "The provider's terms restrict republishing its rates",
    "access_blocked": "The provider's site refused or did not answer our collector",
    "robots_or_access": "The provider's robots.txt does not clearly allow collection",
    "no_public_rate": "No usable public transfer rate was found on the provider's site",
    "partner_only": "Rates need a partner agreement with the provider",
    "not_reviewed": "Not reviewed yet",
}
# The receiving country shown when a provider publishes a rate by currency only.
CURRENCY_HOME = {
    "AED": "AE", "AUD": "AU", "BDT": "BD", "BHD": "BH", "BRL": "BR", "CAD": "CA", "CHF": "CH", "CNY": "CN",
    "COP": "CO", "CRC": "CR", "DOP": "DO", "EGP": "EG", "GBP": "GB", "GHS": "GH", "GTQ": "GT", "HKD": "HK",
    "HNL": "HN", "IDR": "ID", "INR": "IN", "JOD": "JO", "JPY": "JP", "KES": "KE", "KHR": "KH", "KRW": "KR",
    "KWD": "KW", "LKR": "LK", "MAD": "MA", "MNT": "MN", "MXN": "MX", "MYR": "MY", "NAD": "NA", "NPR": "NP",
    "NZD": "NZ", "OMR": "OM", "PEN": "PE", "PHP": "PH", "PKR": "PK", "PLN": "PL", "QAR": "QA", "SAR": "SA",
    "SGD": "SG", "THB": "TH", "TZS": "TZ", "UGX": "UG", "USD": "US", "VND": "VN", "ZAR": "ZA", "ZMW": "ZM",
}
BANK_KINDS = re.compile(r"credit to account|account deposit|bank credit|bank transfer", re.I)


def iso(t):
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(name, data, compact=False, dirs=(WEB, DOCS)):
    text = json.dumps(data, ensure_ascii=False, **({"separators": (",", ":")} if compact else {"indent": 1})) + "\n"
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text, encoding="utf-8")


def load_feed(path=ROOT / "web" / "providers-db.js"):
    """Providers seen in live Wise comparison responses (written by build_provider_db.mjs)."""
    text = Path(path).read_text(encoding="utf-8")
    start = text.find("var DB = {")
    if start < 0:
        raise ValueError("providers-db.js has no DB object")
    return json.JSONDecoder().raw_decode(text, start + len("var DB = "))[0]


def destination(entry):
    """(country or None, currency). EUR has no single country, so it stays by currency."""
    return entry.get("toCountry") or CURRENCY_HOME.get(entry["toCurrency"]), entry["toCurrency"]


def has_fee(entry):
    return isinstance(entry.get("fee"), dict) and entry["fee"].get("kind") in ("bands", "samples")


# ---------------------------------------------------------------- provider directory

def build_directory(published, research, feed, now):
    out, listed = {}, {r["id"]: r for r in research["providers"]}
    for e in published["providers"]:
        pid = re.sub(r"[^a-z0-9]+", "-", e["provider"].lower().replace("é", "e")).strip("-")
        p = out.setdefault(pid, {
            "id": pid, "name": e["provider"], "category": "exchange_house" if "exchange" in e["provider"].lower() or "biieco" in pid else "money_transfer",
            "website": e["sourceUrl"], "sendCountries": set(), "receiveCountries": set(), "currencies": set(), "payoutMethods": set(),
            "integration": "published_rates", "verification": "automated_checks", "method": "Automated read of the provider's public rate page",
            "sourceUrl": e["sourceUrl"], "via": e.get("via"), "sourceIds": set(), "corridors": set(), "rateCorridors": set(), "feeCorridors": set(), "lastUpdated": None,
        })
        if p["via"] and not e.get("via"):          # the provider's own page beats a third party
            p.update(via=None, website=e["sourceUrl"], sourceUrl=e["sourceUrl"], method="Automated read of the provider's public rate page")
        elif e.get("via") and p["via"]:
            p.update(website=(listed.get(pid) or {}).get("website"), method=f"Checked by {e['via']}, which allows reuse with a link")
        cc, cur = destination(e)
        p["sendCountries"].add(e["country"])
        if cc:
            p["receiveCountries"].add(cc)
        p["currencies"].update((e["currency"], cur))
        p["sourceIds"].add(e["sourceId"])
        key = f"{e['country']}>{cc or ''}:{cur}"
        p["corridors"].add(key)
        if e.get("rankable"):
            p["rateCorridors"].add(key)
        if has_fee(e):
            p["feeCorridors"].add(key)
        if BANK_KINDS.search(e.get("rateType") or ""):
            p["payoutMethods"].add("bank_deposit")
        if e.get("payoutMethod"):
            p["payoutMethods"].add(e["payoutMethod"])
        p["lastUpdated"] = max(filter(None, (p["lastUpdated"], e.get("fetchedAt"))), default=None)
    for p in out.values():
        p.pop("via")
        p["corridorCount"] = len(p["rateCorridors"])
        p["feeCorridorCount"] = len(p.pop("feeCorridors"))
        p.pop("corridors")
        if not p.pop("rateCorridors"):
            p["verification"] = "stale"

    by_id = {r["id"]: r for r in research["providers"]}
    for f in feed["providers"]:
        if f["apiIntegrationStatus"] != "live-via-wise-comparison":
            continue
        r = by_id.get(f["id"], {})
        out[f["id"]] = {
            "id": f["id"], "name": r.get("name") or f["name"], "category": r.get("category") or ("bank" if f["institutionType"] == "bank" else "money_transfer"),
            "website": r.get("website"), "sendCountries": set(f["sendingCountries"]) | set(r.get("sendCountries", [])),
            "receiveCountries": set(f["receivingCountries"]), "currencies": set(f["sendingCurrencies"]) | set(f["receivingCurrencies"]),
            "payoutMethods": set(f.get("payoutMethods") or []) | {"bank_deposit"}, "integration": "live_quotes", "verification": "seen_in_live_feed",
            "method": "Wise Comparison API, requested when a visitor compares", "sourceUrl": "https://wise.com/",
            "sourceIds": set(), "corridorCount": len(f["verifiedCorridors"]), "feeCorridorCount": len(f["verifiedCorridors"]),
            "lastUpdated": f["lastVerifiedAt"],
        }
    for r in research["providers"]:
        if r["id"] in out:
            continue
        out[r["id"]] = {
            "id": r["id"], "name": r["name"], "category": r["category"], "website": r["website"], "sendCountries": set(r["sendCountries"]),
            "receiveCountries": set(), "currencies": set(), "payoutMethods": set(), "integration": "directory_only",
            "verification": "site_reviewed" if r["reviewedOn"] else "unverified", "method": None, "sourceUrl": None, "sourceIds": set(),
            "corridorCount": 0, "feeCorridorCount": 0, "lastUpdated": None, "reviewedOn": r["reviewedOn"],
            "reasonCode": r["reasonCode"], "reason": REASONS[r["reasonCode"]],
        }
    rows = [{k: sorted(v) if isinstance(v, set) else v for k, v in p.items()} for p in out.values()]
    order = {"live_quotes": 0, "published_rates": 1, "directory_only": 2}
    rows.sort(key=lambda p: (order[p["integration"]], p["name"].lower()))
    count = lambda k: sum(p["integration"] == k for p in rows)  # noqa: E731
    return {
        "schema": 1, "generatedAt": iso(now),
        "note": "Only providers marked live_quotes or published_rates have rate data. directory_only providers are listed for information and are never ranked. Empty lists mean not recorded, not unsupported.",
        "counts": {"total": len(rows), "liveQuotes": count("live_quotes"), "publishedRates": count("published_rates"), "directoryOnly": count("directory_only")},
        "providers": rows,
    }


# ---------------------------------------------------------------- corridor matrix

def build_coverage(published, directory, feed, now):
    cor = {}

    def get(frm, to, cur):
        return cor.setdefault((frm, to, cur), {"from": frm, "to": to, "toCurrency": cur, "published": set(), "withFee": set(),
                                               "live": set(), "payouts": set(), "lastUpdated": None, "best": None})
    for e in published["providers"]:
        if not e.get("rankable"):
            continue
        cc, cur = destination(e)
        c = get(e["country"], cc, cur)
        c["published"].add(e["provider"])
        if has_fee(e):
            c["withFee"].add(e["provider"])
        if BANK_KINDS.search(e.get("rateType") or ""):
            c["payouts"].add("bank_deposit")
        c["lastUpdated"] = max(filter(None, (c["lastUpdated"], e["fetchedAt"])))
        if c["best"] is None or e["rate"] > c["best"]:
            c["best"] = e["rate"]
    for f in feed["providers"]:
        for v in f.get("verifiedCorridors") or []:
            m = re.fullmatch(r"([A-Z]{2})->([A-Z]{2}):([A-Z]{3})->([A-Z]{3})", v)
            if m:
                c = get(m[1], None if m[4] == "EUR" and (m[1], m[2], "EUR") not in cor else m[2], m[4])
                c["live"].add(f["name"])
                # The feed's documentation: bank transfer in and bank transfer out only.
                c["payouts"].update(f.get("payoutMethods") or ["bank_deposit"])
    known = {}
    for p in directory["providers"]:
        if p["integration"] == "directory_only":
            for cc in p["sendCountries"]:
                known.setdefault(cc, []).append(p["name"])
    rows = []
    for (frm, to, cur), c in cor.items():
        names = c["published"] | c["live"]
        rows.append({
            "from": frm, "to": to, "toCurrency": cur, "providers": len(names), "published": sorted(c["published"]),
            "liveSeen": sorted(c["live"] - c["published"]), "withFee": len(c["withFee"] | c["live"]), "payouts": sorted(c["payouts"]),
            "bestPublishedRate": c["best"], "lastUpdated": c["lastUpdated"],
        })
    rows.sort(key=lambda r: (-r["providers"], r["from"], r["to"] or "", r["toCurrency"]))
    return {
        "schema": 1, "generatedAt": iso(now), "feedCheckedAt": feed["generatedAt"],
        "note": "published: providers whose own rate page is read every 30 minutes. liveSeen: providers returned by the live comparison feed when it was last surveyed; quotes are fetched again for every comparison.",
        "summary": {"corridors": len(rows), "withThreeOrMore": sum(r["providers"] >= 3 for r in rows), "singleProvider": sum(r["providers"] == 1 for r in rows),
                    "sendingCountries": len({r["from"] for r in rows})},
        "corridors": rows,
        "knownWithoutRates": {k: sorted(v) for k, v in sorted(known.items())},
    }


# ---------------------------------------------------------------- history

def update_history(hist, published, now):
    """hist: {country: {"dates": [...], "series": {entry id: [rate or null]}}}. Returns the same shape."""
    day = now.astimezone(UTC).date().isoformat()
    cutoff = (now.astimezone(UTC).date() - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    nrb = published.get("nrbRates") or {}
    market = (published.get("marketReference") or {}).get("rates") or {}
    for e in published["providers"]:
        if e.get("status") != "ok" or not e.get("rate"):
            continue
        h = hist.setdefault(e["country"], {"schema": 1, "country": e["country"], "currency": e["currency"], "dates": [], "labels": {}, "series": {}})
        if not h["dates"] or h["dates"][-1] != day:
            if h["dates"] and h["dates"][-1] > day:
                continue
            h["dates"].append(day)
            for s in h["series"].values():
                s.append(None)
        n = len(h["dates"])

        def put(key, value, label):
            s = h["series"].setdefault(key, [None] * n)
            s[-1] = value
            h["labels"][key] = label
        put(e["id"], e["rate"], [e["provider"], e["toCurrency"], e.get("toCountry")])
        ref = (nrb.get(e["currency"]) or {}).get("rate") if e["toCurrency"] == "NPR" else None
        if not ref and market.get(e["currency"]) and market.get(e["toCurrency"]):
            ref = float(f"{market[e['toCurrency']] / market[e['currency']]:.6g}")
        if ref:
            put("ref:" + e["toCurrency"], ref, ["Reference rate", e["toCurrency"], None])
    for h in hist.values():
        drop = sum(d < cutoff for d in h["dates"])
        if drop:
            h["dates"] = h["dates"][drop:]
            h["series"] = {k: v[drop:] for k, v in h["series"].items()}
        h["series"] = {k: v for k, v in h["series"].items() if any(x is not None for x in v)}
        h["labels"] = {k: v for k, v in h["labels"].items() if k in h["series"]}
    return hist


def last_two(series):
    vals = [v for v in series if v is not None]
    return (vals[-2], vals[-1]) if len(vals) > 1 else (None, vals[-1] if vals else None)


def find_discrepancies(published, hist):
    out, groups = [], {}
    for e in published["providers"]:
        if e.get("rankable") and e.get("status") == "ok":
            groups.setdefault((e["country"], destination(e)), []).append(e)
    for rows in groups.values():
        by_source = {e["sourceId"]: e for e in rows}
        if len(by_source) < 3:
            continue
        med = statistics.median(e["rate"] for e in by_source.values())
        for e in by_source.values():
            pct = (e["rate"] / med - 1) * 100
            if abs(pct) >= OUTLIER_PCT:
                out.append({"type": "outlier", "id": e["id"], "provider": e["provider"], "rate": e["rate"], "median": round(med, 6), "percent": round(pct, 2)})
    for e in published["providers"]:
        h = hist.get(e["country"]) or {}
        s, r = (h.get("series") or {}).get(e["id"]), (h.get("series") or {}).get("ref:" + e["toCurrency"])
        if e.get("status") != "ok" or not s:
            continue
        old, new = last_two(s)
        if not old:
            continue
        r_old, r_new = last_two(r or [])
        move = (new / old - 1) * 100 - ((r_new / r_old - 1) * 100 if r_old else 0)
        if abs(move) >= JUMP_PCT:
            out.append({"type": "jump", "id": e["id"], "provider": e["provider"], "rate": new, "previous": old, "percent": round(move, 2)})
    return sorted(out, key=lambda d: -abs(d["percent"]))


# ---------------------------------------------------------------- source health

def update_health(prev, published, sources, now, unapproved=None):
    """Returns (health, newly failing sources). `unapproved` is {source id: status} from the approval registry."""
    prev = prev or {}
    stamp, old = published["generatedAt"], prev.get("sources") or {}
    repeat = prev.get("refreshAt") == stamp      # same refresh processed twice: do not count it again
    notes = (published.get("collection") or {}).get("sources") or {}
    quarantined = {q["id"]: q["status"] for q in (published.get("approval") or {}).get("quarantined") or []} | (unapproved or {})
    rows, newly, events = {}, [], list(prev.get("events") or [])
    for sid, s in sorted(sources.items()):
        mine = [e for e in published["providers"] if e["sourceId"] == sid]
        fresh = [e for e in mine if e.get("fetchedAt") == stamp]
        was = old.get(sid) or {}
        state = "disabled" if sid in quarantined else "ok" if fresh else "failing"
        fails = was.get("consecutiveFailures", 0)
        if state == "failing":
            fails += 0 if repeat else 1
        else:
            fails = 0
        last_ok = stamp if state == "ok" else was.get("lastSuccess") or max((e["fetchedAt"] for e in mine if e.get("fetchedAt")), default=None)
        rows[sid] = {"provider": s["provider"], "state": state, "rates": len(fresh), "consecutiveFailures": fails, "lastSuccess": last_ok,
                     "runs": was.get("runs", 0) + (0 if repeat or state == "disabled" else 1),
                     "failures": was.get("failures", 0) + (1 if state == "failing" and not repeat else 0)}
        seen = notes.get(sid) or {}
        # A source can answer and still have single rates rejected, so the error is kept next to the state.
        rows[sid].update({k: v for k, v in (("lastError", seen.get("error") or (was.get("lastError") if state == "failing" else None)),
                                            ("ms", seen.get("ms")), ("approval", quarantined.get(sid))) if v is not None})
        if was.get("state") and was["state"] != state:
            events.append({"at": stamp, "source": sid, "from": was["state"], "to": state})
        if fails >= FAIL_LIMIT and was.get("consecutiveFailures", 0) < FAIL_LIMIT:
            newly.append(sid)
    counts = {k: sum(r["state"] == k for r in rows.values()) for k in ("ok", "failing", "disabled")}
    return {"schema": 1, "generatedAt": iso(now), "refreshAt": stamp, "counts": counts, "failureLimit": FAIL_LIMIT,
            "referenceStatus": {"nrb": published["reference"]["status"], "market": published["marketReference"]["status"]},
            "sources": rows, "events": events[-MAX_EVENTS:]}, newly


def alert_text(newly, health):
    lines = ["These rate sources have failed " + str(FAIL_LIMIT) + " refreshes in a row:", ""]
    for sid in newly:
        r = health["sources"][sid]
        lines.append(f"- **{r['provider']}** (`{sid}`), last success {r['lastSuccess'] or 'never'}" + (f": {r['lastError']}" if r.get("lastError") else ""))
    lines += ["", "Their rates are marked stale after 12 hours and hidden after 48 hours. To switch a source off, comment `/reject <id>` on an issue."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- command line

def read_history(folder=WEB):
    return {p.stem.split("-")[1]: load(p) for p in sorted(Path(folder).glob("history-??.json"))}


def backfill():
    """Rebuild daily history from every committed published-rates.json."""
    path = "docs/data/published-rates.json"
    log = subprocess.run(["git", "log", "--reverse", "--format=%H", "--", path], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    hist = {}
    for sha in log:
        raw = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        when = parse_iso(data.get("generatedAt"))
        if when and data.get("schema") == 2:
            update_history(hist, data, when)
    return hist


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--alert-file", help="write a Markdown report here when a source newly reaches the failure limit")
    ap.add_argument("--backfill", action="store_true", help="rebuild history from git before processing the current file")
    args = ap.parse_args(argv)
    now = dt.datetime.now(UTC)
    published = load(WEB / "published-rates.json")
    research, feed = load(ROOT / "config" / "provider-research.json"), load_feed()
    refreshed = parse_iso(published["generatedAt"])
    hist = update_history(backfill() if args.backfill else read_history(), published, refreshed)
    directory = build_directory(published, research, feed, refreshed)
    coverage = build_coverage(published, directory, feed, refreshed)
    sources, registry = A.all_code_sources(), A.load_registry()
    unapproved = {i: A.check_source(s, registry)[0] for i, s in sources.items()}
    health, newly = update_health(load(WEB / "source-health.json"), published, sources, now, {i: s for i, s in unapproved.items() if s != "approved"})
    health["discrepancies"] = find_discrepancies(published, hist)
    save("providers.json", directory)
    save("coverage.json", coverage)
    save("source-health.json", health)
    save("acquisition.json", M.build(directory, coverage, health, published, load(WEB / "benchmarks.json"), research), compact=True)
    for cc, h in hist.items():
        save(f"history-{cc}.json", h, compact=True)
    if args.alert_file and newly:
        Path(args.alert_file).write_text(alert_text(newly, health), encoding="utf-8")
    print(json.dumps({"providers": directory["counts"], "corridors": coverage["summary"], "sources": health["counts"],
                      "discrepancies": len(health["discrepancies"]), "newlyFailing": newly}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
