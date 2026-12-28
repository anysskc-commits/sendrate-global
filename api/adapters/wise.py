"""Wise Comparison API v4 adapter — returns both transfer services and bank quotes."""
from __future__ import annotations

import os
from typing import Dict, List, Tuple
import urllib.parse

from api.adapters.base import BaseQuoteAdapter
from api.adapters.registry import EXCLUDED_ALIASES, PROVIDER_LINKS
from api.cache import fetch_json_with_retry
from api.models import (
    CorridorRequest,
    DeliveryEstimate,
    NormalizedQuote,
    format_delivery_label,
    parse_iso_duration_minutes,
    recalculate_payout,
    utc_now_iso,
)


class WiseComparisonAdapter(BaseQuoteAdapter):
    adapter_id = "wise_comparison_v4"
    label = "Wise Comparison API v4"
    category = "provider_aggregator"
    cache_ttl_seconds = 300
    min_request_interval_seconds = 0.0
    source_url = "https://api.wise.com/v4/comparisons"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        params = urllib.parse.urlencode(
            {
                "sourceCurrency": req.source_currency,
                "targetCurrency": req.target_currency,
                "sendAmount": f"{req.send_amount:.2f}",
                "sourceCountry": req.send_country,
                "targetCountry": req.receive_country,
            }
        )
        url = f"{self.source_url}?{params}"
        headers: Dict[str, str] = {}
        # Optional server-side partner token from environment only (never hardcoded).
        token = os.environ.get("WISE_API_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = fetch_json_with_retry(url, headers=headers, timeout=10.0, opener=self.opener)
        providers = payload.get("providers") if isinstance(payload, dict) else []
        if not isinstance(providers, list):
            providers = []

        now_iso = utc_now_iso()
        out: List[NormalizedQuote] = []

        for p in providers:
            if not isinstance(p, dict):
                continue
            alias = str(p.get("alias") or "").strip().lower()
            if not alias or alias in EXCLUDED_ALIASES:
                continue
            name = str(p.get("name") or alias).strip()
            raw_quotes = p.get("quotes")
            if not isinstance(raw_quotes, list):
                continue

            # Strict country-verified filtering to prevent wrong-country leaks.
            matching = [
                q
                for q in raw_quotes
                if isinstance(q, dict)
                and _pos_float(q.get("receivedAmount"))
                and _pos_float(q.get("rate"))
                and _nonneg_float(q.get("fee"))
                and str(q.get("sourceCountry") or "").upper() == req.send_country
                and str(q.get("targetCountry") or "").upper() == req.receive_country
            ]
            if not matching:
                continue
            matching.sort(key=lambda x: float(x["receivedAmount"]), reverse=True)
            best = matching[0]

            rate = float(best["rate"])
            fee = float(best["fee"])
            recv = round(float(best["receivedAmount"]), 2)
            recalc = recalculate_payout(req.send_amount, fee, rate)
            is_bank = str(p.get("type") or "").lower() == "bank"
            inst_type = "bank" if is_bank else "money_transfer"
            data_type = "bank_transfer_quote" if is_bank else "live_provider_quote"

            dur = (best.get("deliveryEstimation") or {}).get("duration") or {}
            iso_min = dur.get("min") if isinstance(dur, dict) else None
            iso_max = dur.get("max") if isinstance(dur, dict) else None
            min_m = parse_iso_duration_minutes(iso_min)
            max_m = parse_iso_duration_minutes(iso_max)
            delivery = DeliveryEstimate(
                label=format_delivery_label(min_m, max_m),
                minMinutes=min_m,
                maxMinutes=max_m,
                isoDuration=iso_min,
            )

            collected = str(best.get("dateCollected") or now_iso)
            notes = (
                "Customer bank wire quote collected via Wise Comparison API v4. "
                "Intermediary/correspondent bank fees may vary by account tier."
                if is_bank
                else "Country-verified transfer quote collected via Wise Comparison API v4."
            )

            out.append(
                NormalizedQuote(
                    id=f"wise_v4:{alias}",
                    alias=alias,
                    name=name,
                    institutionType=inst_type,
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
                    recipientGets=recv,
                    recalculatedRecipientGets=recalc,
                    payoutMethod="provider_quoted",
                    deliveryEstimate=delivery,
                    paymentMethod=req.payment_method,
                    dataType=data_type,
                    freshness="live",
                    source=self.label,
                    sourceUrl=self.source_url,
                    officialUrl=PROVIDER_LINKS.get(alias, ""),
                    retrievedAt=now_iso,
                    quoteTimestamp=collected,
                    notes=notes,
                    logos=p.get("logos") if isinstance(p.get("logos"), dict) else None,
                )
            )

        detail = (
            f"Returned {len(out)} country-verified quote(s) "
            f"({sum(1 for x in out if x.institutionType == 'money_transfer')} transfer, "
            f"{sum(1 for x in out if x.institutionType == 'bank')} bank)."
            if out
            else f"No country-verified quotes for {req.send_country}->{req.receive_country}."
        )
        return out, [], detail


def _pos_float(v: object) -> bool:
    try:
        return float(v) > 0  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def _nonneg_float(v: object) -> bool:
    try:
        return float(v) >= 0  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
