"""Remitly direct public calculator API v3 adapter (server-side only, rate-limited)."""
from __future__ import annotations

from typing import Dict, List, Tuple
import urllib.parse

from api.adapters.base import BaseQuoteAdapter
from api.adapters.registry import PROVIDER_LINKS
from api.cache import fetch_json_with_retry
from api.models import (
    CorridorRequest,
    DeliveryEstimate,
    NormalizedQuote,
    extract_quote_methods,
    recalculate_payout,
    utc_now_iso,
)

# ISO-2 to ISO-3 mapping for Remitly conduit codes (e.g. USA:USD-IND:INR).
ISO2_TO_ISO3: Dict[str, str] = {
    "US": "USA",
    "GB": "GBR",
    "CA": "CAN",
    "AU": "AUS",
    "NZ": "NZL",
    "DE": "DEU",
    "FR": "FRA",
    "ES": "ESP",
    "IT": "ITA",
    "NL": "NLD",
    "IE": "IRL",
    "SG": "SGP",
    "AE": "ARE",
    "IN": "IND",
    "NP": "NPL",
    "PH": "PHL",
    "MX": "MEX",
    "PK": "PAK",
    "BD": "BGD",
    "LK": "LKA",
    "TH": "THA",
    "VN": "VNM",
    "ID": "IDN",
    "MY": "MYS",
}


class RemitlyDirectAdapter(BaseQuoteAdapter):
    adapter_id = "remitly_calculator_v3"
    label = "Remitly Calculator API v3"
    category = "direct_provider"
    cache_ttl_seconds = 600
    min_request_interval_seconds = 20.0
    source_url = "https://api.remitly.io/v3/calculator/estimate"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        src3 = ISO2_TO_ISO3.get(req.send_country)
        dst3 = ISO2_TO_ISO3.get(req.receive_country)
        if not src3 or not dst3 or src3 == dst3:
            return [], [], f"Corridor {req.send_country}->{req.receive_country} not mapped for Remitly conduit."

        conduit = f"{src3}:{req.source_currency}-{dst3}:{req.target_currency}"
        params = urllib.parse.urlencode(
            {
                "conduit": conduit,
                "anchor": "SEND",
                "amount": f"{req.send_amount:.2f}",
                "purpose": "OTHER",
                "customer_segment": "UNRECOGNIZED",
                "strict_promo": "false",
            }
        )
        url = f"{self.source_url}?{params}"
        payload = fetch_json_with_retry(url, timeout=8.0, max_retries=0, opener=self.opener)
        est = payload.get("estimate") if isinstance(payload, dict) else None
        if not isinstance(est, dict):
            return [], [], f"No estimate returned for conduit {conduit}."

        ex = est.get("exchange_rate") or {}
        base_rate_raw = ex.get("base_rate")
        try:
            rate = float(base_rate_raw)
        except (TypeError, ValueError):
            return [], [], f"Invalid exchange rate in Remitly response for {conduit}."
        if rate <= 0:
            return [], [], f"Non-positive exchange rate for {conduit}."

        fee_obj = est.get("fee") or {}
        try:
            fee = float(fee_obj.get("total_fee_amount"))
        except (TypeError, ValueError):
            return [], [], f"Remitly did not state its fee for {conduit}."
        if not 0 <= fee < req.send_amount:
            return [], [], f"Invalid fee in Remitly response for {conduit}."

        # Remitly base_rate applies to the send amount; fee is charged in addition or deducted depending on method.
        # For consistent same-send-amount comparison across providers, recalculate net payout explicitly.
        recalc = recalculate_payout(req.send_amount, fee, rate)
        recv_raw = est.get("receive_amount")
        try:
            stated_recv = round(float(recv_raw), 2) if recv_raw is not None else recalc
        except (TypeError, ValueError):
            stated_recv = recalc

        now_iso = utc_now_iso()
        quote = NormalizedQuote(
            id="remitly_v3:remitly",
            alias="remitly",
            name="Remitly",
            institutionType="money_transfer",
            corridor={
                "sendCountry": req.send_country,
                "receiveCountry": req.receive_country,
                "sourceCurrency": req.source_currency,
                "targetCurrency": req.target_currency,
            },
            sendAmount=req.send_amount,
            exchangeRate=round(rate, 6),
            transferFee=round(fee, 2),
            feeCurrency=req.source_currency,
            recipientGets=stated_recv if stated_recv > 0 else recalc,
            recalculatedRecipientGets=recalc,
            payoutMethod=extract_quote_methods(est)["payoutMethod"],
            payoutMethods=extract_quote_methods(est)["payoutMethods"],
            upstreamMethodFields=extract_quote_methods(est)["upstreamMethodFields"],
            deliveryEstimate=DeliveryEstimate(label="Not disclosed"),
            paymentMethod=extract_quote_methods(est)["paymentMethod"],
            dataType="live_provider_quote",
            freshness="live",
            source=self.label,
            sourceUrl=self.source_url,
            officialUrl=PROVIDER_LINKS["remitly"],
            retrievedAt=now_iso,
            quoteTimestamp=now_iso,
            notes="Direct standard (non-promotional) quote from Remitly public calculator API v3.",
        )
        return [quote], [], f"Returned direct live quote for conduit {conduit}."
