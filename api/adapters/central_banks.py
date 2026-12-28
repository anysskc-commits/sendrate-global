"""Official central-bank published rate adapters (distinct from customer transfer quotes)."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

from api.adapters.base import BaseQuoteAdapter
from api.cache import fetch_json_with_retry, fetch_url_with_retry
from api.models import (
    CorridorRequest,
    DeliveryEstimate,
    NormalizedQuote,
    recalculate_payout,
    utc_now_iso,
)

BOC_SUPPORTED = {
    "AUD", "BRL", "CNY", "EUR", "HKD", "INR", "IDR", "JPY", "MXN",
    "NZD", "NOK", "PEN", "SAR", "SGD", "ZAR", "KRW", "SEK", "CHF",
    "TWD", "TRY", "GBP", "USD", "CAD",
}


class BankOfCanadaAdapter(BaseQuoteAdapter):
    """Official Bank of Canada daily published FX rates (Valet API)."""

    adapter_id = "bank_of_canada_valet"
    label = "Bank of Canada (Official Daily FX)"
    category = "official_central_bank"
    cache_ttl_seconds = 3600
    min_request_interval_seconds = 0.0
    source_url = "https://www.bankofcanada.ca/valet/observations"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        sc = req.source_currency
        tc = req.target_currency
        if sc == tc or sc not in BOC_SUPPORTED or tc not in BOC_SUPPORTED:
            return [], [], f"Pair {sc}/{tc} not published by Bank of Canada daily FX series."

        series: List[str] = []
        if sc != "CAD":
            series.append(f"FX{sc}CAD")
        if tc != "CAD":
            series.append(f"FX{tc}CAD")

        url = f"{self.source_url}/{','.join(series)}/json?recent=1"
        payload = fetch_json_with_retry(url, timeout=8.0, opener=self.opener)
        obs_list = payload.get("observations") if isinstance(payload, dict) else []
        if not obs_list or not isinstance(obs_list[-1], dict):
            return [], [], "No observations returned by Bank of Canada Valet API."

        obs = obs_list[-1]
        pub_date = str(obs.get("d") or "")
        src_in_cad = 1.0 if sc == "CAD" else _extract_boc_val(obs, f"FX{sc}CAD")
        dst_in_cad = 1.0 if tc == "CAD" else _extract_boc_val(obs, f"FX{tc}CAD")
        if not src_in_cad or not dst_in_cad:
            return [], [], f"Missing Bank of Canada observation for {sc}/{tc}."

        rate = round(src_in_cad / dst_in_cad, 6)
        payout = recalculate_payout(req.send_amount, 0.0, rate)
        now_iso = utc_now_iso()
        is_cross = sc != "CAD" and tc != "CAD"
        ref = NormalizedQuote(
            id=f"boc:{sc}_{tc}",
            alias="bank-of-canada",
            name="Bank of Canada (Official Published Rate)",
            institutionType="central_bank",
            corridor={
                "sendCountry": req.send_country,
                "receiveCountry": req.receive_country,
                "sourceCurrency": sc,
                "targetCurrency": tc,
            },
            sendAmount=req.send_amount,
            exchangeRate=rate,
            transferFee=0.0,
            feeCurrency=sc,
            recipientGets=payout,
            recalculatedRecipientGets=payout,
            payoutMethod="official_rate_reference",
            deliveryEstimate=DeliveryEstimate(label="Official benchmark"),
            paymentMethod="benchmark",
            dataType="official_bank_published_rate",
            freshness="official_published",
            source=self.label,
            sourceUrl=url,
            officialUrl="https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/",
            retrievedAt=now_iso,
            quoteTimestamp=pub_date or now_iso,
            notes=(
                f"Official Bank of Canada business-day rate ({pub_date}), "
                + ("computed via CAD cross-rate. " if is_cross else "published directly. ")
                + "Not a customer transfer quote; commercial banks add spread and wire fees."
            ),
        )
        return [], [ref], f"Official Bank of Canada daily rate ({pub_date})."


class EcbReferenceAdapter(BaseQuoteAdapter):
    """Official European Central Bank daily reference rates (XML feed)."""

    adapter_id = "ecb_eurofxref"
    label = "European Central Bank (Official Daily FX)"
    category = "official_central_bank"
    cache_ttl_seconds = 3600
    min_request_interval_seconds = 0.0
    source_url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        sc = req.source_currency
        tc = req.target_currency
        if sc == tc:
            return [], [], "Same currency pair."

        _, body = fetch_url_with_retry(self.source_url, timeout=8.0, opener=self.opener)
        root = ET.fromstring(body)
        rates: Dict[str, float] = {"EUR": 1.0}
        pub_date = ""
        for elem in root.iter():
            tag = elem.tag.rsplit("}", 1)[-1]
            if tag == "Cube":
                if "time" in elem.attrib:
                    pub_date = elem.attrib["time"]
                elif "currency" in elem.attrib and "rate" in elem.attrib:
                    try:
                        rates[elem.attrib["currency"].upper()] = float(elem.attrib["rate"])
                    except ValueError:
                        pass

        if sc not in rates or tc not in rates:
            return [], [], f"Pair {sc}/{tc} not included in ECB daily XML."

        rate = round(rates[tc] / rates[sc], 6)
        payout = recalculate_payout(req.send_amount, 0.0, rate)
        now_iso = utc_now_iso()
        ref = NormalizedQuote(
            id=f"ecb:{sc}_{tc}",
            alias="ecb",
            name="European Central Bank (Official Published Rate)",
            institutionType="central_bank",
            corridor={
                "sendCountry": req.send_country,
                "receiveCountry": req.receive_country,
                "sourceCurrency": sc,
                "targetCurrency": tc,
            },
            sendAmount=req.send_amount,
            exchangeRate=rate,
            transferFee=0.0,
            feeCurrency=sc,
            recipientGets=payout,
            recalculatedRecipientGets=payout,
            payoutMethod="official_rate_reference",
            deliveryEstimate=DeliveryEstimate(label="Official benchmark"),
            paymentMethod="benchmark",
            dataType="official_bank_published_rate",
            freshness="official_published",
            source=self.label,
            sourceUrl=self.source_url,
            officialUrl="https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/",
            retrievedAt=now_iso,
            quoteTimestamp=pub_date or now_iso,
            notes=(
                f"Official ECB reference rate ({pub_date}). "
                "Not a customer transfer quote; commercial banks add spread and fees."
            ),
        )
        return [], [ref], f"Official ECB daily reference rate ({pub_date})."


class NrbOfficialAdapter(BaseQuoteAdapter):
    """Official Nepal Rastra Bank published forex rates for NPR corridors."""

    adapter_id = "nrb_official_forex"
    label = "Nepal Rastra Bank (Official Published Forex)"
    category = "official_central_bank"
    cache_ttl_seconds = 3600
    min_request_interval_seconds = 0.0
    source_url = "https://www.nrb.org.np/api/forex/v1/rates"

    def fetch_live(self, req: CorridorRequest) -> Tuple[List[NormalizedQuote], List[NormalizedQuote], str]:
        sc = req.source_currency
        tc = req.target_currency
        if "NPR" not in (sc, tc) or sc == tc:
            return [], [], "NRB forex applies only to NPR corridors."

        url = f"{self.source_url}?page=1&per_page=1"
        payload = fetch_json_with_retry(url, timeout=8.0, max_retries=1, opener=self.opener)
        items = ((payload.get("data") or {}).get("payload") or []) if isinstance(payload, dict) else []
        if not items:
            return [], [], "NRB API returned no forex payload."

        latest = items[0]
        pub_date = str(latest.get("date") or "")
        rates_list = latest.get("rates") or []
        other = sc if tc == "NPR" else tc
        matched = None
        for r in rates_list:
            iso3 = str(((r.get("currency") or {}).get("iso3")) or "").upper()
            if iso3 == other:
                matched = r
                break
        if not matched:
            return [], [], f"Currency {other} not found in NRB official sheet."

        unit = float((matched.get("currency") or {}).get("unit") or 1.0)
        buy = float(matched.get("buy") or 0.0) / unit
        sell = float(matched.get("sell") or 0.0) / unit
        if tc == "NPR" and buy > 0:
            rate = round(buy, 6)
            side = "buying"
        elif sc == "NPR" and sell > 0:
            rate = round(1.0 / sell, 6)
            side = "selling"
        else:
            return [], [], f"Invalid NRB buy/sell values for {other}."

        payout = recalculate_payout(req.send_amount, 0.0, rate)
        now_iso = utc_now_iso()
        ref = NormalizedQuote(
            id=f"nrb:{sc}_{tc}",
            alias="nrb",
            name="Nepal Rastra Bank (Official Published Rate)",
            institutionType="central_bank",
            corridor={
                "sendCountry": req.send_country,
                "receiveCountry": req.receive_country,
                "sourceCurrency": sc,
                "targetCurrency": tc,
            },
            sendAmount=req.send_amount,
            exchangeRate=rate,
            transferFee=0.0,
            feeCurrency=sc,
            recipientGets=payout,
            recalculatedRecipientGets=payout,
            payoutMethod="official_rate_reference",
            deliveryEstimate=DeliveryEstimate(label="Official benchmark"),
            paymentMethod="benchmark",
            dataType="official_bank_published_rate",
            freshness="official_published",
            source=self.label,
            sourceUrl=url,
            officialUrl="https://www.nrb.org.np/forex/",
            retrievedAt=now_iso,
            quoteTimestamp=pub_date or now_iso,
            notes=f"Official NRB {side} rate ({pub_date}). Published benchmark, not a customer transfer quote.",
        )
        return [], [ref], f"Official NRB {side} rate ({pub_date})."


def _extract_boc_val(obs: Dict[str, object], key: str) -> Optional[float]:
    cell = obs.get(key)
    if not isinstance(cell, dict):
        return None
    try:
        v = float(cell.get("v"))  # type: ignore[arg-type]
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None
