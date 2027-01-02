"""Every kind of price SendRate holds for one route and amount, in the standard quote shape, checked and ranked."""
from __future__ import annotations

from api import feeds
from api.rate_entry import as_quote
from api.store import iso
from scripts import quote_model as Q


def from_live(q: dict, country: str, to_country: str) -> dict:
    c = q["corridor"]
    return Q.quote(provider=q["name"], send_country=country, receive_country=to_country, send_currency=c["sourceCurrency"], receive_currency=c["targetCurrency"],
                   send_amount=q["sendAmount"], exchange_rate=q["exchangeRate"], transfer_fee=q["transferFee"], recipient_receives=q["recipientGets"], payout_basis="quoted",
                   payout_method=q["payoutMethod"] or "bank_deposit", delivery_estimate=q["deliveryEstimate"]["label"], quote_type="verified_quote",
                   source_method="comparison_api" if q["id"].startswith("wise_v4:") else "public_api", source_url=q["sourceUrl"],
                   captured_at=q["quoteTimestamp"] or q["retrievedAt"], verification_status="verified", status="ok")


def fee_at(fee, amount):
    """Mirrors feeFor() in web/published-data.js. None means the provider publishes no fee for this amount."""
    if not isinstance(fee, dict):
        return None
    if fee.get("kind") == "bands":
        for b in fee.get("bands") or []:
            if amount >= b["min"] and (b.get("max") is None or amount <= b["max"]):
                return round((b["fixed"] + amount * (b.get("percent") or 0) / 100) * (1 + (fee.get("vatPercent") or 0) / 100), 2)
    if fee.get("kind") == "samples":
        return next((s["fee"] for s in fee.get("samples") or [] if s["amount"] == amount), None)
    return None


def compare(live: dict, store) -> dict:
    """`live` is QuoteEngine.compare()'s answer. Returns the best verified quote and each category on its own."""
    c = live["corridor"]
    want = (c["sendCountry"], c["sourceCurrency"], c["targetCurrency"])
    here = lambda cc, cur, to, dest: (cc, cur, to) == want and dest in (None, c["receiveCountry"])  # noqa: E731
    quotes = [from_live(q, c["sendCountry"], c["receiveCountry"]) for q in live["quotes"]]
    quotes += [Q.from_published(e, c["sendAmount"], fee_at(e.get("fee"), c["sendAmount"])) for e in feeds.current_rates()
               if here(e["country"], e["currency"], e["toCurrency"], e.get("toCountry"))]
    for r in store.approved_rates() if store else []:
        if here(r["country"], r["currency"], r["to_currency"], r["to_country"]):
            q = as_quote(r)
            if q["send_amount"] != c["sendAmount"]:       # a hand-checked payout is only true for its own amount
                q.update(send_amount=c["sendAmount"], recipient_receives=None, transfer_fee=None, payout_basis=None)
            quotes.append(q)
    out = Q.rank(quotes)
    refs = [{"label": r["name"], "exchange_rate": r["exchangeRate"], "source_url": r["sourceUrl"], "captured_at": r["retrievedAt"], "quote_type": "market_reference"} for r in live["referenceRates"]]
    return {"generatedAt": iso(), "corridor": c, "note": "Only verified provider quotes compete for best. Observed rates have a payout only where the provider publishes its fee. A reference is never an offer.",
            **out, "references": refs}
