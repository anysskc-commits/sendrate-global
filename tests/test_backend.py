"""Backend tests: email alerts, worker, manual rates and the admin dashboard. No outside network is used."""
import http.client
import json
import os
import re
import socketserver
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import admin, feeds, mailer, server, worker  # noqa: E402
from api.store import Store, iso, now  # noqa: E402

PW = "a long test password"


class Mail(socketserver.StreamRequestHandler):
    """A tiny SMTP server that keeps what it receives."""
    box, reject = [], False

    def handle(self):
        def say(t):
            self.wfile.write(t.encode() + b"\r\n")
        say("220 test")
        while line := self.rfile.readline().decode().strip():
            cmd = line.split(":")[0].split()[0].upper()
            if cmd == "DATA":
                say("354 go")
                data = b""
                while not data.endswith(b"\r\n.\r\n"):
                    data += self.rfile.readline()
                Mail.box.append(data.decode().replace("=\r\n", "").replace("=3D", "="))
                say("250 ok")
            elif cmd == "RCPT" and Mail.reject:
                say("550 no such user")
            elif cmd == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


class Stub:
    def list_sources(self):
        return []

    def compare(self, req, bypass_cache=False):
        return {"corridor": req.to_dict(), "quotes": [], "referenceRates": [], "sourceStatuses": [{"adapterId": "x", "status": "error", "detail": "down"}]}


