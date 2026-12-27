"""SendRate bot verification.

Run:  python test_bot.py
- Live: fetches all 12 corridors from Frankfurter API v2 and checks 30-day history.
- Offline: alert trigger math, validation, active-user /stats counting, summary formatting,
  and failure handling (API failure must never produce a rate).
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

import httpx

import rates as R
from bot import parse_alert_args, parse_target
from db import Database

LIVE: dict = {}
OFFLINE = bool(os.environ.get("SENDRATE_OFFLINE"))
needs_network = unittest.skipIf(OFFLINE, "live API test (SENDRATE_OFFLINE is set)")


class LiveRates(unittest.TestCase):
    @needs_network
    def test_all_12_corridors_live(self):
        data = asyncio.run(R.fetch_all_latest())
        LIVE["data"] = data
        count = 0
        for base in R.SOURCES:
            for quote in R.DESTINATIONS:
                r = data[base][quote]
                self.assertGreater(r.rate, 0)
                self.assertEqual(r.base, base)
                self.assertEqual(r.quote, quote)
                count += 1
                print(f"  LIVE 1 {base} = {R.fmt_rate(r.rate)} {quote}  (rate date {r.date})")
        self.assertEqual(count, 12)

    @needs_network
    def test_history_30_days_all_corridors(self):
        async def run():
            out = {}
            async with httpx.AsyncClient() as c:
                for base in R.SOURCES:
                    for quote in R.DESTINATIONS:
                        out[(base, quote)] = await R.fetch_history(base, quote, 30, client=c)
            return out
        hist = asyncio.run(run())
        for (base, quote), pts in hist.items():
            vals = [p.rate for p in pts]
            self.assertGreaterEqual(len(pts), 2)
            print(f"  HIST {base}->{quote}: {len(pts)} points {pts[0].date}..{pts[-1].date} "
                  f"high {R.fmt_rate(max(vals))} low {R.fmt_rate(min(vals))} avg {R.fmt_rate(sum(vals)/len(vals))}")

    def test_api_failure_raises_and_never_returns_numbers(self):
        def handler(request):
            return httpx.Response(503, json={"error": "down"})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                await R.fetch_latest_for_base("USD", client=c)
        with self.assertRaises(R.RateUnavailable):
            asyncio.run(run())

        def bad(request):
            return httpx.Response(200, json=[{"date": "2026-12-26", "base": "USD", "quote": "NPR", "rate": None}])
        async def run2():
            async with httpx.AsyncClient(transport=httpx.MockTransport(bad)) as c:
                await R.fetch_latest_for_base("USD", client=c)
        with self.assertRaises(R.RateUnavailable):
            asyncio.run(run2())


class TriggerMath(unittest.TestCase):
    def test_trigger_rules(self):
        self.assertTrue(R.should_trigger(149.50, 149.50))   # equal fires
        self.assertTrue(R.should_trigger(150.10, 149.50))   # above fires
        self.assertFalse(R.should_trigger(149.49, 149.50))  # below does not
        self.assertFalse(R.should_trigger(0, 1))
        self.assertFalse(R.should_trigger(float("nan"), 1))

    def test_validation(self):
        self.assertEqual(parse_alert_args(["usd", "npr", "149.50"]), ("USD", "NPR", 149.5))
        self.assertEqual(parse_alert_args(["GBP", "INR", "118,5"]), ("GBP", "INR", 118.5))
        for bad in (["BTC", "NPR", "1"], ["USD", "EUR", "1"], ["USD", "NPR", "-5"], ["USD", "NPR", "abc"],
                    ["USD", "NPR"], ["USD", "NPR", "0"], ["USD", "NPR", "1e5"]):
            self.assertIsInstance(parse_alert_args(bad), str, bad)
        self.assertIsNone(parse_target("nan"))
        self.assertIsNone(parse_target("inf"))

    def test_target_comma_parsing(self):
        # Thousands-separator commas must not be read as decimal commas (1,500 used to become 1.5).
        cases = {
            "1,500": 1500.0, "1,500.25": 1500.25, "1,500.5": 1500.5, "12,345": 12345.0,
            "1,234,567": 1234567.0, " 1,500 ": 1500.0,
            "149,50": 149.5, "149,5": 149.5, "118,5": 118.5,
            "149.50": 149.5, "150": 150.0, "0,5": 0.5,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_target(text), expected)
        self.assertEqual(parse_alert_args(["USD", "NPR", "1,500"]), ("USD", "NPR", 1500.0))
        for bad in ("1,50,0", "1,5000", "149,1234", "1,50.5", "1.500,25", "1,500.", ",500", "1,,500",
                    "-5", "0", "0,000", "0.0", "nan", "inf", "-inf", "1e5", "abc", "", "١٥٠",
                    "12345678", "12,345,678"):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_target(bad))
        self.assertIsInstance(parse_alert_args(["USD", "NPR", "1,50,0"]), str)


class StatsCounting(unittest.TestCase):
    def test_active_alert_users(self):
        db = Database(":memory:")
        now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        old = now - timedelta(days=45)
        recent = now - timedelta(days=5)
        for uid in range(1, 8):
            db.touch_user(uid, uid, f"u{uid}", now)

        a1 = db.add_alert(1, 1, "USD", "NPR", 150, now)            # user 1: active NPR -> counts
        a2 = db.add_alert(2, 2, "GBP", "INR", 120, old)            # user 2: triggered recently -> counts
        db.mark_triggered(a2, 121.0, recent)
        a3 = db.add_alert(3, 3, "EUR", "NPR", 160, old)            # user 3: triggered 45 days ago -> no
        db.mark_triggered(a3, 161.0, old)
        a4 = db.add_alert(4, 4, "AUD", "INR", 61, now)             # user 4: deleted -> no
        db.delete_alert(a4, 4)
        # user 5: never created an alert -> no
        a6 = db.add_alert(6, 6, "AED", "NPR", 41, old)             # user 6: old but still active -> counts
        self.assertIsNotNone(a6)
        a7 = db.add_alert(7, 7, "CAD", "INR", 65, now)             # user 7: active INR -> counts
        self.assertIsNone(db.add_alert(1, 1, "USD", "NPR", 150, now))  # duplicate rejected
        self.assertFalse(db.delete_alert(a1, 999))                  # cannot delete someone else's alert
        self.assertFalse(db.mark_triggered(a2, 1.0, now))           # cannot re-trigger

        s = db.stats(now)
        print(f"  STATS {s}")
        self.assertEqual(s["total_users"], 7)
        self.assertEqual(s["active_alert_users"], 4)  # users 1, 2, 6, 7
        self.assertEqual(s["by_country"]["NPR"]["active_users"], 2)  # 1, 6
        self.assertEqual(s["by_country"]["INR"]["active_users"], 2)  # 2, 7
        self.assertEqual(s["by_country"]["NPR"]["active"], 2)
        self.assertEqual(s["by_country"]["INR"]["triggered"], 1)
        db.close()


class Formatting(unittest.TestCase):
    def sample(self):
        d = {}
        vals = {"USD": (148.0, 92.0), "GBP": (190.0, 118.0), "AUD": (96.0, 60.0),
                "CAD": (103.0, 64.0), "EUR": (158.0, 99.0), "AED": (40.0, 25.0)}
        for b, (n, i) in vals.items():
            d[b] = {"NPR": R.Rate(b, "NPR", n, "2026-12-26"), "INR": R.Rate(b, "INR", i, "2026-12-26")}
        return d

    def test_daily_summary_format(self):
        for dest in R.DESTINATIONS:
            txt = R.format_daily_summary(dest, self.sample(), "https://example.test")
            print("\n" + txt.replace("<b>", "").replace("</b>", "") + "\n")
            self.assertIn(R.RATE_LABEL, txt)
            self.assertIn(R.SOURCE_LABEL, txt)
            self.assertIn(R.COUNTRY[dest], txt)
            for b in R.SOURCES:
                self.assertIn(f"1 {b} = ", txt)
            self.assertNotIn("Instarem", txt)

    @needs_network
    def test_rates_message_live(self):
        data = LIVE.get("data") or asyncio.run(R.fetch_all_latest())
        for dest in R.DESTINATIONS:
            txt = R.format_rates_message(dest, data)
            print("\n" + txt.replace("<b>", "").replace("</b>", "") + "\n")
            self.assertIn(R.RATE_LABEL, txt)
            self.assertIn("Rate date:", txt)

    def test_fmt_rate(self):
        self.assertEqual(R.fmt_rate(148.61), "148.61")
        self.assertEqual(R.fmt_rate(99.2), "99.20")
        self.assertEqual(R.fmt_rate(96.7325), "96.7325")



# ---------------------------------------------------------------- delivery reliability + /deletedata
from types import SimpleNamespace
from unittest import mock

import bot as B
from telegram.error import Forbidden as TgForbidden, NetworkError as TgNetworkError, TimedOut as TgTimedOut


class FakeBot:
    def __init__(self, fail_with=None):
        self.fail_with = fail_with or {}
        self.sent = []

    async def send_message(self, chat_id, text, parse_mode=None, **kw):
        exc = self.fail_with.get(chat_id)
        if exc is not None:
            raise exc
        self.sent.append((chat_id, text))
        return SimpleNamespace(message_id=len(self.sent))


def fake_context(db, tgbot):
    return SimpleNamespace(bot=tgbot, application=SimpleNamespace(bot_data={"db": db}))


async def fake_rates(base, dests, client=None):
    return {d: R.Rate(base, d, 150.0 if d == "NPR" else 93.0, "2026-12-26") for d in dests}


def status_of(db, alert_id):
    return db.conn.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()


class AlertDelivery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.touch_user(1, 101, "alice")
        self.a1 = self.db.add_alert(1, 101, "USD", "NPR", 149.0)  # 150 >= 149 -> fires

    def tearDown(self):
        self.db.close()

    async def run_check(self, tgbot):
        with mock.patch.object(R, "fetch_latest_for_base", fake_rates):
            await B.check_alerts(fake_context(self.db, tgbot))

    async def test_success_marks_triggered_after_delivery(self):
        tg = FakeBot()
        await self.run_check(tg)
        row = status_of(self.db, self.a1)
        self.assertEqual(len(tg.sent), 1)
        self.assertEqual(row["status"], "triggered")
        self.assertIsNotNone(row["triggered_at"])
        self.assertEqual(row["triggered_rate"], 150.0)
        await self.run_check(tg)  # not sent twice
        self.assertEqual(len(tg.sent), 1)

    async def test_transient_error_keeps_alert_active_and_retries(self):
        for exc in (TgNetworkError("boom"), TgTimedOut("slow"), TgNetworkError("again")):
            tg = FakeBot(fail_with={101: exc})
            await self.run_check(tg)
            row = status_of(self.db, self.a1)
            self.assertEqual(row["status"], "active", f"{exc!r} must not mark the alert triggered")
            self.assertIsNone(row["triggered_at"])
            self.assertEqual(tg.sent, [])
        self.assertEqual(status_of(self.db, self.a1)["delivery_attempts"], 3)
        self.assertIn("NetworkError", status_of(self.db, self.a1)["last_delivery_error"])
        tg = FakeBot()  # Telegram recovered
        await self.run_check(tg)
        row = status_of(self.db, self.a1)
        self.assertEqual(len(tg.sent), 1)
        self.assertEqual(row["status"], "triggered")
        self.assertIsNotNone(row["triggered_at"])

    async def test_forbidden_closes_alert_without_looping(self):
        tg = FakeBot(fail_with={101: TgForbidden("Forbidden: bot was blocked by the user")})
        await self.run_check(tg)
        self.assertEqual(status_of(self.db, self.a1)["status"], "blocked")
        self.assertEqual([a["id"] for a in self.db.active_alerts()], [])
        tg2 = FakeBot()
        await self.run_check(tg2)
        self.assertEqual(tg2.sent, [])

    async def test_not_triggered_when_below_target(self):
        a2 = self.db.add_alert(1, 101, "USD", "NPR", 151.0)
        tg = FakeBot()
        await self.run_check(tg)
        self.assertEqual(status_of(self.db, a2)["status"], "active")
        self.assertEqual(len(tg.sent), 1)

    async def test_overlapping_checks_do_not_double_send(self):
        tg = FakeBot()
        with mock.patch.object(R, "fetch_latest_for_base", fake_rates):
            ctx = fake_context(self.db, tg)
            await asyncio.gather(B.check_alerts(ctx), B.check_alerts(ctx))
        self.assertEqual(len(tg.sent), 1)


class FakeMessage:
    def __init__(self):
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append((text, kw))


class FakeQuery:
    def __init__(self, data):
        self.data = data
        self.edits = []

    async def answer(self, *a, **k):
        pass

    async def edit_message_text(self, text, **kw):
        self.edits.append(text)


class DeleteData(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Database(":memory:")
        for uid in (1, 2):
            self.db.touch_user(uid, uid + 100, f"u{uid}")
        self.db.add_alert(1, 101, "USD", "NPR", 149.0)
        a = self.db.add_alert(1, 101, "GBP", "INR", 120.0)
        self.db.mark_triggered(a, 121.0)
        self.db.add_alert(2, 102, "EUR", "NPR", 160.0)

    def tearDown(self):
        self.db.close()

    def ctx(self):
        c = fake_context(self.db, FakeBot())
        c.user_data = {}
        return c

    async def test_command_asks_confirmation_without_deleting(self):
        msg = FakeMessage()
        upd = SimpleNamespace(effective_message=msg, effective_user=SimpleNamespace(id=1), callback_query=None)
        await B.cmd_deletedata(upd, self.ctx())
        self.assertEqual(len(msg.replies), 1)
        self.assertIn("Delete all your SendRate data?", msg.replies[0][0])
        self.assertEqual(len(self.db.list_alerts(1)), 2)

    async def test_confirm_deletes_only_that_user(self):
        q = FakeQuery("deldata:yes")
        upd = SimpleNamespace(callback_query=q, effective_user=SimpleNamespace(id=1))
        await B.cb_deletedata(upd, self.ctx())
        self.assertIn("Deleted", q.edits[0])
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM alerts WHERE user_id=1").fetchone()[0], 0)
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM users WHERE user_id=1").fetchone()[0], 0)
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM alerts WHERE user_id=2").fetchone()[0], 1)
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM users WHERE user_id=2").fetchone()[0], 1)

    async def test_cancel_keeps_data(self):
        q = FakeQuery("deldata:no")
        upd = SimpleNamespace(callback_query=q, effective_user=SimpleNamespace(id=1))
        await B.cb_deletedata(upd, self.ctx())
        self.assertIn("Cancelled", q.edits[0])
        self.assertEqual(len(self.db.list_alerts(1)), 2)

    def test_listed_in_start_and_help(self):
        self.assertIn("/deletedata", B.WELCOME)

    def test_migration_adds_columns_to_old_db(self):
        import sqlite3, tempfile, os
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = sqlite3.connect(path)
            conn.executescript("""CREATE TABLE alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL, base TEXT NOT NULL, quote TEXT NOT NULL, target REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL, triggered_at TEXT, triggered_rate REAL);""")
            conn.commit(); conn.close()
            db = Database(path)
            cols = {r[1] for r in db.conn.execute("PRAGMA table_info(alerts)").fetchall()}
            self.assertTrue({"delivery_attempts", "last_delivery_error", "last_delivery_at"} <= cols)
            db.close()
        finally:
            os.remove(path)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if res.wasSuccessful() else 1)


class MyAlertsButton(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.touch_user(1, 101, "alice")
        self.alert_id = self.db.add_alert(1, 101, "USD", "NPR", 149.0)

    def tearDown(self):
        self.db.close()

    def test_menu_handler_accepts_myalerts(self):
        app = B.build_app("123456:TESTTOKEN", ":memory:")
        matched = []
        for group in app.handlers.values():
            for handler in group:
                pattern = getattr(handler, "pattern", None)
                if pattern is not None and pattern.match("myalerts"):
                    matched.append(handler.callback.__name__)
        self.assertIn("cb_menu", matched)
        self.assertIsNotNone(B.MENU_RE.fullmatch("myalerts"))
        self.assertIsNone(B.MENU_RE.fullmatch("myalerts:1"))

    async def test_myalerts_button_shows_alerts(self):
        q = FakeQuery("myalerts")
        upd = SimpleNamespace(callback_query=q, effective_user=SimpleNamespace(id=1), effective_chat=None)
        ctx = fake_context(self.db, FakeBot())
        ctx.user_data = {}
        await B.cb_menu(upd, ctx)
        self.assertEqual(len(q.edits), 1)
        self.assertIn("Your alerts", q.edits[0])
        self.assertIn(f"#{self.alert_id}", q.edits[0])
        self.assertIn("USD", q.edits[0])

