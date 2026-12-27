"""Live reference rates from Frankfurter API v2.

Rules:
- Every rate comes from the live API. There are no hardcoded or fallback rates.
- If the API fails, times out, or returns bad data, RateUnavailable is raised and
  callers show "Live rate temporarily unavailable — please retry".
"""
from __future__ import annotations

import asyncio
import html
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

import httpx

API_URL = "https://api.frankfurter.dev/v2/rates"
SOURCE_LABEL = "Frankfurter Central Bank Blend"
RATE_LABEL = "Indicative Market Rate (Reference)"
UNAVAILABLE_MSG = "Live rate temporarily unavailable — please retry"

SOURCES = ("USD", "GBP", "AUD", "CAD", "EUR", "AED")
DESTINATIONS = ("NPR", "INR")
COUNTRY = {"NPR": "Nepal", "INR": "India"}
FLAG = {"NPR": "🇳🇵", "INR": "🇮🇳"}

TIMEOUT = httpx.Timeout(12.0, connect=6.0)
TOTAL_TIMEOUT = 20.0  # hard limit per request, so a slow-drip response cannot hang a job
MAX_RESPONSE_BYTES = 1_000_000
MAX_RATE = 1_000_000  # plausibility ceiling for one unit of any supported currency
MAX_LATEST_AGE_DAYS = 14
MAX_FUTURE_DAYS = 1
MAX_HISTORY_DAYS = 366
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class RateUnavailable(Exception):
    """Raised when live rates cannot be obtained or validated."""


@dataclass(frozen=True)
class Rate:
    base: str
    quote: str
    rate: float
    date: str  # ISO date reported by the API


def _valid(x: object) -> bool:
    # Comparisons (not math.isfinite) so that huge integers cannot raise OverflowError.
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x <= MAX_RATE


def parse_api_date(value: object) -> date | None:
    """Strict YYYY-MM-DD calendar date, or None."""
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _valid_row(r: dict, base: str, quote: str, oldest: date, newest: date) -> bool:
    d = parse_api_date(r.get("date"))
    return (r.get("base") == base and r.get("quote") == quote and _valid(r.get("rate"))
            and d is not None and oldest <= d <= newest)


def _parse_rows(payload: object) -> list[dict]:
    if not isinstance(payload, list):
        raise RateUnavailable("unexpected payload")
    return [r for r in payload if isinstance(r, dict)]


async def _read_capped(client: httpx.AsyncClient, params: dict) -> bytes:
    body = bytearray()
    async with client.stream("GET", API_URL, params=params, timeout=TIMEOUT) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            body += chunk
            if len(body) > MAX_RESPONSE_BYTES:
                raise RateUnavailable("response too large")
    return bytes(body)


async def _get(client: httpx.AsyncClient, params: dict) -> list[dict]:
    try:
        body = await asyncio.wait_for(_read_capped(client, params), TOTAL_TIMEOUT)
        return _parse_rows(json.loads(body))
    except RateUnavailable:
        raise
    except Exception as exc:  # network, timeout, HTTP error, bad JSON
        raise RateUnavailable(type(exc).__name__) from exc


def _client(client: httpx.AsyncClient | None) -> tuple[httpx.AsyncClient, bool]:
    if client is not None:
        return client, False
    return httpx.AsyncClient(headers={"User-Agent": "SendRate/1.0"}), True


async def _fetch_one(
    c: httpx.AsyncClient, base: str, quote: str
) -> tuple[Rate | None, str | None]:
    """One origin->destination pair. Never raises: returns (Rate, None) or (None, reason)."""
    try:
        rows = await _get(c, {"base": base, "quotes": quote})
    except RateUnavailable as exc:
        return None, str(exc)
    today = _today()
    good = [r for r in rows if _valid_row(r, base, quote, today - timedelta(days=MAX_LATEST_AGE_DAYS),
                                          today + timedelta(days=MAX_FUTURE_DAYS))]
    if good:
        r = max(good, key=lambda row: row["date"])
        return Rate(base, quote, float(r["rate"]), r["date"]), None
    return None, f"missing or invalid rate for {base}->{quote}"


async def fetch_latest_for_base(
    base: str, quotes: Iterable[str] = DESTINATIONS, client: httpx.AsyncClient | None = None
) -> dict[str, Rate]:
    """Latest rates for one base currency against the given quotes.

    Each destination is requested and validated independently, so a missing or failed
    NPR rate never makes INR unavailable (and vice versa). Only the destinations that
    succeeded are returned; RateUnavailable is raised only if none succeeded.
    """
    base = base.upper()
    quotes = tuple(dict.fromkeys(q.upper() for q in quotes))
    c, owned = _client(client)
    try:
        results = await asyncio.gather(*(_fetch_one(c, base, q) for q in quotes))
    finally:
        if owned:
            await c.aclose()
    out: dict[str, Rate] = {}
    problems: list[str] = []
    for q, (rate, err) in zip(quotes, results):
        if rate is not None:
            out[q] = rate
        else:
            problems.append(f"{q}: {err}")
    if not out:
        raise RateUnavailable(f"missing rates for {base}: {problems}")
    return out


