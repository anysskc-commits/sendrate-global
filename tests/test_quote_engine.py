"""Unit tests for SendRate Global's multi-source quote engine (deterministic, offline-safe)."""
from __future__ import annotations

import json
import threading
import unittest
from datetime import datetime, timedelta, timezone
import urllib.request
from http.server import ThreadingHTTPServer

from api.adapters.central_banks import BankOfCanadaAdapter, EcbReferenceAdapter, NrbOfficialAdapter
from api.adapters.frankfurter import FrankfurterReferenceAdapter
from api.adapters.remitly import RemitlyDirectAdapter
from api.adapters.wise import WiseComparisonAdapter
from api.cache import SourceRateLimiter, TTLCache, UpstreamHTTPError
from api.engine import QuoteEngine
from api.models import CorridorRequest, format_delivery_label, parse_iso_duration_minutes, recalculate_payout
from api.server import make_handler


def hours_ago(n):
    return (datetime.now(timezone.utc) - timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fake_opener(routes):
    def _open(req, timeout):
        url = req.full_url
        for needle, resp in routes.items():
            if needle in url:
                if isinstance(resp, Exception):
                    raise resp
                status, body = resp
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode("utf-8")
                elif isinstance(body, str):
                    body = body.encode("utf-8")
                return status, body
        return 404, b"{}"
    return _open


class QuoteEngineTests(unittest.TestCase):
    def test_payout_recalculation_and_duration_parsing(self):
        self.assertEqual(recalculate_payout(1000.0, 6.85, 93.3725), 92732.9)
        self.assertEqual(recalculate_payout(1000.0, 0.0, 93.11), 93110.0)
        self.assertEqual(recalculate_payout(10.0, 50.0, 90.0), 0.0)
        self.assertEqual(parse_iso_duration_minutes("PT8H22M16S"), 502.27)
        self.assertEqual(format_delivery_label(0.5), "Under 1 min")
        self.assertEqual(format_delivery_label(30), "30 min")
        self.assertEqual(format_delivery_label(None), "Not disclosed")

    def test_multi_source_normalization_dedup_and_sorting(self):
        wise_payload = {
            "providers": [
                {
                    "alias": "wise",
                    "name": "Wise",
                    "type": "moneyTransferProvider",
                    "quotes": [
                        {
                            "rate": 93.3725,
                            "fee": 6.85,
                            "receivedAmount": 92732.9,
                            "sourceCountry": "US",
                            "targetCountry": "IN",
                            "dateCollected": hours_ago(1),
                            "deliveryEstimation": {"duration": {"min": "PT30M", "max": "PT30M"}},
                        }
                    ],
                },
                {
                    "alias": "remitly",
                    "name": "Remitly",
                    "type": "moneyTransferProvider",
                    "quotes": [
                        {
                            "rate": 93.0,
                            "fee": 0.0,
                            "receivedAmount": 93000.0,
                            "sourceCountry": "US",
                            "targetCountry": "IN",
                            "dateCollected": hours_ago(2),
                        }
                    ],
                },
                {
                    "alias": "wells-fargo",
                    "name": "Wells Fargo",
                    "type": "bank",
                    "quotes": [
                        {
                            "rate": 90.4945,
                            "fee": 0.0,
                            "receivedAmount": 90494.57,
                            "sourceCountry": "US",
                            "targetCountry": "IN",
                            "dateCollected": hours_ago(30),
                        }
                    ],
                },
                {
                    "alias": "instarem",
                    "name": "Instarem",
                    "type": "moneyTransferProvider",
                    "quotes": [
                        {
                            "rate": 94.0,
                            "fee": 0.0,
                            "receivedAmount": 94000.0,
                            "sourceCountry": "US",
                            "targetCountry": "IN",
                        }
                    ],
                },
                {
                    "alias": "wrong-country",
                    "name": "Wrong Country Co",
                    "type": "moneyTransferProvider",
                    "quotes": [
                        {
                            "rate": 95.0,
                            "fee": 0.0,
                            "receivedAmount": 95000.0,
                            "sourceCountry": "GB",
                            "targetCountry": "IN",
                        }
                    ],
                },
            ]
        }
        remitly_payload = {
            "estimate": {
                "exchange_rate": {"base_rate": "93.15"},
                "fee": {"total_fee_amount": "0.00"},
                "receive_amount": "93150.00",
            }
        }
        boc_payload = {
            "observations": [
                {"d": "2026-12-24", "FXUSDCAD": {"v": "1.4339"}, "FXINRCAD": {"v": "0.01544"}}
            ]
        }
        ecb_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
            'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
            '<Cube><Cube time="2026-12-24">'
            '<Cube currency="USD" rate="1.0695"/>'
            '<Cube currency="INR" rate="99.30"/>'
            '</Cube></Cube></gesmes:Envelope>'
        )
        frankfurter_payload = [{"date": "2026-12-28", "base": "USD", "quote": "INR", "rate": 92.83}]

        opener = fake_opener(
            {
                "api.wise.com": (200, wise_payload),
                "api.remitly.io": (200, remitly_payload),
                "bankofcanada.ca": (200, boc_payload),
                "ecb.europa.eu": (200, ecb_xml),
                "nrb.org.np": UpstreamHTTPError(503, "Maintenance"),
                "api.frankfurter.dev": (200, frankfurter_payload),
            }
        )
        cache = TTLCache()
        rl = SourceRateLimiter()
        engine = QuoteEngine(
            adapters=[
                WiseComparisonAdapter(cache=cache, rate_limiter=rl, opener=opener),
                RemitlyDirectAdapter(cache=cache, rate_limiter=rl, opener=opener),
                BankOfCanadaAdapter(cache=cache, rate_limiter=rl, opener=opener),
                EcbReferenceAdapter(cache=cache, rate_limiter=rl, opener=opener),
                NrbOfficialAdapter(cache=cache, rate_limiter=rl, opener=opener),
                FrankfurterReferenceAdapter(cache=cache, rate_limiter=rl, opener=opener),
            ]
        )

        req = CorridorRequest("US", "IN", "USD", "INR", 1000.0)
        res = engine.compare(req)

        # Sorted by highest recipient payout; Instarem and wrong-country excluded.
        aliases = [q["alias"] for q in res["quotes"]]
        self.assertEqual(aliases, ["remitly", "wise", "wells-fargo"])
        # Direct Remitly quote preferred over Wise aggregator copy and cross-checked.
        self.assertEqual(res["quotes"][0]["source"], "Remitly Calculator API v3")
        self.assertEqual(res["quotes"][0]["recipientGets"], 93150.0)
        self.assertIn("Cross-checked", res["quotes"][0]["notes"])
        # Bank quote carries bank_transfer_quote dataType.
        self.assertEqual(res["quotes"][2]["dataType"], "bank_transfer_quote")
        self.assertEqual(res["quotes"][2]["institutionType"], "bank")
        # Official central-bank rates separated from customer transfer quotes.
        ref_types = {r["dataType"] for r in res["referenceRates"]}
        self.assertIn("official_bank_published_rate", ref_types)
        self.assertIn("indicative_market_reference", ref_types)
        # Summary counts accurate.
        self.assertEqual(res["summary"]["totalQuotes"], 3)
        self.assertEqual(res["summary"]["transferServiceCount"], 2)
        self.assertEqual(res["summary"]["bankCount"], 1)
        self.assertAlmostEqual(res["summary"]["payoutGapVsLowest"], 2655.43, places=2)

        # Second call hits cache cleanly and marks quotes as cached.
        res2 = engine.compare(req)
        self.assertEqual(res2["quotes"][0]["freshness"], "cached")
        self.assertTrue(any(s["status"] == "cached" for s in res2["sourceStatuses"]))

    def test_graceful_failure_recovery_on_429_and_503(self):
        opener = fake_opener(
            {
                "api.wise.com": UpstreamHTTPError(503, "Service unavailable"),
                "api.remitly.io": UpstreamHTTPError(429, "Rate limited"),
                "api.frankfurter.dev": (200, [{"date": "2026-12-28", "base": "USD", "quote": "INR", "rate": 92.83}]),
            }
        )
        engine = QuoteEngine(
            adapters=[
                WiseComparisonAdapter(cache=TTLCache(), rate_limiter=SourceRateLimiter(), opener=opener),
                RemitlyDirectAdapter(cache=TTLCache(), rate_limiter=SourceRateLimiter(), opener=opener),
                FrankfurterReferenceAdapter(cache=TTLCache(), rate_limiter=SourceRateLimiter(), opener=opener),
            ]
        )
        res = engine.compare(CorridorRequest("US", "IN", "USD", "INR", 1000.0))
        self.assertEqual(res["quotes"], [])
        self.assertEqual(len(res["referenceRates"]), 1)
        statuses = {s["adapterId"]: s["status"] for s in res["sourceStatuses"]}
        self.assertEqual(statuses["wise_comparison_v4"], "error")
        self.assertEqual(statuses["remitly_calculator_v3"], "rate_limited")
        self.assertEqual(statuses["frankfurter_v2"], "ok")
        # Unavailable registry still provides official links instead of fabricating quotes.
        self.assertTrue(len(res["unavailableProviders"]) > 0)

    def test_http_server_endpoints_and_validation(self):
        opener = fake_opener(
            {
                "api.wise.com": (200, {"providers": []}),
                "api.frankfurter.dev": (200, [{"date": "2026-12-28", "base": "USD", "quote": "INR", "rate": 92.83}]),
            }
        )
        engine = QuoteEngine(
            adapters=[
                WiseComparisonAdapter(cache=TTLCache(), rate_limiter=SourceRateLimiter(), opener=opener),
                FrankfurterReferenceAdapter(cache=TTLCache(), rate_limiter=SourceRateLimiter(), opener=opener),
            ]
        )
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read())["status"], "ok")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/sources", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(len(json.loads(r.read())["sources"]), 2)
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/v1/quotes?send=US&receive=IN&amount=1000&sc=USD&tc=INR",
                timeout=5,
            ) as r:
                self.assertEqual(r.status, 200)
                data = json.loads(r.read())
                self.assertEqual(data["corridor"]["sourceCurrency"], "USD")
                self.assertEqual(data["corridor"]["targetCurrency"], "INR")
            # Invalid amount returns 400
            try:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v1/quotes?send=US&receive=IN&amount=-5&sc=USD&tc=INR",
                    timeout=5,
                )
                self.fail("Expected HTTP 400 for negative amount")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 400)
        finally:
            srv.shutdown()
            srv.server_close()


