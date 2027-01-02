"""Rates typed in by people: administrators on the dashboard and visitors through the API.

Both go to the same review queue. Nothing is public until an administrator approves it, and even then
it is an observed rate next to the other published rates, never a candidate for the best deal.
"""
from __future__ import annotations

from datetime import timedelta
import json
import re
import urllib.parse

from api import feeds, settings
from api.store import Store, iso, now
from scripts import quote_model as Q

MAX_RATE_HOURS = 48
MAX_WAITING = 500        # visitor submissions waiting for review
LABELS = {"payout_does_not_match": "The amount received does not fit the rate and fee.", "fee_exceeds_amount": "The fee is larger than the amount sent.",
          "outside_reference_range": "The rate is more than 5% away from the market rate."}


def reference(base: str, quote: str):
    """Market rate from the latest collected file, or None."""
    d = feeds.load("published-rates.json")
    r = (d.get("marketReference") or {}).get("rates") or {}
    nrb = ((d.get("nrbRates") or {}).get(base) or {}).get("rate") if quote == "NPR" else None
    return nrb or (r[quote] / r[base] if r.get(base) and r.get(quote) else None)


def parse_rate(f: dict) -> dict:
    """Validate a typed-in rate. Raises ValueError with a message for the form."""
    def text(name):
        return str(f.get(name) if f.get(name) is not None else "").strip()

    def code(name, size, label, optional=False):
        v = text(name).upper()
        if optional and not v:
            return None
        if not re.fullmatch(rf"[A-Z]{{{size}}}", v):
            raise ValueError(f"{label} needs {size} letters.")
        return v

    def number(name, label, optional=True):
        if optional and not text(name):
            return None
        try:
            v = float(text(name).replace(",", ""))
        except ValueError:
            raise ValueError(f"{label} must be a number.") from None
        if not 0 <= v < 1e9:
            raise ValueError(f"{label} is out of range.")
        return v

    provider, url = " ".join(text("provider").split()), text("source_url")
    if not 2 <= len(provider) <= 80:
        raise ValueError("Enter the provider's name.")
    parts = urllib.parse.urlparse(url)
    if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname or parts.username or len(url) > 500 or re.search(r"[\s<>\"']", url):
        raise ValueError("Enter the https address of the page that shows this rate.")
    try:
        hours = int(text("hours"))
    except ValueError:
        hours = 0
    if not 1 <= hours <= MAX_RATE_HOURS:
        raise ValueError(f"A manual rate can be shown for 1 to {MAX_RATE_HOURS} hours.")
    seen = now()
    if text("observed_at"):
        seen = Q.parse_time(text("observed_at"))
        if not seen or seen > now() + timedelta(minutes=10) or now() - seen > timedelta(hours=24):
            raise ValueError("The time you saw the rate must be within the last 24 hours (UTC).")
    method = text("payout_method") or None
    if method and method not in Q.PAYOUTS:
        raise ValueError("Choose a payout method from the list.")
    r = {"provider": provider, "country": code("country", 2, "Sending country"), "currency": code("currency", 3, "Sending currency"),
         "to_currency": code("to_currency", 3, "Receiving currency"), "to_country": code("to_country", 2, "Receiving country", True),
         "rate": number("rate", "Rate", False), "fee": number("fee", "Fee"), "send_amount": number("send_amount", "Amount sent"),
         "recipient_gets": number("recipient_gets", "Amount received"), "payout_method": method, "delivery": text("delivery")[:80] or None,
         "evidence": text("evidence")[:200] or None, "source_url": url, "observed_at": iso(seen), "expires_at": iso(seen + timedelta(hours=hours))}
    if r["rate"] <= 0 or r["currency"] == r["to_currency"]:
        raise ValueError("Enter a rate above zero between two different currencies.")
    if r["recipient_gets"] is not None and r["send_amount"] is None:
        raise ValueError("Enter the amount sent as well as the amount received.")
    bad = Q.problems(as_quote(r), reference=reference(r["currency"], r["to_currency"]))
    if bad:
        raise ValueError(LABELS.get(bad[0], "This rate did not pass the checks: " + bad[0].replace("_", " ").replace(":", " ") + "."))
    return r


def as_quote(r) -> dict:
    """A manual_rates row in the standard quote shape."""
    state = {"approved": "verified", "rejected": "rejected"}.get(dict(r).get("state"), "pending")
    return Q.quote(provider=r["provider"], send_country=r["country"], receive_country=r["to_country"], send_currency=r["currency"], receive_currency=r["to_currency"],
                   send_amount=r["send_amount"], exchange_rate=r["rate"], transfer_fee=r["fee"], recipient_receives=r["recipient_gets"],
                   payout_basis="quoted" if r["recipient_gets"] is not None else None, payout_method=r["payout_method"], delivery_estimate=r["delivery"],
                   source_method="user_submission" if dict(r).get("origin") == "visitor" else "manual_entry", source_url=r["source_url"],
                   captured_at=r["observed_at"], expires_at=r["expires_at"], verification_status=state, status="ok" if state == "verified" else "unavailable")


def submit(h, store: Store, limiter) -> None:
    """POST /api/v1/submissions. No account, no personal data, nothing published."""
    if h.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
        h.close_connection = True
        return h._send_json(415, {"error": "Send JSON."})
    try:
        size = int(h.headers.get("Content-Length", "0"))
        if not 0 < size <= 4096:
            raise ValueError
    except ValueError:
        h.close_connection = True
        return h._send_json(400, {"error": "The request body is missing or too large."})
    try:
        d = json.loads(h.rfile.read(size).decode("utf-8"))
        if not isinstance(d, dict) or any(isinstance(v, (dict, list, bool)) for v in d.values()):
            raise ValueError("Send a JSON object with plain values.")
        r = parse_rate({**d, "hours": "24", "evidence": None})
        if r["send_amount"] is None:
            raise ValueError("Enter the amount you were quoted for.")
    except UnicodeDecodeError:
        return h._send_json(400, {"error": "The request could not be read."})
    except json.JSONDecodeError:
        return h._send_json(400, {"error": "The request could not be read."})
    except ValueError as exc:
        return h._send_json(400, {"error": str(exc)})
    if not limiter.allow(settings.client_address(h)):
        return h._send_json(429, {"error": "Too many submissions. Try again in an hour."})
    if store.waiting_submissions() >= MAX_WAITING:
        return h._send_json(503, {"error": "The review queue is full. Please try again later."})
    store.submit_rate("visitor", r, origin="visitor")
    h._send_json(202, {"message": "Thank you. A person checks it against the provider's page before it can appear.", "verification_status": "pending"})
