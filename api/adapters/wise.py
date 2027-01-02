"""Wise Comparison API v4 adapter — returns both transfer services and bank quotes."""
from __future__ import annotations

import os
from typing import Dict, List, Tuple
import urllib.parse

from api.adapters.base import BaseQuoteAdapter
from api.adapters.registry import EXCLUDED_ALIASES, PROVIDER_LINKS
from api.cache import fetch_json_with_retry
from api.models import (
    is_outdated,
    CorridorRequest,
    DeliveryEstimate,
    NormalizedQuote,
    extract_quote_methods,
    format_delivery_label,
    parse_iso_duration_minutes,
    recalculate_payout,
    utc_now_iso,
)


XOOM_SEND_COUNTRIES = {"US", "CA", "GB", "DE", "FR", "ES", "IT", "NL", "IE", "BE", "AT", "PT"}
OFX_SEND_COUNTRIES = {"US", "GB", "CA", "AU", "NZ", "SG", "HK", "DE", "FR", "ES", "IT", "NL", "IE"}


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

            is_bank = str(p.get("type") or "").lower() == "bank"

            # Strict country-verified filtering to prevent wrong-country leaks.
            # Never allow a non-empty mismatched sourceCountry or targetCountry.
            def _country_ok(q: dict) -> bool:
                sc_raw = q.get("sourceCountry")
                tc_raw = q.get("targetCountry")
                sc_val = str(sc_raw).strip().upper() if isinstance(sc_raw, str) and sc_raw.strip() else None
                tc_val = str(tc_raw).strip().upper() if isinstance(tc_raw, str) and tc_raw.strip() else None
                if sc_raw is not None and not isinstance(sc_raw, str):
                    return False
                if tc_raw is not None and not isinstance(tc_raw, str):
                    return False
                if sc_val == req.send_country and tc_val == req.receive_country:
                    return True
                if is_bank and sc_val == req.send_country and tc_val is None:
                    return True
                if alias == "xoom" and sc_val is None and tc_val == req.receive_country and req.send_country in XOOM_SEND_COUNTRIES:
                    return True
                if alias == "ofx" and sc_val is None and tc_val is None and req.send_country in OFX_SEND_COUNTRIES:
                    return True
                return False

            matching = [
                q
                for q in raw_quotes
                if isinstance(q, dict)
                and _pos_float(q.get("receivedAmount"))
                and _pos_float(q.get("rate"))
                and _nonneg_float(q.get("fee"))
                and _country_ok(q)
            ]
            if not matching:
                continue
            matching.sort(key=lambda x: (is_outdated(x.get("dateCollected")), -float(x["receivedAmount"])))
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

            collected = best.get("dateCollected") if isinstance(best.get("dateCollected"), str) and best.get("dateCollected") else None
            notes = (
                "Bank quote collected via Wise Comparison API v4. "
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
                    payoutMethod=extract_quote_methods(best)["payoutMethod"],
                    payoutMethods=extract_quote_methods(best)["payoutMethods"],
                    upstreamMethodFields=extract_quote_methods(best)["upstreamMethodFields"],
                    deliveryEstimate=delivery,
                    paymentMethod=extract_quote_methods(best)["paymentMethod"],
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
