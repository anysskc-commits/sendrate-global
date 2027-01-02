"""The site's public data files, as used by the server, worker and admin dashboard.

The worker downloads a fresh copy on every pass. Until the first download the copy in the repository is used.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import os
from typing import Optional

from api import settings
from api.cache import fetch_json_with_retry
from api.store import now

FILES = ("published-rates.json", "approved-sources.json", "providers.json", "coverage.json", "source-health.json", "acquisition.json")
MAX_AGE = timedelta(hours=48)


def load(name: str) -> dict:
    for folder in (settings.feed_dir(), settings.ROOT / "web" / "data"):
        try:
            return json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def refresh(opener=None) -> list[str]:
    """Download every file. Returns the names that failed; their previous copy is kept."""
    folder, failed = settings.feed_dir(), []
    folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        try:
            data = fetch_json_with_retry(settings.feed_url() + name, timeout=15.0, opener=opener)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            tmp = folder / (name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, folder / name)
        except Exception:  # noqa: BLE001 - any failure keeps the last good copy and is reported
            failed.append(name)
    return failed


def _time(v) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=now().tzinfo)
    except ValueError:
        return None


def current_rates() -> list[dict]:
    """Published rates from approved sources that are at most 48 hours old."""
    approved = load("approved-sources.json").get("approved", {})
    out = []
    for e in load("published-rates.json").get("providers", []):
        fetched, published = _time(e.get("fetchedAt")), _time(e.get("publishedAt")) if e.get("publishedAt") else None
        if not e.get("rankable") or approved.get(e.get("sourceId"), {}).get("status") != "approved" or not fetched or now() - fetched > MAX_AGE:
            continue
        if published and now() - published > MAX_AGE + timedelta(hours=24 if len(e["publishedAt"]) == 10 else 0):
            continue
        out.append(e)
    return out


def best_rate(country: str, base: str, quote: str, manual: list[dict] = ()) -> Optional[dict]:
    """Highest current published rate, with its provider and whether the fee is known."""
    rows = [e for e in current_rates() + list(manual) if e["country"] == country and e["currency"] == base and e["toCurrency"] == quote]
    return max(rows, key=lambda e: e["rate"], default=None)
