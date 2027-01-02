"""Settings for the server, worker and admin dashboard. Everything comes from environment variables."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = "https://anysskc-commits.github.io/sendrate-global/"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def db_path() -> str:
    return _env("SENDRATE_DB", str(ROOT / "data-private" / "sendrate-api.db"))


def feed_dir() -> Path:
    """Where the worker keeps its latest copy of the site's public data files."""
    return Path(_env("SENDRATE_FEED_DIR") or Path(db_path()).parent / "feeds")


def feed_url() -> str:
    return _env("SENDRATE_FEED_URL", PAGES + "data/").rstrip("/") + "/"


def site_url() -> str:
    return _env("SENDRATE_SITE_URL", PAGES).rstrip("/") + "/"


def public_url() -> str:
    """Public https address of this API. Links in emails are built from it."""
    return _env("SENDRATE_PUBLIC_URL").rstrip("/")


def secret() -> bytes:
    return _env("SENDRATE_SECRET").encode()


def smtp() -> dict:
    return {
        "host": _env("SMTP_HOST"), "port": int(_env("SMTP_PORT", "587")), "user": _env("SMTP_USER"),
        "password": os.environ.get("SMTP_PASSWORD", ""), "from": _env("SMTP_FROM"),
    }


def github() -> dict:
    return {
        "token": _env("SENDRATE_GITHUB_TOKEN"), "repo": _env("SENDRATE_GITHUB_REPO", "anysskc-commits/sendrate-global"),
        "issue": _env("SENDRATE_GITHUB_ISSUE"),
    }


def email_ready() -> bool:
    s = smtp()
    return bool(s["host"] and s["from"] and len(secret()) >= 32 and public_url().startswith(("https://", "http://127.0.0.1", "http://localhost")))


def client_address(handler) -> str:
    """Visitor address. X-Forwarded-For is only believed when a trusted proxy is declared."""
    if _env("SENDRATE_TRUST_PROXY") == "1":
        last = handler.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
        if last:
            return last[:64]
    return handler.client_address[0]
