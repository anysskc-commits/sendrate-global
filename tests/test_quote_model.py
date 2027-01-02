"""The shared quote shape: validation, duplicates, expiry and ranking. Also the World Bank survey reader. All prices here are invented."""
import datetime as dt
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_benchmarks as B  # noqa: E402
import quote_model as Q  # noqa: E402

NOW = dt.datetime(2027, 1, 2, 12, 0, tzinfo=dt.timezone.utc)


def q(**kw):
    base = dict(provider="Mock Pay", send_country="US", receive_country="NP", send_currency="USD", receive_currency="NPR", send_amount=1000, exchange_rate=150.0,
                transfer_fee=2, recipient_receives=149700.0, payout_basis="quoted", payout_method="bank_deposit", quote_type="verified_quote", source_method="public_api",
                source_url="https://mock.example/", captured_at="2027-01-02T11:30:00Z", verification_status="verified", status="ok")
    return Q.quote(**{**base, **kw})


class Validation(unittest.TestCase):
    def test_good_quote(self):
        self.assertEqual(Q.problems(q(), NOW, reference=151, previous=150.2, previous_reference=151), [])
        self.assertTrue(Q.can_be_best(q(), NOW))

    def test_each_rule(self):
        for change, code in (({"exchange_rate": None}, "missing:exchange_rate"), ({"exchange_rate": -1}, "invalid:exchange_rate"), ({"exchange_rate": float("nan")}, "invalid:exchange_rate"),
                             ({"receive_currency": "USD"}, "same_currency"), ({"send_currency": "US"}, "invalid:send_currency"), ({"send_amount": 0}, "invalid:send_amount"),
                             ({"transfer_fee": -1}, "invalid:transfer_fee"), ({"transfer_fee": 1000}, "fee_exceeds_amount"), ({"recipient_receives": 160000}, "payout_does_not_match"),
                             ({"recipient_receives": 140000}, "payout_does_not_match"), ({"payout_method": "pigeon"}, "unsupported_payout_method"), ({"source_url": "http://x"}, "invalid:source_url"),
                             ({"captured_at": "2026-12-31T11:00:00Z"}, "too_old"), ({"captured_at": "2027-01-02T13:00:00Z"}, "captured_in_future"), ({"captured_at": None}, "missing:captured_at"),
                             ({"expires_at": "2027-01-02T12:00:00Z"}, "expired"), ({"quote_type": "guess"}, "unknown_category")):
            self.assertIn(code, Q.problems(q(**change), NOW), change)
            self.assertFalse(Q.can_be_best(q(**change), NOW), change)

    def test_fee_on_top_is_accepted(self):
        self.assertEqual(Q.problems(q(recipient_receives=150000.0), NOW), [])

    def test_reference_and_movement(self):
        self.assertIn("outside_reference_range", Q.problems(q(), NOW, reference=140))
        self.assertIn("implausible_move", Q.problems(q(), NOW, reference=150, previous=140, previous_reference=150))
        self.assertEqual(Q.problems(q(), NOW, reference=150, previous=140, previous_reference=140), [], "the market moved too")

    def test_unknown_field_is_refused(self):
        with self.assertRaises(TypeError):
            Q.quote(provder="x")


