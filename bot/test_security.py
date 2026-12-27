"""Offline security regression tests. Run: python -m unittest test_security"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx

import bot as B
import rates as R
from db import MAX_ACTIVE_ALERTS_PER_USER, AlertLimitError, Database
from ratelimit import LIMITS, RateLimiter

TODAY = datetime.now(timezone.utc).date()
EVIL = '<a href="https://evil.example">claim refund</a>'


def row(**over):
    r = {"date": TODAY.isoformat(), "base": "USD", "quote": "NPR", "rate": 150.0}
    r.update(over)
    return r


def fetch(payload=None, *, raw=None, status=200, fn=None):
    def handler(request):
        return httpx.Response(status, content=raw if raw is not None else json.dumps(payload).encode())

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            if fn:
                return await fn(c)
            return await R.fetch_latest_for_base("USD", ("NPR",), c)

    return asyncio.run(run())


class ApiValidation(unittest.TestCase):
    def test_valid_row_accepted(self):
        self.assertEqual(fetch([row()])["NPR"].rate, 150.0)

    def test_bad_rows_rejected(self):
        bad_dates = [EVIL, "", "2026-13-01", "2026-02-30", "20261226", None, 20261226,
                     (TODAY + timedelta(days=30)).isoformat(), (TODAY - timedelta(days=60)).isoformat(),
                     TODAY.isoformat() + "\n"]
        bad_rates = [None, "150", True, 0, -1, float("nan"), float("inf"), 10 ** 400, 2_000_000]
        for over in [{"date": d} for d in bad_dates] + [{"rate": x} for x in bad_rates] + [{"base": "GBP"}]:
            with self.subTest(over=str(over)[:60]), self.assertRaises(R.RateUnavailable):
                fetch([row(**over)])

    def test_bad_payloads_rejected(self):
        for raw in (b"{}", b"null", b"<html>", b"", b"[1, 2]"):
            with self.subTest(raw=raw), self.assertRaises(R.RateUnavailable):
                fetch(raw=raw)

    def test_oversized_response_rejected(self):
        with self.assertRaises(R.RateUnavailable):
            fetch(raw=b"[" + b" " * (R.MAX_RESPONSE_BYTES + 1) + b"]")

    def test_redirect_and_error_status_rejected(self):
        for status in (302, 429, 500):
            with self.subTest(status=status), self.assertRaises(R.RateUnavailable):
                fetch([row()], status=status)

    def test_history_drops_invalid_and_duplicate_rows(self):
        y = (TODAY - timedelta(days=1)).isoformat()
        payload = [row(date=y), row(), row(rate=151.0), row(date=EVIL), row(date="1999-01-01")]
        pts = fetch(payload, fn=lambda c: R.fetch_history("USD", "NPR", 30, client=c))
        self.assertEqual([(p.date, p.rate) for p in pts], [(y, 150.0), (TODAY.isoformat(), 151.0)])


class HtmlInjection(unittest.TestCase):
    def test_no_upstream_markup_reaches_messages(self):
        data = {b: {d: R.Rate(b, d, 1.5, EVIL) for d in R.DESTINATIONS} for b in R.SOURCES}
        for dest in R.DESTINATIONS:
            for text in (R.format_rates_message(dest, data), R.format_daily_summary(dest, data)):
                self.assertNotIn("<a ", text)
                self.assertNotIn("evil.example", text)

    def test_site_url_is_https_and_escaped(self):
        self.assertNotIn("javascript:", R.format_daily_summary("NPR", {}, "javascript:alert(1)"))
        out = R.format_daily_summary("NPR", {}, 'https://x.example/?a=1&b="<i>')
        self.assertIn("&amp;b=&quot;&lt;i&gt;", out)


class RateLimits(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.rl = RateLimiter(clock=lambda: self.now)

    def test_limits_reset_and_isolation(self):
        for _ in range(LIMITS["costly"]):
            self.assertTrue(self.rl.allow(1, "costly"))
        self.assertFalse(self.rl.allow(1, "costly"))
        self.assertTrue(self.rl.allow(1, "general"))
        self.assertTrue(self.rl.allow(2, "costly"))
        while self.rl.allow(1, "general"):
            pass
        self.assertTrue(self.rl.allow(1, "privacy"), "deletion must stay possible")
        self.now = 61
        self.assertTrue(self.rl.allow(1, "costly"))

    def test_warns_once_per_window(self):
        self.assertTrue(self.rl.should_warn(1))
        self.assertFalse(self.rl.should_warn(1))


class Guard(unittest.IsolatedAsyncioTestCase):
    def make(self, text="/rates", chat_type="private"):
        replies = []

        async def reply_text(t, **kw):
            replies.append(t)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=1), effective_chat=SimpleNamespace(type=chat_type),
            callback_query=None, effective_message=SimpleNamespace(text=text, reply_text=reply_text))
        context = SimpleNamespace(user_data={}, application=SimpleNamespace(bot_data={"limiter": RateLimiter(lambda: 0.0)}))
        return update, context, replies

    async def test_flood_is_stopped_with_one_warning(self):
        update, context, replies = self.make()
        for _ in range(LIMITS["costly"]):
            await B.guard(update, context)
        for _ in range(5):
            with self.assertRaises(B.ApplicationHandlerStop):
                await B.guard(update, context)
        self.assertEqual(replies, [B.LIMIT_MSG])

    async def test_group_chats_are_ignored(self):
        update, context, replies = self.make(chat_type="group")
        with self.assertRaises(B.ApplicationHandlerStop):
            await B.guard(update, context)
        self.assertEqual(replies, [])


class InputsAndLogs(unittest.TestCase):
    def test_callback_data_and_numbers(self):
        for bad in ("dest:XXX", "del:" + "9" * 40, "del:-1", "rates:NPR:x"):
            self.assertIsNone(B.MENU_RE.fullmatch(bad))
        self.assertIsNone(B.parse_target("١٥٠"))  # non-ASCII digits
        self.assertLess(len(B.parse_alert_args(["x" * 4000, "NPR", "1"])), 300)

    def test_token_redacted_from_logs(self):
        token = "123456789:" + "A" * 35  # fake, assembled so secret scanners ignore this file
        rec = logging.LogRecord("x", 40, "f", 1, "GET https://api.telegram.org/bot%s/getMe", (token,), None)
        out = B.RedactingFormatter("%(message)s").format(rec)
        self.assertNotIn(token, out)
        self.assertIn("[REDACTED]", out)


class Storage(unittest.TestCase):
    def test_owner_only_permissions_and_secure_delete(self):
        if os.name != "posix":
            self.skipTest("POSIX permissions")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data", "t.db")
            db = Database(path)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode), 0o700)
            self.assertEqual(db.conn.execute("PRAGMA secure_delete").fetchone()[0], 1)
            db.close()
            os.chmod(path, 0o644)
            Database(path).close()
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_limit_enforced_and_transaction_rolled_back(self):
        db = Database(":memory:")
        for i in range(MAX_ACTIVE_ALERTS_PER_USER):
            db.add_alert(1, 1, "USD", "NPR", 100 + i)
        with self.assertRaises(AlertLimitError):
            db.add_alert(1, 1, "USD", "NPR", 999)
        self.assertFalse(db.conn.in_transaction)
        self.assertEqual(db.count_active(1), MAX_ACTIVE_ALERTS_PER_USER)

    def test_single_delete_is_permanent(self):
        db = Database(":memory:")
        a = db.add_alert(1, 1, "USD", "NPR", 150)
        db.delete_alert(a, 1)
        self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 0)

    def test_retention(self):
        db = Database(":memory:")
        now = datetime.now(timezone.utc)
        ago = lambda days: now - timedelta(days=days)
        for uid, seen in ((1, 400), (2, 400), (3, 10)):
            db.touch_user(uid, uid, None, ago(seen))
        old = db.add_alert(3, 3, "USD", "NPR", 1, ago(200))
        db.mark_triggered(old, 2, ago(100))
        recent = db.add_alert(3, 3, "USD", "INR", 1, ago(20))
        db.mark_triggered(recent, 2, ago(10))
        db.add_alert(2, 2, "USD", "NPR", 500, ago(400))  # still active: kept
        self.assertEqual(db.purge_expired(now), {"alerts": 1, "users": 1})
        self.assertEqual([r[0] for r in db.conn.execute("SELECT user_id FROM users ORDER BY 1")], [2, 3])


if __name__ == "__main__":
    unittest.main()
