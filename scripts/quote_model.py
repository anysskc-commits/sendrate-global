"""The one quote shape every source is turned into, with its validation and ranking rules. Standard library only.

Four categories, never mixed:
  verified_quote     a provider quote for an exact amount, from an authorised source
  observed_rate      a rate read from a provider's public page, with its page and time
  estimated_rate     worked out from pricing information, with the assumption stated
  market_reference   an independent benchmark, never an offer

Only verified quotes that pass every check can be the best deal.
"""
import datetime as dt
import math
import re

UTC = dt.timezone.utc
CATEGORIES = ("verified_quote", "observed_rate", "estimated_rate", "market_reference")
METHODS = ("public_api", "comparison_api", "public_page", "third_party_api", "manual_entry", "user_submission", "reference_feed")
PAYOUTS = ("bank_deposit", "cash_pickup", "mobile_wallet", "home_delivery", "card", "other")
MAX_AGE_HOURS = 48       # older than this is never ranked
STALE_HOURS = 12
MAX_DEVIATION = 0.05     # from the reference rate
MAX_MOVE = 0.03          # from the provider's previous rate, after removing the market's own move
PAYOUT_TOLERANCE = 0.005  # quoted payout against (amount - fee) * rate

FIELDS = ("provider", "send_country", "receive_country", "send_currency", "receive_currency", "send_amount", "exchange_rate",
          "transfer_fee", "recipient_receives", "payout_basis", "payout_method", "delivery_estimate", "quote_type", "source_method",
          "source_url", "captured_at", "expires_at", "verification_status", "status")