class Ranking(unittest.TestCase):
    def test_payout_beats_rate(self):
        r = Q.rank([q(provider="High rate", exchange_rate=151, transfer_fee=20, recipient_receives=147980.0), q()], NOW)
        self.assertEqual(r["best"]["provider"], "Mock Pay")

    def test_only_verified_quotes_win(self):
        better = dict(exchange_rate=152, recipient_receives=151696.0)
        r = Q.rank([q(), q(provider="Seen", quote_type="observed_rate", source_method="public_page", **better), q(provider="Guess", quote_type="estimated_rate", **better),
                    q(provider="Visitor", source_method="user_submission", verification_status="pending", **better), q(provider="Market", quote_type="market_reference", source_method="reference_feed", **better),
                    q(provider="Stale", status="stale", **better), q(provider="No fee", transfer_fee=None, **better)], NOW)
        self.assertEqual(r["best"]["provider"], "Mock Pay")
        self.assertEqual([[x["provider"] for x in r[k]] for k in ("observed", "estimated")], [["Seen"], ["Guess"]])
        self.assertEqual({x["provider"] for x in r["unranked"]}, {"Visitor", "Market", "Stale", "No fee"})
        self.assertIsNone(Q.rank([q(verification_status="pending")], NOW)["best"])

    def test_duplicates(self):
        rows = [q(captured_at="2027-01-02T10:00:00Z"), q(provider="MOCK-PAY"), q(quote_type="observed_rate", captured_at="2027-01-02T11:59:00Z"), q(payout_method="cash_pickup")]
        left = Q.dedupe(rows)
        self.assertEqual(len(left), 2)
        self.assertEqual(left[0]["captured_at"], "2027-01-02T11:30:00Z")

    def test_published_row_has_no_payout_without_a_fee(self):
        e = {"provider": "A", "country": "AE", "currency": "AED", "toCurrency": "INR", "rate": 25, "sourceUrl": "https://a.example/", "fetchedAt": "2027-01-02T11:30:00Z", "status": "ok", "rankable": True}
        self.assertIsNone(Q.from_published(e, 1000)["recipient_receives"])
        self.assertEqual(Q.from_published(e, 1000, 15)["recipient_receives"], 24625)
        self.assertEqual(Q.from_published({**e, "status": "stale"}, 1000, 15)["status"], "stale")


HEAD = list(B.COLUMNS)


def sheet_row(n, cells):
    return f'<row r="{n}">' + "".join(f'<c r="{chr(65 + i)}{n}" t="inlineStr"><is><t>{c}</t></is></c>' if not isinstance(c, (int, float)) else f'<c r="{chr(65 + i)}{n}"><v>{c}</v></c>' for i, c in enumerate(cells) if c is not None) + "</row>"


class Survey(unittest.TestCase):
    def book(self, rows):
        f = tempfile.NamedTemporaryFile(suffix=".xlsx")
        self.addCleanup(f.close)
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Dataset (from Q2 2016)" r:id="r1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="x"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(sheet_row(i, r) for i, r in enumerate([HEAD, *rows], 1)) + "</sheetData></worksheet>")
        f.flush()
        return f.name

    def test_latest_quarter_only(self):
        ok = ["2025_3Q", "USA", "NPL", "Mock  Pay", "Cash", "Same day", 200, "USD", 2, 1.5, 2.5, 500, 2, 1.5, 1.9, "Yes", "Mobile wallet", 45889]
        old, hidden, unknown = ["2025_1Q", *ok[1:]], [*ok[:15], "No", *ok[16:]], ["2025_3Q", "ZZZ", *ok[2:]]
        by, quarter = B.parse(B.read_rows(self.book([old, ok, ok, hidden, unknown])), B.iso2_map())
        self.assertEqual((quarter, list(by), len(by["US"])), ("2025_3Q", ["US"], 1))
        self.assertEqual(by["US"][0], {"provider": "Mock Pay", "to": "NP", "currency": "USD", "payIn": "Cash", "payOut": "mobile_wallet", "speed": "Same day", "date": "2025-08-20",
                                       "small": [200, 2, 1.5, 2.5], "large": [500, 2, 1.5, 1.9]})

    def test_a_renamed_column_stops_the_build(self):
        with self.assertRaises(ValueError):
            B.parse([["period", "other"]], {})

    def test_committed_files(self):
        import json
        index = json.loads((ROOT / "web/data/benchmarks.json").read_text(encoding="utf-8"))
        self.assertEqual(index["licence"], "CC BY 4.0")
        self.assertIn("remittanceprices.worldbank.org", index["attribution"])
        for cc in index["countries"]:
            self.assertTrue((ROOT / f"web/data/benchmark-{cc}.json").exists())


class Scheduling(unittest.TestCase):
    def test_refresh_runs_every_30_minutes_and_never_twice_at_once(self):
        text = (ROOT / ".github/workflows/gulf-rates.yml").read_text(encoding="utf-8")
        for part in ('cron: "7,37 * * * *"', "group: gulf-rate-refresh", "cancel-in-progress: false", "timeout-minutes: 12"):
            self.assertIn(part, text)
        self.assertIn("group: gulf-rate-refresh", (ROOT / ".github/workflows/benchmarks.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
