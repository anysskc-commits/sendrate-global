"""SQLite storage for SendRate alerts (no paid database needed)."""
from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    username TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    base TEXT NOT NULL,
    quote TEXT NOT NULL,
    target REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',   -- active | triggered | blocked | deleted
    created_at TEXT NOT NULL,
    triggered_at TEXT,
    triggered_rate REAL,
    delivery_attempts INTEGER NOT NULL DEFAULT 0,  -- failed (transient) delivery attempts
    last_delivery_error TEXT,
    last_delivery_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_user ON alerts(user_id);
CREATE TABLE IF NOT EXISTS job_log (
    name TEXT PRIMARY KEY,
    last_run_date TEXT NOT NULL
);
"""

MAX_ACTIVE_ALERTS_PER_USER = 20
CLOSED_ALERT_RETENTION_DAYS = 90    # triggered / blocked alerts (stats need 30)
INACTIVE_USER_RETENTION_DAYS = 365  # user records that have no alerts left

log = logging.getLogger("sendrate.db")


class AlertLimitError(Exception):
    """The user already has the maximum number of active alerts."""


def _restrict(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError as exc:
        log.warning("could not restrict permissions on the database: %s", type(exc).__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            file = Path(path)
            if not file.parent.exists():
                file.parent.mkdir(parents=True, mode=0o700)
            # Create the file owner-only before SQLite opens it; tighten older databases too.
            os.close(os.open(file, os.O_CREAT | os.O_RDWR, 0o600))
            _restrict(file, 0o600)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA secure_delete = ON")  # overwrite deleted rows on disk
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """Adds delivery-tracking columns to databases created before they existed."""
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(alerts)").fetchall()}
        for name, ddl in (
            ("delivery_attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("last_delivery_error", "TEXT"),
            ("last_delivery_at", "TEXT"),
        ):
            if name not in cols:
                self.conn.execute(f"ALTER TABLE alerts ADD COLUMN {name} {ddl}")

    def close(self) -> None:
        self.conn.close()

    # ---------- users ----------
    def touch_user(self, user_id: int, chat_id: int, username: str | None, now: datetime | None = None) -> None:
        ts = _iso(now or utcnow())
        self.conn.execute(
            """INSERT INTO users (user_id, chat_id, username, first_seen, last_seen) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET chat_id=excluded.chat_id, username=excluded.username,
               last_seen=excluded.last_seen""",
            (user_id, chat_id, username, ts, ts),
        )
        self.conn.commit()

    # ---------- alerts ----------
    def count_active(self, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM alerts WHERE user_id=? AND status='active'", (user_id,)
        ).fetchone()
        return int(row["n"])

    def add_alert(self, user_id: int, chat_id: int, base: str, quote: str, target: float,
                  now: datetime | None = None) -> int | None:
        """Returns new alert id, or None if the user already has an identical active alert.
        The duplicate check, the per-user limit and the insert run in one write transaction."""
        with self.conn:  # commits on success, rolls back on any error
            self.conn.execute("BEGIN IMMEDIATE")
            return self._insert_alert(user_id, chat_id, base, quote, target, now)

    def _insert_alert(self, user_id: int, chat_id: int, base: str, quote: str, target: float,
                      now: datetime | None) -> int | None:
        dup = self.conn.execute(
            "SELECT id FROM alerts WHERE user_id=? AND base=? AND quote=? AND target=? AND status='active'",
            (user_id, base, quote, target),
        ).fetchone()
        if dup:
            return None
        if self.count_active(user_id) >= MAX_ACTIVE_ALERTS_PER_USER:
            raise AlertLimitError
        cur = self.conn.execute(
            "INSERT INTO alerts (user_id, chat_id, base, quote, target, status, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (user_id, chat_id, base, quote, target, _iso(now or utcnow())),
        )
        return int(cur.lastrowid)

    def list_alerts(self, user_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM alerts WHERE user_id=? AND status IN ('active','triggered') ORDER BY status DESC, id",
            (user_id,),
        ).fetchall()

    def active_alerts(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM alerts WHERE status='active' ORDER BY id").fetchall()

    def mark_triggered(self, alert_id: int, rate: float, now: datetime | None = None) -> bool:
        """Marks an active alert as triggered. Returns False if it was not active (already handled)."""
        cur = self.conn.execute(
            "UPDATE alerts SET status='triggered', triggered_at=?, triggered_rate=? WHERE id=? AND status='active'",
            (_iso(now or utcnow()), rate, alert_id),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def record_delivery_failure(self, alert_id: int, error: str, now: datetime | None = None) -> None:
        """Transient delivery failure: the alert stays active so the next check retries it."""
        self.conn.execute(
            """UPDATE alerts SET delivery_attempts=delivery_attempts+1, last_delivery_error=?, last_delivery_at=?
               WHERE id=? AND status='active'""",
            (str(error)[:300], _iso(now or utcnow()), alert_id),
        )
        self.conn.commit()

    def mark_blocked(self, alert_id: int, rate: float, now: datetime | None = None) -> bool:
        """The user blocked the bot (Forbidden): close the alert as 'blocked' so it is not retried forever."""
        cur = self.conn.execute(
            """UPDATE alerts SET status='blocked', triggered_at=?, triggered_rate=?, last_delivery_error='Forbidden: bot blocked by user'
               WHERE id=? AND status='active'""",
            (_iso(now or utcnow()), rate, alert_id),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def delete_user_data(self, user_id: int) -> dict:
        """Permanently deletes every alert and the user record for one Telegram user (/deletedata).
        Other users' data is never touched."""
        with self.conn:  # both deletions happen, or neither does
            alerts = self.conn.execute("DELETE FROM alerts WHERE user_id=?", (user_id,)).rowcount
            users = self.conn.execute("DELETE FROM users WHERE user_id=?", (user_id,)).rowcount
        return {"alerts": int(alerts), "users": int(users)}

    def delete_alert(self, alert_id: int, user_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM alerts WHERE id=? AND user_id=? AND status IN ('active','triggered')",
            (alert_id, user_id),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def is_active(self, alert_id: int) -> bool:
        return self.conn.execute("SELECT 1 FROM alerts WHERE id=? AND status='active'", (alert_id,)).fetchone() is not None

    # ---------- retention ----------
    def purge_expired(self, now: datetime | None = None) -> dict:
        now = now or utcnow()
        closed = _iso(now - timedelta(days=CLOSED_ALERT_RETENTION_DAYS))
        idle = _iso(now - timedelta(days=INACTIVE_USER_RETENTION_DAYS))
        with self.conn:
            alerts = self.conn.execute(
                """DELETE FROM alerts WHERE status='deleted'
                   OR (status IN ('triggered','blocked') AND triggered_at < ?)""",
                (closed,),
            ).rowcount
            users = self.conn.execute(
                "DELETE FROM users WHERE last_seen < ? AND user_id NOT IN (SELECT user_id FROM alerts)",
                (idle,),
            ).rowcount
        return {"alerts": int(alerts), "users": int(users)}

    # ---------- stats ----------
    def stats(self, now: datetime | None = None) -> dict:
        now = now or utcnow()
        cutoff = _iso(now - timedelta(days=30))
        total_users = self.conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        # Genuinely active alert users: distinct users with >=1 alert that is still active,
        # or that triggered within the last 30 days. Deleted alerts never count.
        active_users = self.conn.execute(
            """SELECT COUNT(DISTINCT user_id) AS n FROM alerts
               WHERE status='active' OR (status='triggered' AND triggered_at >= ?)""",
            (cutoff,),
        ).fetchone()["n"]
        by_country = {}
        for quote in ("NPR", "INR"):
            row = self.conn.execute(
                """SELECT
                     SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active,
                     SUM(CASE WHEN status='triggered' THEN 1 ELSE 0 END) AS triggered,
                     COUNT(DISTINCT CASE WHEN status='active' OR (status='triggered' AND triggered_at >= ?)
                                         THEN user_id END) AS active_users
                   FROM alerts WHERE quote=? AND status IN ('active','triggered')""",
                (cutoff, quote),
            ).fetchone()
            by_country[quote] = {
                "active": int(row["active"] or 0),
                "triggered": int(row["triggered"] or 0),
                "active_users": int(row["active_users"] or 0),
            }
        return {"total_users": int(total_users), "active_alert_users": int(active_users), "by_country": by_country}

    # ---------- job log (avoid duplicate daily posts after restarts) ----------
    def get_job_date(self, name: str) -> str | None:
        row = self.conn.execute("SELECT last_run_date FROM job_log WHERE name=?", (name,)).fetchone()
        return row["last_run_date"] if row else None

    def set_job_date(self, name: str, day: str) -> None:
        self.conn.execute(
            "INSERT INTO job_log (name, last_run_date) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET last_run_date=excluded.last_run_date",
            (name, day),
        )
        self.conn.commit()
