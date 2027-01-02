"""Unit tests for the global published-rate fetcher, using saved fixtures (no network)."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib import error as urlerror

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_gulf_rates as G  # noqa: E402
import fetch_published_rates as P  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "published"
GFIX = FIX / "gulf"
NOW = dt.datetime(2026, 12, 29, 16, 30, tzinfo=dt.timezone.utc)


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def gfx(sid):
    for ext in ("html", "json"):
        p = GFIX / f"{sid}.{ext}"
        if p.exists():
            return p.read_text(encoding="utf-8")
    raise FileNotFoundError(sid)


class FakeNet:
    def __init__(self, fail=(), override=None, robots=None):
        self.fail, self.robots, self.calls = set(fail), robots or {}, []
        self.pages = {s["fetch"]: gfx(s["id"]) for s in G.SOURCES if s["id"] != "universal-ae"}
        self.pages[next(s["fetch"] for s in G.SOURCES if s["id"] == "universal-ae")] = fx("universal-all.json")
        self.pages.update({
            P.UNIVERSAL_ALL: fx("universal-all.json"), P.ER_API: fx("er.json"),
            P.SHARAF_FEES: fx("sharaf-fee.html"), P.IME_FEES: fx("ime-fee.html"),
            P.DCOM_RATES: fx("dcom-fx.html"), P.DCOM_FEES: fx("dcom-fee.html"),
            P.SMTJ_HOME: fx("smtj-home.html"), P.SMTJ_FEES: fx("smtj-fee.html"),
            P.cross_url("nepal"): fx("cross-nepal.html"), P.cross_url("vietnam"): fx("cross-vietnam.html"),
            P.EL_API + "GetCurrenciesFrom": fx("el-from.json"),
            P.EL_API + "GetCurrenciesTo?countryFrom=2&currencyFrom=GBP": fx("el-to.json"),
            P.EL_API + "GetDeliveryTypes/1059": json.dumps([{"DeliveryTypeId": 11, "Name": "Bank"}]),
            P.EL_API + "GetBestQuotation/1059/11": fx("el-quote.json"),
            P.SPEEDFAST: fx("speedfast.html"), P.SYD_PAGE: fx("sydney.html"), P.SYD_FEES: fx("sydney-terms.html"),
            P.SYD_CHARGES: fx("sydney-charges.html"), P.KANG_FAQ: fx("kangaroo-faq.html"),
            P.FELIX_PAGE: fx("felix.html"), P.FELIX_API: fx("felix.json"),
            P.EASTERN_HOME: fx("eastern-home.html"), P.MUSANDAM_HOME: fx("musandam-home.html"),
            P.BIIECO_HOME: fx("biieco-home.html"),
            P.LOTUS_URL: fx("lotus-fees.html"), P.SBI_URL: fx("sbicosmoney-home.html"),
            # Mock: the real API's shape with invented prices, because it had no current quotes when this was written.
            P.OMT_API + "uk-to-india": (ROOT / "tests" / "fixtures" / "mock" / "omt-uk-to-india.json").read_text(encoding="utf-8"),
            **{P.MUSANDAM_RATE + str(i): fx(f"musandam-{i}.json") for i in range(1, 6)},
        })
        self.pages.update(override or {})

    def get(self, url):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            host = url.split("/")[2]
            if host in self.robots:
                return self.robots[host]
            raise urlerror.HTTPError(url, 404, "nf", None, None)
        if url in self.fail:
            raise TimeoutError("down")
        if url.startswith(G.NRB_API):
            return fx("nrb.json")
        if url not in self.pages:
            raise urlerror.HTTPError(url, 404, "nf", None, None)
        return self.pages[url]

    def post(self, url, body):
        self.calls.append(url)
        if url in self.fail:
            raise TimeoutError("down")
        if url == P.KANG_API and body["destinationCountry"] == "ID":
            return fx("kangaroo.json")
        if url == P.UNITY_API and body["receiveCountry"] == "KE":
            d = json.loads(fx("unity.json"))
            d["amountReceived"] = body["amount"] * d["exchangeRate"]
            return json.dumps(d)
        raise urlerror.HTTPError(url, 400, "no", None, None)


def run(prev=None, now=NOW, **kw):
    net = FakeNet(**kw)
    registry = P.A.load_registry()
    for s in P.SOURCES:             # test every connector, including one that still waits for the owner's approval
        registry["approved"][s["id"]] = P.A.make_record(s, "approved", "test")
    data, gulf = P.build(prev or {}, now, get=net.get, post=net.post, log=lambda m: None, approval_registry=registry)
    return data, gulf, net


def find(data, sid, cc, cur):
    hits = [e for e in data["providers"] if e["sourceId"] == sid and e["country"] == cc and e["toCurrency"] == cur]
    return hits[0] if hits else None


class ParserTests(unittest.TestCase):
    def test_gulf_pages_yield_other_destinations(self):
        for sid, parser in P.GULF_MULTI.items():
            with self.subTest(sid):
                doc = fx("universal-all.json") if sid == "universal-ae" else gfx(sid)
                rates = parser(doc)
                self.assertIn("NPR", rates)
                self.assertIn("INR", rates)

    def test_parsers_reject_unrelated_pages(self):
        parsers = list(P.GULF_MULTI.values()) + [P.p_eastern, P.musandam_options, P.p_biieco, P.p_musandam_rate, P.p_dcom, P.p_smtj, P.p_speedfast, P.p_sydney, P.f_sharaf, P.f_ime,
                                                 P.f_smtj, P.f_kangaroo, P.felix_config, P.ime_japan,
                                                 lambda d: P.f_dcom(d, NOW), lambda d: P.p_cross(d, "nepal")]
        for p in parsers:
            for body in ("<html><body>Maintenance</body></html>", "{}", "[]"):
                with self.subTest(getattr(p, "__name__", ""), body=body):
                    with self.assertRaises(G.ParseError):
                        p(body)

    def test_small_rates_keep_precision(self):
        self.assertEqual(P.rate_num(".4123"), 0.4123)
        self.assertEqual(P.rate_num("0.006085"), 0.006085)
        for bad in ("0", "-1", "abc", None, True, "1e5"):
            with self.assertRaises(G.ParseError):
                P.rate_num(bad)

    def test_names_and_aliases(self):
        self.assertEqual(P.code_of("UAE"), "AED")
        self.assertEqual(P.code_of("PAK"), "PKR")
        self.assertIsNone(P.code_of("Nowhere"))

    def test_conflicting_rows_are_dropped(self):
        self.assertEqual(set(P.collect([("INR", "1", None), ("INR", "2", None), ("PKR", "3", None)])), {"PKR"})

    def test_new_sources(self):
        self.assertEqual(P.p_dcom(fx("dcom-fx.html"))["USD"], (0.006085, "2026-12-29T02:41:00Z"))
        self.assertEqual(P.p_smtj(fx("smtj-home.html"))["PHP"][0], 0.3935)
        self.assertEqual(set(P.p_speedfast(fx("speedfast.html"))), {"BRL", "EUR", "PLN"})
        self.assertEqual(P.p_sydney(fx("sydney.html"))["PKR"], (180.15, "2026-12-29T09:59:00Z"))
        self.assertEqual(P.p_cross(fx("cross-vietnam.html"), "vietnam")["rate"], 19.3555)
        self.assertEqual(P.p_felix(json.loads(fx("felix.json")))["MXN"][0], 19.55)
        self.assertNotIn("BOB", P.p_felix(json.loads(fx("felix.json"))))

    def test_cross_disagreement_is_rejected(self):
        doc = fx("cross-nepal.html").replace("111,175", "151,175")
        with self.assertRaises(G.ParseError):
            P.p_cross(doc, "nepal")

    def test_added_gulf_providers(self):
        eastern = P.p_eastern(fx("eastern-home.html"))
        self.assertEqual(eastern["NPR"][0], 40.25)
        self.assertEqual(eastern["INR"][0], 25.2)
        self.assertNotIn("KWD", eastern)  # shown as 0.00 on the page
        self.assertNotIn("QAR", eastern)
        opts, shown = P.musandam_options(fx("musandam-home.html"))
        self.assertEqual(opts, [("1", "INR"), ("2", "BDT"), ("3", "PKR"), ("4", "LKR"), ("5", "PHP")])
        self.assertEqual(shown, "242.9")
        self.assertEqual(P.p_musandam_rate(fx("musandam-3.json")), 717.0)
        biieco = P.p_biieco(fx("biieco-home.html"))
        self.assertEqual(biieco["NPR"][0], 393.162)  # Credit to Account column
        self.assertEqual(set(biieco), {"INR", "NPR", "BDT", "PKR", "PHP", "LKR"})

    def test_musandam_homepage_mismatch_is_skipped(self):
        doc = fx("musandam-home.html").replace('id="exchange_remittance_rate">242.9<', 'id="exchange_remittance_rate">250.0<')
        data, _, _ = run(override={P.MUSANDAM_HOME: doc})
        self.assertIsNone(find(data, "musandam-om", "OM", "INR"))
        self.assertIsNotNone(find(data, "musandam-om", "OM", "BDT"))


    def test_lotus_and_sbicosmoney(self):
        lotus = {q["toCurrency"]: q for q in P.p_lotus(fx("lotus-fees.html"))}
        self.assertEqual(lotus["NPR"]["rate"], 35.25)
        self.assertEqual(lotus["NPR"]["toCountry"], "NP")
        self.assertEqual(P.fee_for(lotus["NPR"]["fee"], 1000), 10.0)
        self.assertEqual(P.fee_for(lotus["PKR"]["fee"], 500), 10.0)
        self.assertEqual(P.fee_for(lotus["PKR"]["fee"], 1000), 0.0)

        sbi = {q["toCurrency"]: q for q in P.p_sbicosmoney(fx("sbicosmoney-home.html"))}
        self.assertAlmostEqual(sbi["NPR"]["rate"], 0.11188037008)
        self.assertEqual(sbi["NPR"]["toCountry"], "NP")
        self.assertEqual(sbi["NPR"]["publishedAt"], "2026-12-29T07:00:00Z")
        self.assertEqual(P.fee_for(sbi["NPR"]["fee"], 500000), 5000.0)
        self.assertEqual(P.fee_for(sbi["CNY"]["fee"], 500000), 5000.0)
        self.assertEqual(P.fee_for(sbi["CNY"]["fee"], 1000000), 10000.0)

        with self.assertRaises(P.ParseError):
            P.p_lotus("<html><body>nothing</body></html>")
        with self.assertRaises(P.ParseError):
            P.p_sbicosmoney("<html><body>nothing</body></html>")

    def test_added_providers_have_no_fee(self):
        data, _, _ = run()
        for sid, cc in (("eastern-qa", "QA"), ("musandam-om", "OM"), ("biieco-bh", "BH")):
            rows = [e for e in data["providers"] if e["sourceId"] == sid]
            self.assertTrue(rows, sid)
            for e in rows:
                self.assertIsNone(e["fee"])
                self.assertEqual(e["country"], cc)
        self.assertIsNone(find(data, "eastern-qa", "QA", "JOD"))  # reverse-quoted
        self.assertIsNone(find(data, "eastern-qa", "QA", "OMR"))  # reverse-quoted
        self.assertEqual(find(data, "eastern-qa", "QA", "NPR")["reference"], "nrb")

    def test_excluded_providers_are_absent(self):
        blob = json.dumps([[s["provider"], s["url"]] for s in P.SOURCES]).lower()
        for banned in ("remitly", "worldremit", "westernunion", "moneygram", "ria", "taptap", "instarem", "lemfi",
                       "orbitremit", "transfergo", "sendwave", "monito", "masarif", "transferfees", "currencyfair"):
            self.assertNotIn(banned, blob)


class FeeTests(unittest.TestCase):
    def test_sharaf_maximum_with_vat(self):
        f = P.f_sharaf(fx("sharaf-fee.html"))
        self.assertTrue(f["INR"]["maximum"])
        self.assertEqual(P.fee_for(f["INR"], 1000), 19.25)
        self.assertEqual(P.fee_for(f["INR"], 1000.5), 26.5)
        self.assertEqual(P.fee_for(f["MAD"], 1500.5), 34.0)
        self.assertNotIn("USD", f)

    def test_dcom_bands_and_typo(self):
        f = P.f_dcom(fx("dcom-fee.html"), NOW)
        self.assertEqual(P.fee_for(f["NPR"], 100000), 1000)
        self.assertEqual(P.fee_for(f["PHP"], 20000), 700)
        self.assertIsNone(P.fee_for(f["KRW"], 500000))  # malformed band on the page is not guessed
        self.assertIsNone(P.fee_for(f["NPR"], 500))

    def test_active_promotion_is_not_verified(self):
        f = P.f_dcom(fx("dcom-fee.html"), dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))
        self.assertEqual(f["INR"]["kind"], "info")
        self.assertIsNone(P.fee_for(f["INR"], 100000))

    def test_other_fee_tables(self):
        self.assertEqual(P.fee_for(P.f_smtj(fx("smtj-fee.html"))["VND"], 100000), 800)
        syd = P.f_sydney(fx("sydney-terms.html"), fx("sydney-charges.html"))
        self.assertEqual(P.fee_for(syd, 200), 5)
        self.assertEqual(P.fee_for(syd, 300), 0)
        self.assertEqual(P.f_kangaroo(fx("kangaroo-faq.html")), {"India": 5.0, "Indonesia": 5.0})
        cfg = P.felix_config(fx("felix.html"))
        self.assertEqual(P.fee_for(cfg["HNL"][1], 1000), 11.99)
        self.assertIsNone(cfg["BRL"][1])
        self.assertEqual(P.fee_for(P.p_cross(fx("cross-nepal.html"), "nepal")["fee"], 1000000), 2000)

    def test_ranges_are_informational(self):
        f = P.f_ime(fx("ime-fee.html"))
        self.assertEqual(f["KW"]["text"], "Published fee range 0.25–1.25 KWD per transfer")
        self.assertIsNone(P.fee_for(f["AE"], 1000))

    def test_samples_only_apply_to_exact_amount(self):
        f = P.fee_samples([(1000, 3.99)], P.UNITY_PAGE)
        self.assertEqual(P.fee_for(f, 1000), 3.99)
        self.assertIsNone(P.fee_for(f, 999))

    def test_overlapping_bands_rejected(self):
        with self.assertRaises(G.ParseError):
            P.fee_bands([P.band(0, 100, 1), P.band(50, 200, 2)], "https://x")

    def test_percentage_fee(self):
        f = P.fee_bands([P.band(0, None, 2, 1.0)], "https://x")
        self.assertEqual(P.fee_for(f, 1000), 12)


class ResilienceTests(unittest.TestCase):
    def test_third_party_rows_follow_its_terms(self):
        data, _, _ = run()
        rows = [e for e in data["providers"] if e["sourceId"] == "omt-gb"]
        self.assertEqual([r["provider"] for r in rows], ["Starling Bank"], "no promotion, copy, benchmark, old, stale or forbidden row")
        self.assertEqual(rows[0]["sourceUrl"], "https://onlinemoneytransfer.co.uk/uk-to-india")
        self.assertEqual((rows[0]["publishedAt"], rows[0]["via"], P.fee_for(rows[0]["fee"], 200), P.fee_for(rows[0]["fee"], 1000)),
                         ("2026-12-29T09:00:00Z", "OnlineMoneyTransfer.co.uk", 1.5, None))

    def test_unapproved_source_is_never_asked(self):
        net = FakeNet()
        registry = P.A.load_registry()
        registry["approved"].pop("omt-gb", None)
        data, _ = P.build({}, NOW, get=net.get, post=net.post, log=lambda m: None, approval_registry=registry)
        self.assertFalse([c for c in net.calls if "onlinemoneytransfer" in c])
        self.assertEqual([q["id"] for q in data["approval"]["quarantined"]], ["omt-gb"])

    def test_one_retry_for_an_outage_and_none_for_a_refusal(self):
        for error, tries in ((urlerror.HTTPError("u", 503, "x", None, None), 2), (TimeoutError("slow"), 2), (urlerror.HTTPError("u", 403, "x", None, None), 1),
                             (urlerror.HTTPError("u", 429, "x", None, None), 1)):
            calls = []

            def get(url, error=error, calls=calls):
                calls.append(url)
                raise error
            with self.assertRaises(OSError):
                P.Net(get).raw("https://a.example/")
            self.assertEqual(len(calls), tries, error)

    def test_retry_recovers_and_is_capped(self):
        answers = iter([TimeoutError("slow"), "page"])

        def get(url):
            a = next(answers)
            if isinstance(a, Exception):
                raise a
            return a
        net = P.Net(get)
        self.assertEqual((net.raw("https://a.example/"), net.retried), ("page", 1))
        down = P.Net(lambda url: (_ for _ in ()).throw(TimeoutError()))
        for i in range(30):
            with self.assertRaises(OSError):
                down.raw(f"https://a.example/{i}")
        self.assertEqual(down.retried, P.MAX_RETRIES_PER_RUN)

    def test_failure_is_isolated_and_explained(self):
        good, _, _ = run()
        data, _, _ = run(fail=[P.DCOM_RATES])
        self.assertIn("TimeoutError", data["collection"]["sources"]["dcom-jp"]["error"])
        others = lambda d: {e["id"]: e["rate"] for e in d["providers"] if e["sourceId"] != "dcom-jp"}  # noqa: E731
        self.assertEqual(others(good), others(data))

    def test_sudden_move_is_held_back_once(self):
        good, _, _ = run()
        row = find(good, "speedfast-gb", "GB", good["providers"][[e["sourceId"] for e in good["providers"]].index("speedfast-gb")]["toCurrency"])
        row["rate"] *= 0.96
        data, _, _ = run(good, NOW + dt.timedelta(minutes=30))
        held = next(e for e in data["providers"] if e["id"] == row["id"])
        self.assertEqual((held["status"], held["rate"]), ("stale", row["rate"]), "not silently kept as live")
        self.assertIn("moved", data["collection"]["sources"]["speedfast-gb"]["error"])
        data, _, _ = run(data, NOW + dt.timedelta(minutes=60))
        self.assertEqual(next(e for e in data["providers"] if e["id"] == row["id"])["status"], "ok", "accepted when it is seen again")


class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.gulf, cls.net = run()

    def test_schema(self):
        d = self.data
        self.assertEqual(d["schema"], 2)
        self.assertEqual(d["refreshHours"], 0.5)
        self.assertEqual(d["disclaimer"], P.LABEL)
        ids = [e["id"] for e in d["providers"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_nepal_matches_legacy(self):
        for g in self.gulf["providers"]:
            e = next(x for x in self.data["providers"] if x["id"] == g["id"])
            for k in ("rate", "publishedAt", "fetchedAt", "status", "rankable", "sourceUrl", "provider"):
                self.assertEqual(e[k], g[k])

    def test_pages_are_fetched_once(self):
        gets = [c for c in self.net.calls if c not in (P.KANG_API, P.UNITY_API)]
        self.assertEqual(len(gets), len(set(gets)))

    def test_ae_in_corridor(self):
        rows = [e for e in self.data["providers"] if e["country"] == "AE" and e["toCurrency"] == "INR"]
        self.assertGreaterEqual(len(rows), 5)
        sharaf = find(self.data, "sharaf-ae", "AE", "INR")
        self.assertEqual(sharaf["fee"]["sourceUrl"], P.SHARAF_FEES)
        self.assertEqual(sharaf["fee"]["fetchedAt"], G.iso(NOW))
        self.assertIsNone(find(self.data, "onyx-ae", "AE", "INR")["fee"])

    def test_inverted_rates_are_dropped(self):
        self.assertIsNone(find(self.data, "global-exchange-qa", "QA", "USD"))
        self.assertIsNone(find(self.data, "city-exchange-qa", "QA", "BHD"))
        for e in self.data["providers"]:
            if e["rate"] is not None:
                self.assertTrue(G.within_bounds(e["rate"], e["referenceRate"]), e["id"])

    def test_every_new_source_contributes(self):
        have = {e["sourceId"] for e in self.data["providers"]}
        for s in P.SOURCES:
            self.assertIn(s["id"], have)

    def test_calculator_fees(self):
        self.assertEqual(P.fee_for(find(self.data, "expresslinks-gb", "GB", "ZAR")["fee"], 1000), 1.95)
        self.assertEqual(P.fee_for(find(self.data, "kangaroo-au", "AU", "IDR")["fee"], 1000), 5)
        self.assertEqual(P.fee_for(find(self.data, "unitylink-gb", "GB", "KES")["fee"], 1000), 3.99)
        self.assertEqual(find(self.data, "felix-us", "US", "MXN")["toCountry"], "MX")
        self.assertIsNone(find(self.data, "felix-us", "US", "VES"))

    def test_kangaroo_fee_mismatch_is_not_used(self):
        data, _, _ = run(override={P.KANG_FAQ: fx("kangaroo-faq.html").replace("AUD 5.00", "AUD 6.00")})
        self.assertIsNone(find(data, "kangaroo-au", "AU", "IDR")["fee"])

    def test_failed_source_keeps_stale_value(self):
        data, _, _ = run(self.data, NOW + dt.timedelta(hours=4), fail=[P.DCOM_RATES])
        e = find(data, "dcom-jp", "JP", "NPR")
        self.assertEqual(e["status"], "stale")
        self.assertEqual(e["fetchedAt"], G.iso(NOW))
        data, _, _ = run(self.data, NOW + dt.timedelta(hours=49), fail=[P.DCOM_RATES])
        self.assertIsNone(find(data, "dcom-jp", "JP", "NPR"))

    def test_robots_blocks_rate_and_fee_pages(self):
        data, _, net = run(robots={"sendmoney.co.jp": "User-agent: *\nDisallow: /en/fee-rate\n",
                                   "speedfast.co.uk": "User-agent: *\nDisallow: /\n"})
        self.assertNotIn(P.DCOM_FEES, net.calls)
        self.assertNotIn(P.SPEEDFAST, net.calls)
        self.assertIsNone(find(data, "dcom-jp", "JP", "NPR")["fee"])

    def test_reference_fallback(self):
        er = json.loads(fx("er.json"))["rates"]
        fr = json.dumps([{"date": "2026-12-29", "base": "USD", "quote": k, "rate": v} for k, v in er.items()])
        data, _, _ = run(fail=[P.ER_API], override={P.FRANKFURTER_API: fr})
        self.assertEqual(data["marketReference"]["name"], "Frankfurter")
        boc = json.dumps({"observations": [{"d": "2026-12-28", "FXUSDCAD": {"v": "1.4"}, "FXINRCAD": {"v": "0.015"}},
                                           {"d": "2019-12-31", "FXVNDCAD": {"v": "0.00005"}}]})
        rates, day = P.parse_boc(boc, NOW)
        self.assertNotIn("VND", rates)
        self.assertAlmostEqual(rates["INR"], 1.4 / 0.015)
        # Within an hour the saved ExchangeRate-API reference is reused without requesting it again.
        data, _, net = run(self.data, fail=[P.ER_API])
        self.assertEqual(data["marketReference"]["status"], "ok")
        self.assertEqual(data["marketReference"]["name"], "ExchangeRate-API")
        self.assertNotIn(P.ER_API, net.calls)
        # Once the saved reference is an hour old and every reference source fails, it is marked stale.
        data, _, net = run(self.data, now=NOW + dt.timedelta(minutes=61),
                           fail=[P.ER_API, P.FRANKFURTER_API, P.BOC_API])
        self.assertEqual(data["marketReference"]["status"], "stale")
        self.assertIn(P.ER_API, net.calls)

    def test_no_reference_means_no_new_rates(self):
        data, _, _ = run(fail=[P.ER_API])
        self.assertFalse([e for e in data["providers"] if e["toCurrency"] != "NPR"])

    def test_write_mirrors_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "web/data/x.json"), Path(d, "docs/data/x.json")
            P.write(self.data, a, b)
            self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_committed_data(self):
        data = json.loads((ROOT / "web/data/published-rates.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], 2)
        home = (ROOT / "web/home.js").read_text(encoding="utf-8")
        self.assertIn(P.LABEL, home)
        for cc, (_, cur, _) in P.COUNTRIES.items():
            self.assertIn(f'{cc}: "{cur}"', home)
        for e in data["providers"]:
            urls = [e["sourceUrl"]] + ([e["fee"]["sourceUrl"]] if e.get("fee") else [])
            for u in urls:
                self.assertIn(f'"{u.split("/")[2]}"', home)
            if e.get("fee"):
                self.assertTrue(e["fee"].get("fetchedAt"))
        self.assertTrue([e for e in data["providers"] if e["country"] == "AE" and e["toCurrency"] == "INR"])


if __name__ == "__main__":
    unittest.main()
