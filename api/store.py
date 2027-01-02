"""SQLite storage for email alerts, manual rates, administrators, the audit log and usage counts."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Iterator, Optional

from api.plans import PLANS, alert_limit

ROLES = ("viewer", "editor", "admin")
SESSION_HOURS = 12
PENDING_DAYS = 3
TRIGGERED_DAYS = 90
LOG_DAYS = 90
SCHEMA = """
CREATE TABLE IF NOT EXISTS subscribers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, plan TEXT NOT NULL DEFAULT 'free',
  created_at TEXT NOT NULL, mail_day TEXT, mail_count INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, subscriber_id INTEGER NOT NULL REFERENCES subscribers(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('reference','provider')), send_country TEXT, base TEXT NOT NULL, quote TEXT NOT NULL,
  target REAL NOT NULL CHECK(target > 0), direction TEXT NOT NULL CHECK(direction IN ('above','below')),
  state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','active','triggered')),
  created_at TEXT NOT NULL, triggered_at TEXT, triggered_rate REAL, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT);
CREATE INDEX IF NOT EXISTS alerts_state ON alerts(state);
CREATE TABLE IF NOT EXISTS admins(
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL, hash BLOB NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('viewer','editor','admin')), disabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, admin_id INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE, csrf TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, who TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS manual_rates(
  id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, country TEXT NOT NULL, currency TEXT NOT NULL,
  to_currency TEXT NOT NULL, to_country TEXT, rate REAL NOT NULL CHECK(rate > 0), fee REAL, source_url TEXT NOT NULL,
  observed_at TEXT NOT NULL, expires_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','rejected')),
  submitted_by TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage(day TEXT NOT NULL, route TEXT NOT NULL, hits INTEGER NOT NULL, PRIMARY KEY(day, route));
CREATE TABLE IF NOT EXISTS failures(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, area TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS state(name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


# Added after the first release, so an existing database gains them on start.
RATE_COLUMNS = {"send_amount": "REAL", "recipient_gets": "REAL", "payout_method": "TEXT", "delivery": "TEXT", "evidence": "TEXT", "origin": "TEXT NOT NULL DEFAULT 'admin'"}
SUBMISSION_DAYS = 14


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: Optional[datetime] = None) -> str:
    return (t or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024)


class Store:
    def __init__(self, path: str) -> None:
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            have = {r["name"] for r in db.execute("PRAGMA table_info(manual_rates)")}
            for name, kind in RATE_COLUMNS.items():
                if name not in have:
                    db.execute(f"ALTER TABLE manual_rates ADD COLUMN {name} {kind}")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    @contextmanager
    def db(self) -> Iterator[sqlite3.Connection]:
        """One short transaction. Writers wait for each other for up to 10 seconds."""
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA secure_delete=ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    def rows(self, sql: str, *args) -> list[sqlite3.Row]:
        with self.db() as db:
            return db.execute(sql, args).fetchall()

    def one(self, sql: str, *args) -> Optional[sqlite3.Row]:
        found = self.rows(sql, *args)
        return found[0] if found else None

    # ---- email alerts ----
    def request_alert(self, email: str, kind: str, base: str, quote: str, target: float, direction: str, send_country: Optional[str]) -> tuple:
        """Save an unconfirmed alert. Returns (subscriber id, alert id or None when at the plan limit)."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO subscribers(email, created_at) VALUES(?,?)", (email, iso()))
            sub = db.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone()
            open_count = db.execute("SELECT COUNT(*) FROM alerts WHERE subscriber_id=? AND state='active'", (sub["id"],)).fetchone()[0]
            if open_count >= alert_limit(sub["plan"]):
                return sub["id"], None
            cur = db.execute(
                "INSERT INTO alerts(subscriber_id,kind,send_country,base,quote,target,direction,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (sub["id"], kind, send_country, base, quote, target, direction, iso()))
            return sub["id"], cur.lastrowid

    def may_mail(self, subscriber_id: int, limit: int = 3) -> bool:
        """At most a few confirmation emails per address per day, so the form cannot be used to flood someone."""
        day = iso()[:10]
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT mail_day, mail_count FROM subscribers WHERE id=?", (subscriber_id,)).fetchone()
            used = r["mail_count"] if r and r["mail_day"] == day else 0
            if not r or used >= limit:
                return False
            db.execute("UPDATE subscribers SET mail_day=?, mail_count=? WHERE id=?", (day, used + 1, subscriber_id))
            return True

    def confirm_alert(self, alert_id: int) -> str:
        """'ok', 'gone' or 'limit'."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            a = db.execute("SELECT a.*, s.plan FROM alerts a JOIN subscribers s ON s.id=a.subscriber_id WHERE a.id=?", (alert_id,)).fetchone()
            if not a:
                return "gone"
            if a["state"] != "pending":
                return "ok"
            n = db.execute("SELECT COUNT(*) FROM alerts WHERE subscriber_id=? AND state='active'", (a["subscriber_id"],)).fetchone()[0]
            if n >= alert_limit(a["plan"]):
                return "limit"
            db.execute("UPDATE alerts SET state='active' WHERE id=?", (alert_id,))
            return "ok"

    def alerts_of(self, subscriber_id: int) -> list[sqlite3.Row]:
        return self.rows("SELECT * FROM alerts WHERE subscriber_id=? AND state!='pending' ORDER BY id", subscriber_id)

    def active_alerts(self) -> list[sqlite3.Row]:
        return self.rows("SELECT a.*, s.email FROM alerts a JOIN subscribers s ON s.id=a.subscriber_id WHERE a.state='active' ORDER BY a.id")

    def delete_alert(self, subscriber_id: int, alert_id: int) -> bool:
        with self.db() as db:
            return db.execute("DELETE FROM alerts WHERE id=? AND subscriber_id=?", (alert_id, subscriber_id)).rowcount == 1

    def delete_subscriber(self, subscriber_id: int) -> bool:
        with self.db() as db:
            return db.execute("DELETE FROM subscribers WHERE id=?", (subscriber_id,)).rowcount == 1

    def mark_triggered(self, alert_id: int, rate: float) -> None:
        with self.db() as db:
            db.execute("UPDATE alerts SET state='triggered', triggered_at=?, triggered_rate=?, attempts=attempts+1, last_error=NULL WHERE id=? AND state='active'", (iso(), rate, alert_id))

    def mark_failed(self, alert_id: int, error: str) -> None:
        with self.db() as db:
            db.execute("UPDATE alerts SET attempts=attempts+1, last_error=? WHERE id=?", (error[:200], alert_id))

    def set_plan(self, subscriber_id: int, plan: str) -> bool:
        if plan not in PLANS:
            return False
        with self.db() as db:
            return db.execute("UPDATE subscribers SET plan=? WHERE id=?", (plan, subscriber_id)).rowcount == 1

    def purge(self) -> None:
        """Delete what is no longer needed. Runs with every worker pass."""
        with self.db() as db:
            db.execute("DELETE FROM alerts WHERE state='pending' AND created_at<?", (iso(now() - timedelta(days=PENDING_DAYS)),))
            db.execute("DELETE FROM alerts WHERE state='triggered' AND triggered_at<?", (iso(now() - timedelta(days=TRIGGERED_DAYS)),))
            db.execute("DELETE FROM subscribers WHERE created_at<? AND id NOT IN (SELECT subscriber_id FROM alerts)", (iso(now() - timedelta(days=PENDING_DAYS)),))
            db.execute("DELETE FROM sessions WHERE expires_at<?", (iso(),))
            db.execute("DELETE FROM manual_rates WHERE origin='visitor' AND state!='approved' AND created_at<?", (iso(now() - timedelta(days=SUBMISSION_DAYS)),))
            db.execute("DELETE FROM failures WHERE at<?", (iso(now() - timedelta(days=LOG_DAYS)),))
            db.execute("DELETE FROM usage WHERE day<?", (iso(now() - timedelta(days=400))[:10],))

    # ---- administrators ----
    def add_admin(self, username: str, password: str, role: str) -> None:
        if role not in ROLES:
            raise ValueError("Unknown role.")
        if len(password) < 12 or len(password) > 200:
            raise ValueError("The password needs 12 to 200 characters.")
        salt = secrets.token_bytes(16)
        with self.db() as db:
            db.execute("""INSERT INTO admins(username,salt,hash,role,created_at) VALUES(?,?,?,?,?)
              ON CONFLICT(username) DO UPDATE SET salt=excluded.salt, hash=excluded.hash, role=excluded.role, disabled=0""",
                       (username, salt, _hash_password(password, salt), role, iso()))
            db.execute("DELETE FROM sessions WHERE admin_id=(SELECT id FROM admins WHERE username=?)", (username,))

    def set_admin_disabled(self, username: str, disabled: bool) -> bool:
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE admin_id=(SELECT id FROM admins WHERE username=?)", (username,))
            return db.execute("UPDATE admins SET disabled=? WHERE username=?", (int(disabled), username)).rowcount == 1

    def login(self, username: str, password: str) -> Optional[str]:
        """Session token, or None. Takes the same time whether or not the name exists."""
        a = self.one("SELECT * FROM admins WHERE username=? AND disabled=0", username)
        good = hmac.compare_digest(_hash_password(password[:200], a["salt"] if a else b"0" * 16), a["hash"] if a else b"0" * 64)
        if not (a and good):
            return None
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), a["id"], secrets.token_urlsafe(24), iso(now() + timedelta(hours=SESSION_HOURS))))
        return token

    def session(self, token: str) -> Optional[sqlite3.Row]:
        return self.one("""SELECT s.csrf, a.username, a.role FROM sessions s JOIN admins a ON a.id=s.admin_id
            WHERE s.token_hash=? AND s.expires_at>? AND a.disabled=0""", hashlib.sha256(token.encode()).hexdigest(), iso())

    def logout(self, token: str) -> None:
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))

    def audit(self, who: str, action: str, detail: str) -> None:
        with self.db() as db:
            db.execute("INSERT INTO audit(at,who,action,detail) VALUES(?,?,?,?)", (iso(), who, action, detail[:500]))

    # ---- manual rates ----
    def submit_rate(self, who: str, r: dict, origin: str = "admin") -> int:
        row = {**dict.fromkeys(RATE_COLUMNS), **r, "who": who, "created": iso(), "origin": origin}
        with self.db() as db:
            return db.execute("""INSERT INTO manual_rates(provider,country,currency,to_currency,to_country,rate,fee,source_url,observed_at,expires_at,submitted_by,created_at,
                send_amount,recipient_gets,payout_method,delivery,evidence,origin)
              VALUES(:provider,:country,:currency,:to_currency,:to_country,:rate,:fee,:source_url,:observed_at,:expires_at,:who,:created,
                :send_amount,:recipient_gets,:payout_method,:delivery,:evidence,:origin)""", row).lastrowid

    def waiting_submissions(self) -> int:
        return self.one("SELECT COUNT(*) n FROM manual_rates WHERE origin='visitor' AND state='pending'")["n"]

    def approved_rates(self) -> list[sqlite3.Row]:
        return self.rows("SELECT * FROM manual_rates WHERE state='approved' AND expires_at>? ORDER BY id", iso())

    def review_rate(self, who: str, rate_id: int, state: str) -> bool:
        with self.db() as db:
            return db.execute("UPDATE manual_rates SET state=?, reviewed_by=?, reviewed_at=? WHERE id=? AND state!=?", (state, who, iso(), rate_id, state)).rowcount == 1

    def public_rates(self) -> list[dict]:
        """Approved manual rates that have not expired, in the same shape as data/published-rates.json."""
        return [{
            "id": f"manual-{r['id']}", "sourceId": f"manual-{r['id']}", "provider": r["provider"], "country": r["country"], "currency": r["currency"],
            "toCurrency": r["to_currency"], **({"toCountry": r["to_country"]} if r["to_country"] else {}), "rateType": "Checked by hand",
            "sourceUrl": r["source_url"], "rate": r["rate"], "referenceRate": None, "publishedAt": None, "fetchedAt": r["observed_at"],
            "expiresAt": r["expires_at"], "status": "ok", "rankable": True, "acquisition": "manual_submission",
            "payoutMethod": r["payout_method"], "deliveryEstimate": r["delivery"],
            "quotedPayout": None if r["recipient_gets"] is None else {"amount": r["send_amount"], "recipientGets": r["recipient_gets"]},
            # A fee seen for one amount is only used for that amount.
            "fee": None if r["fee"] is None else {"currency": r["currency"], "sourceUrl": r["source_url"], "fetchedAt": r["observed_at"], **(
                {"kind": "bands", "bands": [{"min": 0, "max": None, "fixed": r["fee"], "percent": 0}]} if r["send_amount"] is None
                else {"kind": "samples", "samples": [{"amount": r["send_amount"], "fee": r["fee"]}]})},
        } for r in self.approved_rates()]

    # ---- counters, failures, state ----
    def count(self, route: str) -> None:
        with self.db() as db:
            db.execute("INSERT INTO usage VALUES(?,?,1) ON CONFLICT(day,route) DO UPDATE SET hits=hits+1", (iso()[:10], route))

    def failure(self, area: str, detail: str) -> None:
        with self.db() as db:
            db.execute("INSERT INTO failures(at,area,detail) VALUES(?,?,?)", (iso(), area, detail[:300]))

    def get_state(self, name: str) -> Optional[str]:
        r = self.one("SELECT value FROM state WHERE name=?", name)
        return r["value"] if r else None

    def set_state(self, name: str, value: str) -> None:
        with self.db() as db:
            db.execute("INSERT INTO state VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, value))