async def fetch_all_latest(client: httpx.AsyncClient | None = None) -> dict[str, dict[str, Rate]]:
    """All corridors: {base: {quote: Rate}}. Each origin->destination pair is independent;
    a failed pair is simply absent. Raises RateUnavailable only if every pair failed."""
    c, owned = _client(client)
    try:
        result: dict[str, dict[str, Rate]] = {}
        bases = list(SOURCES)
        fetched = await asyncio.gather(
            *(fetch_latest_for_base(base, DESTINATIONS, c) for base in bases), return_exceptions=True
        )
        for base, res in zip(bases, fetched):
            result[base] = res if isinstance(res, dict) else {}
        if not any(result.values()):
            raise RateUnavailable("no live rates available")
        return result
    finally:
        if owned:
            await c.aclose()


async def fetch_history(
    base: str, quote: str, days: int = 30, end: date | None = None, client: httpx.AsyncClient | None = None
) -> list[Rate]:
    base, quote = base.upper(), quote.upper()
    end = end or _today()
    days = max(1, min(int(days), MAX_HISTORY_DAYS))
    start = end - timedelta(days=days)
    c, owned = _client(client)
    try:
        rows = await _get(c, {"base": base, "quotes": quote, "from": start.isoformat(), "to": end.isoformat()})
    finally:
        if owned:
            await c.aclose()
    # A short lead-in is allowed: a window can start on a non-business day.
    by_date = {
        r["date"]: Rate(base, quote, float(r["rate"]), r["date"])
        for r in rows
        if _valid_row(r, base, quote, start - timedelta(days=MAX_LATEST_AGE_DAYS), end + timedelta(days=MAX_FUTURE_DAYS))
    }
    pts = list(by_date.values())
    pts.sort(key=lambda p: p.date)
    if len(pts) < 2:
        raise RateUnavailable("not enough history")
    return pts


def fmt_rate(x: float) -> str:
    s = f"{x:,.4f}".rstrip("0")
    whole, _, frac = s.partition(".")
    if len(frac) < 2:
        frac = frac.ljust(2, "0")
    return f"{whole}.{frac}"


def fmt_date(iso: str) -> str:
    """Never echoes unvalidated text: the result is placed inside Telegram HTML messages."""
    d = parse_api_date(iso)
    return d.strftime("%d %b %Y") if d else "unknown date"


def format_rates_message(dest: str, data: dict[str, dict[str, Rate]]) -> str:
    """Today's indicative rates for all 6 sources into one destination."""
    dest = dest.upper()
    lines = [f"{FLAG[dest]} <b>SendRate — {COUNTRY[dest]} ({dest})</b>", ""]
    dates = set()
    for base in SOURCES:
        r = data.get(base, {}).get(dest)
        if r is None:
            lines.append(f"1 {base} = {UNAVAILABLE_MSG}")
            continue
        dates.add(r.date)
        lines.append(f"1 {base} = <b>{fmt_rate(r.rate)}</b> {dest}")
    date_txt = ", ".join(fmt_date(d) for d in sorted(dates))
    lines += [
        "",
        f"🏷 <b>{RATE_LABEL}</b>",
        f"Source: {SOURCE_LABEL}",
        f"Rate date: {date_txt}",
        "Not a provider checkout quote — confirm the final rate and fees with your provider.",
    ]
    return "\n".join(lines)


def format_daily_summary(dest: str, data: dict[str, dict[str, Rate]], site_url: str | None = None) -> str:
    """Clean, forwardable daily summary for a channel."""
    dest = dest.upper()
    dates = sorted({data[b][dest].date for b in SOURCES if data.get(b, {}).get(dest) is not None})
    header_date = fmt_date(dates[-1]) if dates else "today"
    lines = [
        f"{FLAG[dest]} <b>{COUNTRY[dest]} daily reference rates — {header_date}</b>",
        "",
    ]
    for base in SOURCES:
        r = data.get(base, {}).get(dest)
        if r is None:
            lines.append(f"1 {base} = {UNAVAILABLE_MSG}")
            continue
        lines.append(f"1 {base} = <b>{fmt_rate(r.rate)}</b> {dest}")
    lines += [
        "",
        f"🏷 {RATE_LABEL} · Source: {SOURCE_LABEL}",
        "Indicative only — your provider's checkout rate and fees may differ.",
    ]
    if site_url and site_url.startswith("https://"):
        lines.append(f"🔗 {html.escape(site_url)}")
    lines.append("SendRate")
    return "\n".join(lines)


def should_trigger(current_rate: float, target_rate: float) -> bool:
    """An alert fires when the current indicative rate reaches or exceeds the target."""
    return _valid(current_rate) and _valid(target_rate) and current_rate >= target_rate
