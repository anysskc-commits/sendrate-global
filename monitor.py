#!/usr/bin/env python3
"""Uptime check for the live site and both APIs (standard library only). Exit 1 on any failure."""
import json
import sys
import time
import urllib.request
from datetime import date, timedelta

SITE = "https://anysskc-commits.github.io/sendrate-global/"


def get(url):
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SendRate-monitor"})
            with urllib.request.urlopen(req, timeout=20) as res:
                return res.read(2_000_000).decode("utf-8")
        except Exception:
            if attempt == 2:
                raise
            time.sleep(10)


def site():
    assert 'id="compare-card"' in get(SITE), "comparison section missing"
    assert "taptap-send" in get(SITE + "config.js"), "TapTap Send listing missing"


def reference(dest):
    rows = json.loads(get(f"https://api.frankfurter.dev/v2/rates?base=USD&quotes={dest}"))
    row = next(r for r in rows if r["quote"] == dest)
    assert row["rate"] > 0, "bad rate"
    assert date.fromisoformat(row["date"]) >= date.today() - timedelta(days=14), "stale rate"


def quotes(dest):
    data = json.loads(get(f"https://api.wise.com/v4/comparisons?sourceCurrency=USD&targetCurrency={dest}&sendAmount=1000"))
    assert any(p.get("quotes") for p in data["providers"]), "no provider quotes"


failed = False
for name, check in [("website", site)] + [(f"{f.__name__} {d}", lambda f=f, d=d: f(d))
                                          for f in (reference, quotes) for d in ("NPR", "INR")]:
    try:
        check()
        print("OK  ", name)
    except Exception as exc:
        failed = True
        print("FAIL", name, "-", type(exc).__name__, exc)
sys.exit(1 if failed else 0)