def serve(cls, handler):
    s = cls(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
    return s


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        Mail.box, Mail.reject = [], False
        self.smtp = serve(socketserver.ThreadingTCPServer, Mail)
        env = {"SENDRATE_DB": self.tmp.name + "/t.db", "SENDRATE_SECRET": "s" * 40, "SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(self.smtp.server_address[1]),
               "SMTP_FROM": "alerts@example.org", "SENDRATE_PUBLIC_URL": "https://api.example.org", "SENDRATE_API_QUIET": "1", "SENDRATE_GITHUB_TOKEN": "", "SENDRATE_FEED_DIR": self.tmp.name + "/feeds"}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        self.store = Store(env["SENDRATE_DB"])
        self.web = serve(ThreadingHTTPServer, server.make_handler(Stub(), self.store))
        self.adm = serve(ThreadingHTTPServer, admin.make_handler(self.store))

    def tearDown(self):
        for s in (self.smtp, self.web, self.adm):
            s.shutdown()
            s.server_close()
        self.env.stop()
        self.tmp.cleanup()

    def call(self, srv, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        c.request(method, path, body, headers or {})
        r = c.getresponse()
        text = r.read().decode()
        c.close()
        return r.status, text, r

    def form(self, srv, path, data, headers=None):
        return self.call(srv, "POST", path, urllib.parse.urlencode(data), {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})

    def sign_up(self, **kw):
        body = {"email": "Reader@Example.org", "base": "AED", "quote": "INR", "target": 20, **kw}
        return self.call(self.web, "POST", "/api/v1/alerts", json.dumps(body), {"Content-Type": "application/json"})

    def link(self, kind):
        return re.search(rf"/api/v1/alerts/{kind}\?t=([\w.]+)", Mail.box[-1])[1]

    def confirmed(self, **kw):
        self.assertEqual(self.sign_up(**kw)[0], 202)
        self.assertEqual(self.form(self.web, "/api/v1/alerts/confirm", {"t": self.link("confirm")})[0], 200)


def rates(value):
    return lambda req, timeout: (200, json.dumps([{"base": "AED", "quote": "INR", "rate": value, "date": "2027-01-01"}] if "frankfurter" in req.full_url else {}).encode())


class AlertTest(Base):
    def test_signup_confirm_trigger_once(self):
        self.assertEqual(self.sign_up()[0], 202)
        self.assertEqual(self.store.active_alerts(), [])
        token = self.link("confirm")
        self.assertIn("Switch on alert", self.call(self.web, "GET", f"/api/v1/alerts/confirm?t={token}")[1])
        self.assertEqual(self.store.active_alerts(), [], "opening the link must not confirm")
        self.form(self.web, "/api/v1/alerts/confirm", {"t": token})
        self.assertEqual(len(self.store.active_alerts()), 1)
        self.assertEqual(worker.check_alerts(self.store, rates(19.9))["sent"], 0)
        self.assertEqual(worker.check_alerts(self.store, rates(20.1))["sent"], 1)
        self.assertIn("1 AED = 20.1 INR", Mail.box[-1])
        self.assertEqual(worker.check_alerts(self.store, rates(20.2))["sent"], 0)

    def test_undelivered_alert_stays_active(self):
        self.confirmed()
        Mail.reject = True
        self.assertEqual(worker.check_alerts(self.store, rates(21))["failed"], 1)
        self.assertEqual(self.store.active_alerts()[0]["attempts"], 1)
        Mail.reject = False
        self.assertEqual(worker.check_alerts(self.store, rates(21))["sent"], 1)

    def test_no_rate_is_not_a_trigger(self):
        self.confirmed(direction="below", target=999)

        def down(req, timeout):
            raise OSError("down")
        with mock.patch("time.sleep"):
            r = worker.check_alerts(self.store, down)
        self.assertEqual((r["noRate"], r["sent"]), (1, 0))

    def test_provider_alert_uses_best_current_rate(self):
        self.confirmed(kind="provider", sendCountry="AE")
        row = {"sourceId": "a", "provider": "A", "country": "AE", "currency": "AED", "toCurrency": "INR", "rate": 25, "rankable": True, "fetchedAt": iso(), "publishedAt": None, "sourceUrl": "https://a.example/"}
        data = {"published-rates.json": {"providers": [{**row, "sourceId": "no", "provider": "Unapproved", "rate": 99}, {**row, "provider": "Old", "rate": 98, "fetchedAt": iso(now() - timedelta(hours=49))}, row]},
                "approved-sources.json": {"approved": {"a": {"status": "approved"}}}}
        with mock.patch.object(feeds, "load", lambda n: data.get(n, {})):
            self.assertEqual(worker.check_alerts(self.store)["sent"], 1)
        self.assertIn("1 AED = 25 INR", Mail.box[-1])

    def test_free_limit_and_mail_cap(self):
        for t in (20, 21, 22):
            self.confirmed(target=t)
        with self.store.db() as db:
            db.execute("UPDATE subscribers SET mail_count=0")
        self.assertEqual(self.sign_up(target=23)[0], 202)
        self.assertIn("alert limit", Mail.box[-1])
        self.assertEqual(len(self.store.active_alerts()), 3)
        for _ in range(5):
            self.store.may_mail(1)
        self.assertFalse(self.store.may_mail(1))

    def test_bad_input_and_tokens(self):
        for bad in ({"email": "x"}, {"email": "a@b.co\r\nBcc: c@d.co"}, {"target": 0}, {"target": True}, {"target": float("nan")}, {"quote": "AED"}, {"kind": "provider"}, {"direction": "up"}):
            self.assertEqual(self.sign_up(**bad)[0], 400, bad)
        self.assertEqual(self.call(self.web, "POST", "/api/v1/alerts", "x" * 5000, {"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.call(self.web, "POST", "/api/v1/alerts", "[]", {"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.call(self.web, "POST", "/api/v1/alerts", "{}", {"Content-Type": "text/plain"})[0], 415)
        self.confirmed()
        for t in ("manage.1." + "0" * 64, mailer.sign("confirm", 1), "manage.²." + "0" * 64, "%00"):
            self.assertEqual(self.call(self.web, "GET", "/api/v1/alerts/manage?t=" + urllib.parse.quote(t))[0], 404)

    def test_manage_and_erase(self):
        self.confirmed()
        t = self.link("manage")
        self.assertIn("AED to INR", self.call(self.web, "GET", "/api/v1/alerts/manage?t=" + t)[1])
        self.assertEqual(self.form(self.web, "/api/v1/alerts/erase", {"t": t})[0], 200)
        self.assertEqual(self.store.rows("SELECT * FROM subscribers"), [])
        self.assertEqual(self.store.rows("SELECT * FROM alerts"), [])

    def test_off_without_configuration(self):
        for name, value in (("SMTP_HOST", ""), ("SENDRATE_SECRET", "short"), ("SENDRATE_PUBLIC_URL", "")):
            with mock.patch.dict(os.environ, {name: value}):
                self.assertEqual(self.sign_up()[0], 503)
                self.assertIn("false", self.call(self.web, "GET", "/api/v1/alerts/status")[1])

    def test_signup_rate_limit(self):
        self.assertEqual([self.sign_up(email=f"p{i}@example.org")[0] for i in range(6)], [202] * 5 + [429])

    def test_purge(self):
        self.sign_up()
        with self.store.db() as db:
            db.execute("UPDATE alerts SET created_at='2020-01-01T00:00:00Z'")
            db.execute("UPDATE subscribers SET created_at='2020-01-01T00:00:00Z'")
        self.store.purge()
        self.assertEqual(self.store.rows("SELECT * FROM subscribers"), [])

    def test_feed_failure_keeps_last_copy(self):
        good = lambda req, timeout: (200, b'{"v": 1}')  # noqa: E731
        bad = lambda req, timeout: (200, b"<html>")  # noqa: E731
        self.assertEqual(feeds.refresh(good), [])
        self.assertEqual(feeds.refresh(bad), list(feeds.FILES))
        self.assertEqual(feeds.load("coverage.json"), {"v": 1})


class ApiTest(Base):
    def test_usage_failures_and_spec(self):
        self.call(self.web, "GET", "/api/v1/quotes?send=AE&receive=IN&sc=AED&tc=INR")
        self.assertEqual(self.store.one("SELECT route FROM usage")["route"], "AE-IN")
        self.assertEqual(self.store.one("SELECT area FROM failures")["area"], "quote source")
        spec = json.loads(self.call(self.web, "GET", "/api/v1/openapi.json")[1])
        for path, ops in spec["paths"].items():
            if "get" in ops and "{" not in path:
                self.assertNotIn("Endpoint not found", self.call(self.web, "GET", path)[1], path)

    def test_published_filter(self):
        self.assertEqual(self.call(self.web, "GET", "/api/v1/published?send=A'")[0], 400)
        self.assertEqual(self.call(self.web, "GET", "/api/v1/published?send=AE&tc=INR")[0], 200)

    def suggest(self, **kw):
        body = {k: v for k, v in {**RATE, "send_amount": 1000, "fee": 10, **kw}.items() if v is not None}
        return self.call(self.web, "POST", "/api/v1/submissions", json.dumps(body), {"Content-Type": "application/json"})[0]

    def test_visitor_submission_stays_unverified(self):
        self.assertEqual(self.suggest(), 202)
        row = self.store.one("SELECT * FROM manual_rates")
        self.assertEqual((row["origin"], row["state"]), ("visitor", "pending"))
        self.assertEqual(json.loads(self.call(self.web, "GET", "/api/v1/manual-rates")[1])["rates"], [])
        q = json.loads(self.call(self.web, "GET", "/api/v1/compare?send=SA&receive=IN&sc=SAR&tc=INR&amount=1000")[1])
        self.assertEqual([q[k] for k in ("best", "verified", "observed", "unranked")], [None, [], [], []])
        with self.store.db() as db:
            db.execute("UPDATE manual_rates SET created_at='2020-01-01T00:00:00Z'")
        self.store.purge()
        self.assertEqual(self.store.rows("SELECT * FROM manual_rates"), [])

    def test_bad_submissions_and_limit(self):
        for bad in ({"send_amount": None}, {"rate": [1]}, {"rate": True}, {"source_url": "javascript:x"}, {"rate": "99"}, {"provider": "x"}):
            self.assertEqual(self.suggest(**bad), 400, bad)
        self.assertEqual(self.call(self.web, "POST", "/api/v1/submissions", "{}", {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual([self.suggest() for _ in range(6)], [202] * 5 + [429])

    def test_old_database_gains_the_new_columns(self):
        path = self.tmp.name + "/old.db"
        import sqlite3
        con = sqlite3.connect(path)
        con.execute("""CREATE TABLE manual_rates(id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, country TEXT NOT NULL, currency TEXT NOT NULL, to_currency TEXT NOT NULL, to_country TEXT,
          rate REAL NOT NULL, fee REAL, source_url TEXT NOT NULL, observed_at TEXT NOT NULL, expires_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', submitted_by TEXT NOT NULL, reviewed_by TEXT,
          reviewed_at TEXT, created_at TEXT NOT NULL)""")
        con.execute("INSERT INTO manual_rates(provider,country,currency,to_currency,rate,fee,source_url,observed_at,expires_at,state,submitted_by,created_at) VALUES('A','SA','SAR','INR',24,5,'https://a.example/',?,?,'approved','x',?)", (iso(), iso(now() + timedelta(hours=1)), iso()))
        con.commit()
        con.close()
        r = Store(path).public_rates()[0]
        self.assertEqual((r["fee"]["kind"], r["quotedPayout"]), ("bands", None))

    def test_forwarded_address_needs_opt_in(self):
        codes = [self.call(self.web, "GET", "/api/v1/quotes", None, {"X-Forwarded-For": f"10.0.0.{i}"})[0] for i in range(31)]
        self.assertEqual(codes[-1], 429)


RATE = {"provider": "Test Exchange", "country": "SA", "currency": "SAR", "to_currency": "INR", "to_country": "IN", "rate": "24.1", "fee": "", "source_url": "https://rates.example/", "hours": "24"}


class AdminTest(Base):
    def setUp(self):
        super().setUp()
        for role in ("viewer", "editor", "admin"):
            self.store.add_admin(role, PW, role)

    def login(self, name):
        status, _, r = self.form(self.adm, "/login", {"username": name, "password": PW})
        self.assertEqual(status, 303)
        cookie = r.getheader("Set-Cookie")
        for flag in ("HttpOnly", "SameSite=Strict", "Secure"):
            self.assertIn(flag, cookie)
        h = {"Cookie": cookie.split(";")[0]}
        return h, self.store.session(h["Cookie"].split("=", 1)[1])["csrf"]

    def test_every_page_needs_a_login(self):
        for p, _ in admin.NAV:
            self.assertIn("Password", self.call(self.adm, "GET", "/" + p)[1])
        self.assertEqual(self.form(self.adm, "/rates", RATE)[0], 401)

    def test_every_page_renders(self):
        self.sign_up()
        h, _ = self.login("admin")
        for p, title in admin.NAV:
            status, text, _ = self.call(self.adm, "GET", "/" + p, None, h)
            self.assertEqual(status, 200, p)
            self.assertIn(f"<h1>{title}</h1>", text)

    def test_password_rules_and_lockout(self):
        with self.assertRaises(ValueError):
            self.store.add_admin("x", "short", "admin")
        codes = [self.form(self.adm, "/login", {"username": "admin", "password": "wrong"})[0] for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])
        self.assertEqual(self.form(self.adm, "/login", {"username": "admin", "password": PW})[0], 429)

    def test_roles_csrf_and_rate_approval(self):
        v, vc = self.login("viewer")
        ed, ec = self.login("editor")
        ad, ac = self.login("admin")
        self.assertEqual(self.form(self.adm, "/rates", {**RATE, "csrf": vc}, v)[0], 403)
        self.assertEqual(self.form(self.adm, "/rates", RATE, ed)[0], 403, "no CSRF value")
        self.assertEqual(self.form(self.adm, "/rates", {**RATE, "csrf": ec}, {**ed, "Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.form(self.adm, "/rates", {**RATE, "csrf": ec}, ed)[0], 200)
        self.assertEqual(self.form(self.adm, "/rates/review", {"id": 1, "do": "approved", "csrf": ec}, ed)[0], 403)
        self.assertEqual(self.store.public_rates(), [])
        self.assertEqual(self.form(self.adm, "/rates/review", {"id": 1, "do": "approved", "csrf": ac}, ad)[0], 200)
        row = json.loads(self.call(self.web, "GET", "/api/v1/manual-rates")[1])["rates"][0]
        self.assertEqual((row["provider"], row["rate"], row["fee"]), ("Test Exchange", 24.1, None))
        with self.store.db() as db:
            db.execute("UPDATE manual_rates SET expires_at='2020-01-01T00:00:00Z'")
        self.assertEqual(self.store.public_rates(), [])

    def test_full_manual_quote(self):
        ad, ac = self.login("admin")
        full = {**RATE, "send_amount": "1000", "fee": "10", "recipient_gets": "23859", "payout_method": "cash_pickup", "delivery": "Minutes", "evidence": "shot-1.png"}
        self.assertEqual(self.form(self.adm, "/rates", {**full, "csrf": ac}, ad)[0], 200)
        text = self.form(self.adm, "/rates/review", {"id": 1, "do": "approved", "csrf": ac}, ad)[1]
        self.assertIn("1000 SAR gives 23859 INR", text)
        r = self.store.public_rates()[0]
        self.assertEqual((r["fee"]["samples"], r["quotedPayout"]["recipientGets"], r["payoutMethod"], r["deliveryEstimate"]), ([{"amount": 1000, "fee": 10}], 23859, "cash_pickup", "Minutes"))
        q = json.loads(self.call(self.web, "GET", "/api/v1/compare?send=SA&receive=IN&sc=SAR&tc=INR&amount=1000")[1])
        self.assertEqual((q["best"], [x["recipient_receives"] for x in q["observed"]]), (None, [23859]), "a hand-checked rate is never the best deal")
        q = json.loads(self.call(self.web, "GET", "/api/v1/compare?send=SA&receive=IN&sc=SAR&tc=INR&amount=500")[1])
        self.assertEqual((q["observed"], q["unranked"][0]["recipient_receives"]), ([], None), "a payout is only used for its own amount")
        for bad in ({"recipient_gets": "25000"}, {"fee": "1000"}, {"payout_method": "pigeon"}, {"send_amount": ""}, {"rate": "30", "recipient_gets": ""}, {"observed_at": "2020-01-01T00:00"}):
            self.assertEqual(self.form(self.adm, "/rates", {**full, **bad, "csrf": ac}, ad)[0], 400, bad)

    def test_collection_page_refresh_and_corrections(self):
        ad, ac = self.login("admin")
        v, vc = self.login("viewer")
        page = self.call(self.adm, "GET", "/monitoring", None, ad)[1]
        for text in ("with published rates", "collections failed", "Last error", "Refresh now", "Taptap Send"):
            self.assertIn(text, page)
        self.assertNotIn("Refresh now", self.call(self.adm, "GET", "/monitoring", None, v)[1])
        self.assertEqual(self.form(self.adm, "/refresh", {"csrf": vc}, v)[0], 403)
        self.assertIn("Run workflow", self.form(self.adm, "/refresh", {"csrf": ac}, ad)[1])
        sent = []
        with mock.patch.object(admin, "github_post", lambda *a: sent.append(a)), mock.patch.dict(os.environ, {"SENDRATE_GITHUB_ISSUE": "7"}):
            self.assertEqual(self.form(self.adm, "/refresh", {"csrf": ac}, ad)[0], 200)
            self.assertEqual(self.form(self.adm, "/refresh", {"csrf": ac}, ad)[0], 400, "not twice in ten minutes")
            self.assertEqual(self.form(self.adm, "/providers", {"id": "taptap-send", "website": "https://www.taptapsend.com/", "send": "", "reason": "", "csrf": ac}, ad)[0], 200)
            self.assertEqual(self.form(self.adm, "/providers", {"id": "taptap-send", "website": "https://a.example/\n/approve x", "csrf": ac}, ad)[0], 400)
        self.assertEqual(sent, [("actions/workflows/gulf-rates.yml/dispatches", {"ref": "main"}, 204),
                                ("issues/7/comments", {"body": "/provider taptap-send website=https://www.taptapsend.com/"}, 201)])

    def test_bad_manual_rates(self):
        h, c = self.login("editor")
        for bad in ({"rate": "nan"}, {"rate": "0"}, {"source_url": "http://x.example/"}, {"source_url": "javascript:alert(1)"}, {"hours": "49"}, {"country": "SAU"}, {"to_currency": "SAR"}, {"fee": "-1"}):
            self.assertEqual(self.form(self.adm, "/rates", {**RATE, **bad, "csrf": c}, h)[0], 400, bad)

    def test_output_is_escaped_and_emails_hidden(self):
        self.sign_up()
        self.store.failure("<script>", "<img src=x>")
        h, _ = self.login("viewer")
        self.assertNotIn("<script>", self.call(self.adm, "GET", "/failures", None, h)[1])
        self.assertNotIn("reader@example.org", self.call(self.adm, "GET", "/subscribers", None, h)[1])

    def test_sources_subscribers_users(self):
        h, c = self.login("admin")
        self.assertIn("/reject ajx-om", self.form(self.adm, "/sources", {"id": "ajx-om", "do": "reject", "csrf": c}, h)[1])
        self.assertEqual(self.form(self.adm, "/sources", {"id": "x\n/approve y", "do": "reject", "csrf": c}, h)[0], 400)
        sent = []
        with mock.patch.object(admin, "github_comment", sent.append):
            self.form(self.adm, "/sources", {"id": "ajx-om", "do": "reject", "csrf": c}, h)
        self.assertEqual(sent, ["/reject ajx-om"])
        self.sign_up()
        self.form(self.adm, "/subscribers", {"id": 1, "do": "premium", "csrf": c}, h)
        self.assertEqual(self.store.one("SELECT plan FROM subscribers")["plan"], "premium")
        v, _ = self.login("viewer")
        self.form(self.adm, "/users", {"name": "viewer", "do": "off", "csrf": c}, h)
        self.assertIn("Password", self.call(self.adm, "GET", "/", None, v)[1])
        self.form(self.adm, "/logout", {"csrf": c}, h)
        self.assertIn("Password", self.call(self.adm, "GET", "/", None, h)[1])
        self.assertGreater(len(self.store.rows("SELECT * FROM audit")), 4)

    def test_public_server_has_no_admin(self):
        for p in ("/login", "/rates", "/api/v1/admin", "/style.css"):
            self.assertEqual(self.call(self.web, "GET", p)[0], 404)


class FilesTest(unittest.TestCase):
    def test_no_admin_page_or_secret_on_the_site(self):
        for folder in ("web", "docs"):
            for f in Path(server.settings.ROOT, folder).rglob("*.*"):
                if f.suffix in (".html", ".js"):
                    self.assertNotRegex(f.read_text(encoding="utf-8"), r"SMTP_PASSWORD|SENDRATE_SECRET|SENDRATE_GITHUB_TOKEN|api\.admin", f.name)


if __name__ == "__main__":
    unittest.main()
