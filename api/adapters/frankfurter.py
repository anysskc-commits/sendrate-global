"""Frankfurter API v2 adapter — indicative central-bank blend reference rate."""
from __future__ import annotations

from typing import List, Tuple
import urllib.parse

from api.adapters.base import BaseQuoteAdapter
from api.cache import fetch_json_with_retry
from api.models import (
    CorridorRequest,
    DeliveryEstimate,
    NormalizedQuote,
    recalculate_payout,
    utc_now_iso,
)


class FrankfurterReferenceAdapter(BaseQuoteAdapter):
    adapter_id = "frankfurter_v2"
    label = "Frankfurter API v2 (Indicative Market Reference)"
    category = "market_reference"
    cache_ttl_seconds = 3600
    min_request_interval_seconds = 0.0
    source_url = "https://api.frankfurter.dev/v2/rates"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        if req.source_currency == req.target_currency:
            return [], [], "Same currency pair."

        params = urllib.parse.urlencode({"base": req.source_currency, "quotes": req.target_currency})
        url = f"{self.source_url}?{params}"
        payload = fetch_json_with_retry(url, timeout=8.0, opener=self.opener)
        if not isinstance(payload, list) or not payload:
            return [], [], f"No reference rate returned for {req.source_currency}/{req.target_currency}."

        row = payload[0]
        try:
            rate = float(row.get("rate"))
        except (TypeError, ValueError):
            return [], [], "Invalid rate returned by Frankfurter."
        if rate <= 0:
            return [], [], "Non-positive rate returned by Frankfurter."

        pub_date = str(row.get("date") or "")
        payout = recalculate_payout(req.send_amount, 0.0, rate)
        now_iso = utc_now_iso()
        ref = NormalizedQuote(
            id=f"frankfurter:{req.source_currency}_{req.target_currency}",
            alias="frankfurter",
            name="Frankfurter Central-Bank Blend",
            institutionType="central_bank",
            corridor={
                "sendCountry": req.send_country,
                "receiveCountry": req.receive_country,
                "sourceCurrency": req.source_currency,
                "targetCurrency": req.target_currency,
            },
            sendAmount=req.send_amount,
            exchangeRate=round(rate, 6),
            transferFee=0.0,
            feeCurrency=req.source_currency,
            recipientGets=payout,
            recalculatedRecipientGets=payout,
            payoutMethod="official_rate_reference",
            deliveryEstimate=DeliveryEstimate(label="Indicative reference"),
            paymentMethod="benchmark",
            dataType="indicative_market_reference",
            freshness="indicative",
            source=self.label,
            sourceUrl=self.source_url,
            officialUrl="https://frankfurter.dev/",
            retrievedAt=now_iso,
            quoteTimestamp=pub_date or now_iso,
            notes=f"Indicative central-bank blend reference rate ({pub_date}). Not a customer transfer quote.",
        )
        return [], [ref], f"Indicative reference rate ({pub_date})."
