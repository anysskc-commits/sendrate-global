#!/usr/bin/env python3
"""How SendRate gets, or could get, each provider's prices. Standard library only, no network.

rate_monitor.py writes the result to web/data/acquisition.json with every refresh.
Run by hand to write a spreadsheet: python scripts/acquisition_matrix.py architecture/acquisition-matrix.csv

Classes
  A  live quote source in use            B  public API in use
  C  public price page read with permission checks
  D  needs the provider's permission or paid third-party data
  E  a person can check it: manual entry by an administrator or a reviewed submission
  F  no usable source found
"""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLASSES = {
    "A": "Live quote source in use", "B": "Public rate API in use", "C": "Public price page in use", "D": "Needs permission or paid data",
    "E": "Needs a manual check", "F": "No usable source found",
}
BY_REASON = {"terms_restrict": "D", "partner_only": "D", "access_blocked": "E", "robots_or_access": "E", "no_public_rate": "F", "not_reviewed": "F"}
NEXT = {
    "A": "Keep. Checked again with every comparison.",
    "B": "Keep. Refreshed every 30 minutes.",
    "C": "Keep. Refreshed every 30 minutes.",
    "D": "Ask for written permission or partner access, or license commercial data such as FXC Intelligence. Do not collect or republish without it.",
    "E": "An administrator can enter a rate they have seen on the provider's own page, with its address and time. Do not automate.",
    "F": "Look again when the provider publishes a rate. Until then link to its site.",
}
# Sources read through a JSON endpoint that the provider's own public calculator uses.
API_SOURCES = {"expresslinks-gb", "unitylink-gb", "kangaroo-au", "felix-us", "universal-ae", "omt-gb"}


def key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower().replace("é", "e"))


def build(directory, coverage, health, published, benchmarks, research):
    surveyed, notes = (benchmarks or {}).get("providers") or {}, {r["id"]: r for r in research["providers"]}
    stale = {e["sourceId"] for e in published["providers"] if e.get("status") == "stale"}
    rows = []
    for p in directory["providers"]:
        live, sources = p["integration"] == "live_quotes", [health["sources"][s] for s in p["sourceIds"] if s in health["sources"]]
        note = notes.get(p["id"]) or {}
        if live:
            cls, category = "A", "verified_quote"
        elif p["integration"] == "published_rates":
            cls, category = "B" if set(p["sourceIds"]) <= API_SOURCES else "C", "observed_rate"
        else:
            cls, category = BY_REASON[p["reasonCode"]], None
        own = p["id"] == "wise"
        seen = surveyed.get(key(p["name"]))
        runs, failures = sum(s["runs"] for s in sources), sum(s["failures"] for s in sources)
        fees = "all" if live else "none" if not p["feeCorridorCount"] else "all" if p["feeCorridorCount"] >= p["corridorCount"] else "some"
        rows.append({
            "id": p["id"], "name": p["name"], "type": p["category"], "class": cls, "category": category,
            "sendCountries": p["sendCountries"], "receiveCountries": p["receiveCountries"], "currencies": p["currencies"],
            "sourceMethod": "comparison_api" if live else "third_party_api" if p["sourceIds"] == ["omt-gb"] else "public_page" if category else None,
            "source": ("Wise's own quote" if own else "Collected by Wise about once an hour and adjusted to the current market rate") if live else p["sourceUrl"],
            "liveNow": live and p["corridorCount"] > 0, "fees": fees if category else None,
            "payout": ("quoted" if live else "calculated where the fee is published" if fees != "none" else "before fees only") if category else None,
            "payoutMethods": ["bank_deposit"] if live else p["payoutMethods"], "routes": p["corridorCount"],
            "lastSuccess": p["lastUpdated"], "successPercent": round(100 * (1 - failures / runs), 1) if runs else None,
            "stale": bool(stale & set(p["sourceIds"])), "lastError": next((s["lastError"] for s in sources if s.get("lastError")), None),
            "surveyedFrom": seen["from"] if seen else [],
            "missingFrom": sorted(set((seen or {}).get("from", [])) - set(p["sendCountries"])) if seen and category else [],
            "restriction": p.get("reason") if not category else "Estimates for information only. The documentation asks for an API key, which this site does not have." if live else "robots.txt is checked on every run",
            "detail": note.get("reason") if not category else None, "reviewedOn": p.get("reviewedOn"), "next": NEXT[cls],
        })
    count = lambda f: sum(1 for r in rows if f(r))  # noqa: E731
    job = health["counts"]
    return {
        "schema": 1, "generatedAt": directory["generatedAt"], "classes": CLASSES,
        "totals": {
            "providers": len(rows), "verifiedQuotes": count(lambda r: r["category"] == "verified_quote" and r["liveNow"]),
            "verifiedOwnQuote": count(lambda r: r["id"] == "wise" and r["liveNow"]), "observedRates": count(lambda r: r["category"] == "observed_rate" and r["routes"]),
            "estimatedRates": 0, "noUsableData": count(lambda r: not r["category"] or not r["routes"]), "withPastSurvey": count(lambda r: r["surveyedFrom"]),
            "byClass": {c: count(lambda r, c=c: r["class"] == c) for c in CLASSES}, "jobsSucceeded": job["ok"], "jobsFailed": job["failing"],
            "staleRates": sum(e.get("status") == "stale" for e in published["providers"]), "lastRefresh": published["generatedAt"],
            "corridors": coverage["summary"]["corridors"], "corridorsWithThree": coverage["summary"]["withThreeOrMore"],
        },
        "providers": rows,
    }


def main(path):
    data = json.loads((ROOT / "web" / "data" / "acquisition.json").read_text(encoding="utf-8"))
    cols = ["name", "type", "class", "category", "sendCountries", "receiveCountries", "currencies", "sourceMethod", "source", "liveNow", "fees", "payout",
            "payoutMethods", "routes", "lastSuccess", "successPercent", "stale", "surveyedFrom", "missingFrom", "restriction", "detail", "reviewedOn", "next"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in data["providers"]:
            w.writerow([" ".join(r[c]) if isinstance(r[c], list) else "" if r[c] is None else r[c] for c in cols])
    print(f"{len(data['providers'])} providers written to {path}")


if __name__ == "__main__":
    main(sys.argv[1])
