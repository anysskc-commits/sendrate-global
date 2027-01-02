"""Offline tests for scripts/rate_monitor.py."""
import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import rate_monitor as M  # noqa: E402

NOW = dt.datetime(2027, 1, 2, 8, 0, tzinfo=M.UTC)
STAMP = "2027-01-02T08:00:00Z"


def row(sid, rate, cur="INR", fee=None, **kw):
    return {"id": f"{sid}-ae-{cur.lower()}", "sourceId": sid, "provider": sid.upper(), "country": "AE", "currency": "AED", "toCurrency": cur,
            "rateType": "Transfer rate", "sourceUrl": "https://example.com/", "rate": rate, "fetchedAt": STAMP, "status": "ok", "rankable": True, "fee": fee, **kw}


def data(rows, stamp=STAMP, **kw):
    return {"schema": 2, "generatedAt": stamp, "providers": rows, "reference": {"status": "ok"}, "nrbRates": {},
            "marketReference": {"status": "ok", "rates": {"AED": 4.0, "INR": 100.0}}, "approval": {"quarantined": []}, **kw}


FEED = {"generatedAt": STAMP, "providers": [{
    "id": "wise", "name": "Wise", "institutionType": "money_transfer", "sendingCountries": ["AE"], "receivingCountries": ["IN"],
    "sendingCurrencies": ["AED"], "receivingCurrencies": ["INR"], "verifiedCorridors": ["AE->IN:AED->INR"], "payoutMethods": [],
    "apiIntegrationStatus": "live-via-wise-comparison", "lastVerifiedAt": STAMP}]}
RESEARCH = {"providers": [{"id": "zed", "name": "Zed", "category": "bank", "website": "https://zed.example/", "sendCountries": ["AE"],
                           "reasonCode": "terms_restrict", "reason": "x", "reviewedOn": "2026-12-29"}]}


class Directory(unittest.TestCase):
    def test_directory_only_is_never_counted_as_integrated(self):
        d = M.build_directory(data([row("a", 25.0)]), RESEARCH, FEED, NOW)
        self.assertEqual(d["counts"], {"total": 3, "liveQuotes": 1, "publishedRates": 1, "directoryOnly": 1})
        zed = next(p for p in d["providers"] if p["id"] == "zed")
        self.assertEqual((zed["integration"], zed["corridorCount"], zed["lastUpdated"]), ("directory_only", 0, None))

    def test_expired_rates_do_not_count(self):
        d = M.build_directory(data([row("a", 25.0, rankable=False, status="stale")]), RESEARCH, FEED, NOW)
        a = next(p for p in d["providers"] if p["id"] == "a")
        self.assertEqual((a["verification"], a["corridorCount"]), ("stale", 0))

    def test_coverage_merges_published_and_live(self):
        pub = data([row("a", 25.0), row("b", 24.0, fee={"kind": "bands"}), row("c", 30.0, rankable=False)])
        c = M.build_coverage(pub, M.build_directory(pub, RESEARCH, FEED, NOW), FEED, NOW)
        r = c["corridors"][0]
        self.assertEqual((r["from"], r["to"], r["providers"], r["withFee"], r["bestPublishedRate"]), ("AE", "IN", 3, 2, 25.0))
        self.assertEqual(c["knownWithoutRates"], {"AE": ["Zed"]})

    def test_real_files(self):
        pub = M.load(M.WEB / "published-rates.json")
        d = M.build_directory(pub, M.load(ROOT / "config" / "provider-research.json"), M.load_feed(), NOW)
        self.assertEqual(len({p["id"] for p in d["providers"]}), d["counts"]["total"])
        self.assertTrue(all(p["website"] is None or p["website"].startswith("https://") for p in d["providers"]))


class History(unittest.TestCase):
    def test_one_value_per_day_and_gaps_stay_empty(self):
        h = M.update_history({}, data([row("a", 25.0), row("b", 24.0)]), NOW)
        M.update_history(h, data([row("a", 25.1)]), NOW + dt.timedelta(hours=1))
        M.update_history(h, data([row("a", 25.2)]), NOW + dt.timedelta(days=1))
        s = h["AE"]["series"]
        self.assertEqual(h["AE"]["dates"], ["2027-01-02", "2027-01-03"])
        self.assertEqual(s["a-ae-inr"], [25.1, 25.2])
        self.assertEqual(s["b-ae-inr"], [24.0, None])
        self.assertEqual(s["ref:INR"], [25.0, 25.0])

    def test_stale_rates_are_not_recorded(self):
        self.assertEqual(M.update_history({}, data([row("a", 25.0, status="stale")]), NOW), {})

    def test_old_days_are_dropped(self):
        h = M.update_history({}, data([row("a", 25.0)]), NOW - dt.timedelta(days=M.HISTORY_DAYS + 5))
        M.update_history(h, data([row("b", 24.0)]), NOW)
        self.assertEqual(len(h["AE"]["dates"]), 1)
        self.assertNotIn("a-ae-inr", h["AE"]["series"])


