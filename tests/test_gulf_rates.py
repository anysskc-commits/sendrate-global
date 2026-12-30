"""Unit tests for the Gulf -> Nepal rate fetcher, using saved fixtures (no network)."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib import error as urlerror

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_gulf_rates as F  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "gulf"
NOW = dt.datetime(2026, 12, 29, 15, 30, tzinfo=dt.timezone.utc)

EXPECTED = {
    "global-exchange-qa": {"QAR": (40.93, "2026-12-29T05:00:00Z")},
    "national-exchange-qa": {"QAR": (40.87, None)},
    "city-exchange-qa": {"QAR": (40.97, "2026-12-29T10:01:12Z")},
    "al-zaman-qa": {"QAR": (40.61, None)},
    "ime": {"QAR": (41.0, None), "AED": (40.67, None), "KWD": (488.68, None), "BHD": (396.23, None)},
    "federal-ae": {"AED": (40.71, None)},
    "sharaf-ae": {"AED": (40.65, None)},
    "multinet-ae": {"AED": (40.77, None)},
    "progoti-ae": {"AED": (40.48, None)},
    "hadi-ae": {"AED": (40.35, None)},
    "onyx-ae": {"AED": (40.5, None)},
    "orient-ae": {"AED": (40.67, "2026-12-29T10:33:00Z")},
    "universal-ae": {"AED": (40.65, "2026-12-29T14:49:40Z")},
    "kbe-kw": {"KWD": (472.0098, "2026-12-29T15:00:00Z")},
    "pk-om": {"OMR": (387.0, "2026-12-29")},
    "ajx-om": {"OMR": (387.0, "2026-12-29T11:06:23Z")},
}


def fixture(sid):
    for ext in ("html", "json"):
        p = FIX / f"{sid}.{ext}"
        if p.exists():
            return p.read_text(encoding="utf-8")
    raise FileNotFoundError(sid)


class FakeNet:
    def __init__(self, fail=(), override=None, robots=None):
        self.fail, self.override, self.robots = set(fail), override or {}, robots or {}
        self.calls = []
        self.by_url = {s["fetch"]: s["id"] for s in F.SOURCES}

    def __call__(self, url):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            host = url.split("/")[2]
            if host in self.robots:
                return self.robots[host]
            raise urlerror.HTTPError(url, 404, "nf", None, None)
        if url.startswith(F.NRB_API):
            if "nrb" in self.fail:
                raise TimeoutError("nrb down")
            return (FIX / "nrb.json").read_text(encoding="utf-8")
        sid = self.by_url[url]
        if sid in self.fail:
            raise TimeoutError("source down")
        return self.override.get(sid, fixture(sid))


def run(prev=None, now=NOW, **kw):
    net = FakeNet(**kw)
    return F.build(prev or {}, now, get=net, log=lambda m: None), net


def entry(data, eid):
    return next(e for e in data["providers"] if e["id"] == eid)


class ParserTests(unittest.TestCase):
    def test_every_source_has_a_fixture_and_parses(self):
        self.assertEqual({s["id"] for s in F.SOURCES}, set(EXPECTED))
        for s in F.SOURCES:
            with self.subTest(s["id"]):
                self.assertEqual(s["parser"](fixture(s["id"])), EXPECTED[s["id"]])

    def test_parsers_reject_unrelated_pages(self):
        for s in F.SOURCES:
            for body in ("<html><body>Maintenance</body></html>", "{}", "[]"):
                with self.subTest(s["id"], body=body):
                    with self.assertRaises(F.ParseError):
                        s["parser"](body)

    def test_changed_table_header_is_rejected(self):
        body = fixture("national-exchange-qa").replace("Transfer Rate", "Other Rate")
        with self.assertRaises(F.ParseError):
            F.p_national(body)

    def test_duplicate_rows_are_rejected(self):
        body = fixture("al-zaman-qa")
        row = body[body.index("<tr><td>NEPAL"):]
        row = row[:row.index("</tr>") + 5]
        with self.assertRaises(F.ParseError):
            F.p_alzaman(body.replace(row, row + row))

    def test_conflicting_text_rates_are_rejected(self):
        body = fixture("onyx-ae") + "<p>Nepalese Rupee 39.00 NPR</p>"
        with self.assertRaises(F.ParseError):
            F.p_onyx(body)

    def test_number_is_strict(self):
        for bad in ("", "abc", "12abc", "-3", "0", "nan", "1e3"):
            with self.subTest(bad):
                with self.assertRaises(F.ParseError):
                    F.number(bad)
        self.assertEqual(F.number("1,055.5"), 1055.5)

    def test_nrb_uses_latest_day(self):
        ref = F.parse_nrb((FIX / "nrb.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ref), set(F.CURRENCY_COUNTRY))
        self.assertEqual(ref["QAR"]["rate"], 40.95)
        self.assertEqual(ref["QAR"]["date"], "2026-12-29")

    def test_excluded_providers_are_absent(self):
        blob = json.dumps([[s["provider"], s["url"], s["fetch"]] for s in F.SOURCES]).lower()
        for banned in ("gulfexchange", "lulu", "esewa", "indexexchange", "aldahab"):
            self.assertNotIn(banned, blob)


class SanityTests(unittest.TestCase):
    def test_bounds(self):
        self.assertTrue(F.within_bounds(41.9, 40.0))
        self.assertTrue(F.within_bounds(38.1, 40.0))
        self.assertFalse(F.within_bounds(42.1, 40.0))
        self.assertFalse(F.within_bounds(37.9, 40.0))
        self.assertFalse(F.within_bounds(40.0, None))

    def test_out_of_range_rate_is_rejected(self):
        bad = fixture("federal-ae").replace("40.71", "45.00")
        data, _ = run(override={"federal-ae": bad})
        e = entry(data, "federal-ae")
        self.assertEqual(e["status"], "failed")
        self.assertIsNone(e["rate"])
        self.assertFalse(e["rankable"])

    def test_out_of_range_rate_keeps_last_good_value(self):
        first, _ = run()
        bad = fixture("federal-ae").replace("40.71", "45.00")
        second, _ = run(first, NOW + dt.timedelta(hours=4), override={"federal-ae": bad})
        e = entry(second, "federal-ae")
        self.assertEqual((e["rate"], e["status"], e["fetchedAt"]), (40.71, "stale", F.iso(NOW)))


class BuildTests(unittest.TestCase):
    def test_schema_and_one_request_per_source(self):
        data, net = run()
        for s in F.SOURCES:
            self.assertEqual(net.calls.count(s["fetch"]), 1)
        self.assertEqual(set(data["countries"]), {"QA", "AE", "SA", "KW", "OM", "BH"})
        self.assertEqual(data["countries"]["SA"]["sources"], 0)
        for e in data["providers"]:
            for k in ("provider", "country", "currency", "rate", "publishedAt", "fetchedAt", "sourceUrl", "fee", "status"):
                self.assertIn(k, e)
            self.assertEqual(e["status"], "ok")
            self.assertTrue(e["rankable"])
            self.assertTrue(e["sourceUrl"].startswith("https://"))
        self.assertEqual(data["reference"]["rates"]["SAR"]["date"], "2026-12-29")

    def test_failed_source_keeps_last_value_as_stale(self):
        first, _ = run()
        second, _ = run(first, NOW + dt.timedelta(hours=4), fail={"city-exchange-qa"})
        e = entry(second, "city-exchange-qa")
        self.assertEqual(e["status"], "stale")
        self.assertEqual(e["rate"], 40.97)
        self.assertEqual(e["fetchedAt"], F.iso(NOW))
        self.assertEqual(e["publishedAt"], "2026-12-29T10:01:12Z")
        self.assertTrue(e["rankable"])

    def test_hidden_after_48_hours(self):
        first, _ = run()
        later, _ = run(first, NOW + dt.timedelta(hours=49), fail={"federal-ae"})
        e = entry(later, "federal-ae")
        self.assertEqual(e["status"], "stale")
        self.assertFalse(e["rankable"])

    def test_stale_after_12_hours(self):
        e = {"country": "AE", "rate": 40.0, "fetchedAt": F.iso(NOW), "status": "ok", "publishedAt": None}
        self.assertEqual(F.freshness(e, NOW + dt.timedelta(hours=11)), ("ok", True))
        self.assertEqual(F.freshness(e, NOW + dt.timedelta(hours=13)), ("stale", True))
        self.assertEqual(F.freshness(e, NOW + dt.timedelta(hours=49)), ("stale", False))

    def test_old_provider_timestamp_is_hidden(self):
        e = {"country": "AE", "rate": 40.0, "fetchedAt": F.iso(NOW), "status": "ok",
             "publishedAt": F.iso(NOW - dt.timedelta(days=3))}
        self.assertEqual(F.freshness(e, NOW), ("stale", False))

    def test_nrb_failure_keeps_previous_reference(self):
        first, _ = run()
        second, _ = run(first, NOW + dt.timedelta(hours=4), fail={"nrb"})
        self.assertEqual(second["reference"]["status"], "stale")
        self.assertEqual(second["reference"]["rates"], first["reference"]["rates"])
        self.assertEqual(second["reference"]["fetchedAt"], F.iso(NOW))

    def test_no_reference_means_no_accepted_rates(self):
        data, _ = run(fail={"nrb"})
        self.assertEqual(data["reference"]["status"], "failed")
        self.assertTrue(all(e["status"] == "failed" for e in data["providers"]))

    def test_robots_disallow_skips_source(self):
        data, net = run(robots={"cityexchange.qa": "User-agent: *\nDisallow: /currency_rate\n"})
        self.assertNotIn("https://cityexchange.qa/currency_rate", net.calls)
        self.assertEqual(entry(data, "city-exchange-qa")["status"], "failed")

    def test_robots_matching(self):
        self.assertTrue(F.robots_allows("User-agent: *\nDisallow:\n", "/x"))
        self.assertFalse(F.robots_allows("User-agent: *\nDisallow: /\n", "/x"))
        self.assertTrue(F.robots_allows("User-agent: *\nDisallow: /\nAllow: /rates\n", "/rates"))
        self.assertFalse(F.robots_allows("User-agent: SendRateBot\nDisallow: /\nUser-agent: *\nAllow: /\n", "/x"))
        self.assertFalse(F.robots_allows("User-agent: *\nDisallow: /*.php$\n", "/a.php"))

    def test_write_mirrors_bytes(self):
        data, _ = run()
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "web/data/x.json"), Path(d, "docs/data/x.json")
            F.write(data, a, b)
            self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_committed_data_is_valid(self):
        data = json.loads((ROOT / "web/data/gulf-rates.json").read_text(encoding="utf-8"))
        self.assertEqual(data["refreshHours"], 0.5)
        self.assertEqual(set(data["reference"]["rates"]), set(F.CURRENCY_COUNTRY))
        home = (ROOT / "web/home.js").read_text(encoding="utf-8")
        for s in F.SOURCES:
            host = s["url"].split("/")[2]
            self.assertIn(f'"{host}"', home)


if __name__ == "__main__":
    unittest.main()