class HonestQuoteTests(unittest.TestCase):
    REQ = CorridorRequest("US", "IN", "USD", "INR", 1000.0)

    def run_engine(self, adapter_cls, payload, host):
        opener = fake_opener({host: (200, payload)})
        cache, limiter = TTLCache(), SourceRateLimiter()
        return QuoteEngine(adapters=[adapter_cls(cache=cache, rate_limiter=limiter, opener=opener)]).compare(self.REQ)

    def test_old_price_is_listed_last_and_never_best(self):
        def p(alias, rate, hours):
            return {"alias": alias, "name": alias, "type": "moneyTransferProvider", "quotes": [{
                "rate": rate, "fee": 0, "receivedAmount": rate * 1000, "sourceCountry": "US", "targetCountry": "IN", "dateCollected": hours_ago(hours)}]}
        res = self.run_engine(WiseComparisonAdapter, {"providers": [p("xoom", 99, 49), p("wise", 90, 1), p("remitly", 91, 47)]}, "api.wise.com")
        self.assertEqual([q["alias"] for q in res["quotes"]], ["remitly", "wise", "xoom"])

    def test_remitly_without_a_stated_fee_is_not_quoted(self):
        for fee in ({}, {"total_fee_amount": None}, {"total_fee_amount": "-1"}):
            res = self.run_engine(RemitlyDirectAdapter, {"estimate": {"exchange_rate": {"base_rate": "90"}, "fee": fee, "receive_amount": "90000"}}, "api.remitly.io")
            self.assertEqual(res["quotes"], [], str(fee))


if __name__ == "__main__":
    unittest.main()