class Discrepancy(unittest.TestCase):
    def test_outlier_needs_three_sources(self):
        self.assertEqual(M.find_discrepancies(data([row("a", 25.0), row("b", 26.0)]), {}), [])
        d = M.find_discrepancies(data([row("a", 25.0), row("b", 25.1), row("c", 26.0)]), {})
        self.assertEqual([(x["type"], x["provider"]) for x in d], [("outlier", "C")])

    def test_jump_ignores_a_market_wide_move(self):
        day2 = NOW + dt.timedelta(days=1)
        h = M.update_history({}, data([row("a", 25.0), row("b", 25.0)]), NOW)
        p = data([row("a", 26.0), row("b", 25.0)])
        p["marketReference"]["rates"]["INR"] = 104.0
        M.update_history(h, p, day2)
        self.assertEqual([(x["type"], x["provider"]) for x in M.find_discrepancies(p, h)], [("jump", "B")])


class Health(unittest.TestCase):
    SOURCES = {"a": {"provider": "A"}, "b": {"provider": "B"}}

    def run_many(self, n, rows=None):
        prev, newly = None, []
        for i in range(n):
            stamp = M.iso(NOW + dt.timedelta(minutes=30 * i))
            prev, new = M.update_health(prev, data([row("a", 25.0, fetchedAt=stamp)], stamp), self.SOURCES, NOW)
            newly.append(new)
        return prev, newly

    def test_alerts_once_at_the_limit(self):
        h, newly = self.run_many(M.FAIL_LIMIT + 2)
        self.assertEqual([i for i, n in enumerate(newly) if n], [M.FAIL_LIMIT - 1])
        self.assertEqual(h["counts"], {"ok": 1, "failing": 1, "disabled": 0})
        self.assertIn("`b`", M.alert_text(["b"], h))

    def test_same_refresh_is_not_counted_twice(self):
        d = data([row("a", 25.0)])
        h, _ = M.update_health(None, d, self.SOURCES, NOW)
        h2, _ = M.update_health(copy.deepcopy(h), d, self.SOURCES, NOW)
        self.assertEqual(h2["sources"]["b"]["consecutiveFailures"], 1)

    def test_rejected_source_is_disabled_not_failing(self):
        d = data([row("a", 25.0)], approval={"quarantined": [{"id": "b", "status": "rejected"}]})
        h, _ = M.update_health(None, d, self.SOURCES, NOW)
        self.assertEqual(h["sources"]["b"]["state"], "disabled")


class Acquisition(unittest.TestCase):
    def build(self, rows, **kw):
        pub = data(rows, **kw)
        d = M.build_directory(pub, RESEARCH, FEED, NOW)
        h, _ = M.update_health(None, pub, {r["sourceId"]: {"provider": r["provider"]} for r in rows}, NOW)
        bench = {"providers": {"zed": {"name": "Zed", "from": ["AE", "SA"]}}}
        return M.M.build(d, M.build_coverage(pub, d, FEED, NOW), h, pub, bench, RESEARCH), h

    def test_classes_and_totals(self):
        a, _ = self.build([row("a", 25.0), row("old", 24.0, rankable=False, status="stale", fetchedAt="2026-12-30T08:00:00Z")])
        by = {r["id"]: r for r in a["providers"]}
        self.assertEqual((by["wise"]["class"], by["a"]["class"], by["zed"]["class"]), ("A", "C", "D"))
        self.assertEqual((by["a"]["category"], by["zed"]["category"], by["zed"]["liveNow"]), ("observed_rate", None, False))
        t = a["totals"]
        self.assertEqual((t["verifiedQuotes"], t["observedRates"], t["noUsableData"], t["staleRates"], t["withPastSurvey"]), (1, 1, 2, 1, 1))
        self.assertEqual(sum(t["byClass"].values()), t["providers"])

    def test_last_error_and_approval_are_kept(self):
        pub = data([row("a", 25.0, fetchedAt="2027-01-02T07:30:00Z")], collection={"sources": {"a": {"error": "TimeoutError: down", "ms": 5}}})
        h, _ = M.update_health(None, pub, {"a": {"provider": "A"}, "b": {"provider": "B"}}, NOW, {"b": "pending"})
        self.assertEqual((h["sources"]["a"]["state"], h["sources"]["a"]["lastError"]), ("failing", "TimeoutError: down"))
        self.assertEqual((h["sources"]["b"]["state"], h["sources"]["b"]["approval"]), ("disabled", "pending"))

    def test_third_party_row_keeps_the_providers_own_site(self):
        pub = data([row("t", 25.0, provider="Zed", via="Other.example")])
        zed = next(p for p in M.build_directory(pub, RESEARCH, FEED, NOW)["providers"] if p["id"] == "zed")
        self.assertEqual((zed["website"], "Other.example" in zed["method"]), ("https://zed.example/", True))

    def test_committed_matrix_has_every_provider(self):
        a, d = M.load(M.WEB / "acquisition.json"), M.load(M.WEB / "providers.json")
        self.assertEqual([p["id"] for p in a["providers"]], [p["id"] for p in d["providers"]])
        self.assertEqual(next(p for p in a["providers"] if p["id"] == "taptap-send")["category"], None)


if __name__ == "__main__":
    unittest.main()