def parse_time(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def quote(**kw):
    """A quote with every field present. Anything not supplied stays None: unknown is never zero."""
    bad = set(kw) - set(FIELDS)
    if bad:
        raise TypeError(f"unknown quote fields: {sorted(bad)}")
    q = dict.fromkeys(FIELDS)
    q.update(quote_type="observed_rate", verification_status="pending", status="unavailable")
    q.update(kw)
    return q


def from_published(e, amount=None, fee=None):
    """A row of published-rates.json. Its payout is only worked out when the provider publishes the fee for that amount."""
    net = amount - fee if amount is not None and fee is not None else None
    manual, via = e.get("acquisition") == "manual_submission", e.get("via")
    return quote(
        provider=e["provider"], send_country=e["country"], receive_country=e.get("toCountry"), send_currency=e["currency"],
        receive_currency=e["toCurrency"], send_amount=amount, exchange_rate=e.get("rate"), transfer_fee=fee,
        recipient_receives=round(max(0.0, net) * e["rate"], 2) if net is not None and e.get("rate") else None,
        payout_basis="calculated_from_published_fee" if net is not None else None,
        payout_method=e.get("payoutMethod"), delivery_estimate=e.get("deliveryEstimate"), quote_type="observed_rate",
        source_method="manual_entry" if manual else "third_party_api" if via else "public_page", source_url=e.get("sourceUrl"),
        captured_at=e.get("fetchedAt"), expires_at=e.get("expiresAt"), verification_status="verified",
        status="stale" if e.get("status") == "stale" else "ok" if e.get("rankable") else "unavailable")


def problems(q, now=None, reference=None, previous=None, previous_reference=None):
    """Everything wrong with a quote, as short codes. An empty list means it is usable."""
    now, out = now or dt.datetime.now(UTC), []
    for k in ("provider", "send_country", "send_currency", "receive_currency", "exchange_rate", "source_url", "captured_at"):
        if q.get(k) in (None, ""):
            out.append("missing:" + k)
    if q.get("quote_type") not in CATEGORIES:
        out.append("unknown_category")
    if q.get("source_method") not in METHODS:
        out.append("unknown_source_method")
    for k, size in (("send_country", 2), ("receive_country", 2), ("send_currency", 3), ("receive_currency", 3)):
        if q.get(k) and not re.fullmatch(rf"[A-Z]{{{size}}}", str(q[k])):
            out.append("invalid:" + k)
    if q.get("send_currency") and q["send_currency"] == q.get("receive_currency"):
        out.append("same_currency")
    for k in ("send_amount", "exchange_rate", "recipient_receives"):
        if q.get(k) is not None and not (_num(q[k]) and q[k] > 0):
            out.append("invalid:" + k)
    fee, amount, rate, gets = (q.get(k) for k in ("transfer_fee", "send_amount", "exchange_rate", "recipient_receives"))
    if fee is not None and not (_num(fee) and fee >= 0):
        out.append("invalid:transfer_fee")
    elif fee is not None and _num(amount) and fee >= amount:
        out.append("fee_exceeds_amount")
    if q.get("payout_method") is not None and q["payout_method"] not in PAYOUTS:
        out.append("unsupported_payout_method")
    if not str(q.get("source_url") or "https://").startswith("https://"):
        out.append("invalid:source_url")
    if q.get("verification_status") not in ("verified", "pending", "rejected"):
        out.append("invalid:verification_status")
    # The amount and the rate must explain the payout, with the fee taken from the amount or paid on top of it.
    if not any(p.startswith(("invalid", "fee_")) for p in out) and None not in (amount, rate, gets):
        low, high = max(0.0, amount - (fee or 0)) * rate, amount * rate
        if not low * (1 - PAYOUT_TOLERANCE) <= gets <= high * (1 + PAYOUT_TOLERANCE):
            out.append("payout_does_not_match")
    if _num(rate) and rate > 0:
        if reference and abs(rate / reference - 1) > MAX_DEVIATION:
            out.append("outside_reference_range")
        if previous:
            market = reference / previous_reference if reference and previous_reference else 1
            if abs(rate / previous / market - 1) > MAX_MOVE:
                out.append("implausible_move")
    captured, expires = parse_time(q.get("captured_at")), parse_time(q.get("expires_at")) if q.get("expires_at") else None
    if q.get("captured_at") and not captured:
        out.append("invalid:captured_at")
    if captured and captured - now > dt.timedelta(minutes=10):
        out.append("captured_in_future")
    if captured and now - captured > dt.timedelta(hours=MAX_AGE_HOURS):
        out.append("too_old")
    if q.get("expires_at") and not expires:
        out.append("invalid:expires_at")
    if expires and expires <= now:
        out.append("expired")
    return out


def can_be_best(q, now=None, **kw):
    """Only a checked, current provider quote with a real payout can be the best deal."""
    return (q.get("quote_type") == "verified_quote" and q.get("verification_status") == "verified" and q.get("status") == "ok"
            and q.get("source_method") != "user_submission" and _num(q.get("recipient_receives")) and q.get("transfer_fee") is not None
            and not problems(q, now, **kw))


def dedupe(quotes):
    """One quote per provider, route, amount and payout method: the best category first, then the newest."""
    best = {}
    for q in quotes:
        key = (re.sub(r"[^a-z0-9]", "", q["provider"].lower()), q["send_country"], q["receive_country"], q["send_currency"],
               q["receive_currency"], q["send_amount"], q["payout_method"])
        rank = (-CATEGORIES.index(q["quote_type"]), q["verification_status"] == "verified", str(q["captured_at"]))
        if key not in best or rank > best[key][0]:
            best[key] = (rank, q)
    return [q for _, q in best.values()]


def rank(quotes, now=None):
    """{'best', 'verified', 'observed', 'estimated', 'unranked'}. Each group is ordered by what the recipient gets."""
    out = {"best": None, "verified": [], "observed": [], "estimated": [], "unranked": []}
    for q in dedupe(quotes):
        if can_be_best(q, now):
            out["verified"].append(q)
        elif q["verification_status"] == "verified" and q["status"] == "ok" and q["recipient_receives"] and not problems(q, now) \
                and q["quote_type"] in ("observed_rate", "estimated_rate"):
            out["observed" if q["quote_type"] == "observed_rate" else "estimated"].append(q)
        else:
            out["unranked"].append(q)
    for k in ("verified", "observed", "estimated"):
        out[k].sort(key=lambda q: (-q["recipient_receives"], q["provider"]))
    out["best"] = out["verified"][0] if out["verified"] else None
    return out
