"""Normalized quote and source-status data models for SendRate Global."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional


VALID_DATA_TYPES = {
    "live_provider_quote",
    "bank_transfer_quote",
    "official_bank_published_rate",
    "cached_quote",
    "indicative_market_reference",
    "unavailable",
}

VALID_INSTITUTION_TYPES = {"money_transfer", "bank", "central_bank"}
VALID_FRESHNESS = {"live", "cached", "official_published", "indicative", "unavailable"}


MAX_RANKED_AGE_HOURS = 48


def is_outdated(collected_at: Optional[str]) -> bool:
    """True when a price was collected too long ago to rank above a current one."""
    try:
        when = datetime.fromisoformat(str(collected_at).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - when).total_seconds() > MAX_RANKED_AGE_HOURS * 3600
    except (TypeError, ValueError):
        return False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_duration_minutes(iso_duration: Optional[str]) -> Optional[float]:
    """Parse an ISO-8601 duration like PT8H22M16S or PT30M into minutes."""
    if not iso_duration or not isinstance(iso_duration, str):
        return None
    m = re.match(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?$", iso_duration.strip())
    if not m:
        return None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    secs = float(m.group(4) or 0.0)
    if days == 0 and hours == 0 and mins == 0 and secs == 0.0 and "0" not in iso_duration:
        return None
    return round(days * 1440 + hours * 60 + mins + secs / 60.0, 2)


def format_delivery_label(min_minutes: Optional[float], max_minutes: Optional[float] = None) -> str:
    if min_minutes is None:
        return "Not disclosed"
    val = min_minutes
    if val < 1:
        return "Under 1 min"
    if val < 60:
        return f"{round(val)} min"
    if val < 2880:
        return f"{round(val / 60)} h"
    return f"{round(val / 1440)} days"


def recalculate_payout(send_amount: float, transfer_fee: float, exchange_rate: float) -> float:
    """Consistent net-send payout calculation: max(0, send_amount - transfer_fee) * exchange_rate."""
    net = max(0.0, float(send_amount) - max(0.0, float(transfer_fee)))
    return round(net * float(exchange_rate), 2)



def _method_key(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = re.sub(r"([a-z])([A-Z])", r"\1_\2", value.strip())
    return re.sub(r"[\s-]+", "_", value.lower())


_PAYOUTS = {
    "bank_deposit": "bank_deposit", "bank_transfer": "bank_deposit", "bank_account": "bank_deposit",
    "bank_wire": "bank_deposit", "wire_transfer": "bank_deposit", "account_deposit": "bank_deposit",
    "cash_pickup": "cash_pickup", "cash_collection": "cash_pickup", "will_call": "cash_pickup",
    "mobile_wallet": "mobile_wallet", "mobile_money": "mobile_wallet", "e_wallet": "mobile_wallet",
    "ewallet": "mobile_wallet", "digital_wallet": "mobile_wallet", "wallet": "mobile_wallet",
    "home_delivery": "home_delivery", "door_delivery": "home_delivery", "cash_delivery": "home_delivery",
    "card": "card", "debit_card": "card", "credit_card": "card", "card_deposit": "card",
    "card_payout": "card", "other": "other",
}

def extract_quote_methods(quote: Dict[str, Any]) -> Dict[str, Any]:
    """Preserve only payout and payment metadata actually supplied with a quote."""
    upstream = {}
    methods = []
    for key in ("payOutMethod", "payoutMethod", "payOutMethods", "payoutMethods", "deliveryMethod", "deliveryMethods"):
        if key in quote:
            value = quote[key]
            if isinstance(value, str) and len(value) <= 80:
                upstream[key] = value
            elif isinstance(value, list):
                upstream[key] = [v for v in value if isinstance(v, str) and len(v) <= 80][:10]
            else:
                upstream[key] = None
            val = upstream[key]
            for item in (val if isinstance(val, list) else [val]):
                method = _PAYOUTS.get(_method_key(item))
                if method and method not in methods:
                    methods.append(method)
    payment = None
    allowed = {"bank", "bank_transfer", "bank_account", "debit_card", "credit_card", "card", "balance",
               "cash", "mobile_wallet", "apple_pay", "google_pay"}
    for key in ("payInMethod", "paymentMethod"):
        if key in quote:
            value = quote[key]
            upstream[key] = value if isinstance(value, str) and len(value) <= 80 else None
            normalized = _method_key(value)
            if payment is None and normalized in allowed:
                payment = "bank" if normalized in ("bank_transfer", "bank_account") else normalized
    return {
        "payoutMethod": methods[0] if methods else None,
        "payoutMethods": methods,
        "paymentMethod": payment,
        "upstreamMethodFields": upstream,
    }


@dataclass
class CorridorRequest:
    send_country: str
    receive_country: str
    source_currency: str
    target_currency: str
    send_amount: float
    payment_method: str = "bank"

    def normalized(self) -> "CorridorRequest":
        return CorridorRequest(
            send_country=self.send_country.strip().upper()[:2],
            receive_country=self.receive_country.strip().upper()[:2],
            source_currency=self.source_currency.strip().upper()[:3],
            target_currency=self.target_currency.strip().upper()[:3],
            send_amount=round(float(self.send_amount), 2),
            payment_method=(self.payment_method or "bank").strip().lower()[:32],
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sendCountry": self.send_country,
            "receiveCountry": self.receive_country,
            "sourceCurrency": self.source_currency,
            "targetCurrency": self.target_currency,
            "sendAmount": self.send_amount,
            "paymentMethod": self.payment_method,
        }


@dataclass
class DeliveryEstimate:
    label: str = "Not disclosed"
    minMinutes: Optional[float] = None
    maxMinutes: Optional[float] = None
    isoDuration: Optional[str] = None


@dataclass
class NormalizedQuote:
    id: str
    alias: str
    name: str
    institutionType: str  # money_transfer | bank | central_bank
    corridor: Dict[str, str]
    sendAmount: float
    exchangeRate: float
    transferFee: float
    feeCurrency: str
    recipientGets: float
    recalculatedRecipientGets: float
    payoutMethod: Optional[str]  # canonical recipient payout method, or None if undisclosed
    deliveryEstimate: DeliveryEstimate
    paymentMethod: Optional[str]
    dataType: str
    freshness: str
    source: str
    sourceUrl: str
    officialUrl: str
    retrievedAt: str
    quoteTimestamp: Optional[str]
    notes: str = ""
    logos: Optional[Dict[str, Any]] = None
    payoutMethods: List[str] = field(default_factory=list)
    upstreamMethodFields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class SourceStatus:
    adapterId: str
    label: str
    category: str  # provider_aggregator | direct_provider | official_central_bank | market_reference
    status: str  # ok | cached | empty | error | rate_limited | partner_key_required
    quoteCount: int
    retrievedAt: str
    cacheTtlSeconds: int
    latencyMs: int
    detail: str
    sourceUrl: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class UnavailableEntry:
    alias: str
    name: str
    institutionType: str  # money_transfer | bank
    reason: str
    officialUrl: str
    corridorEligible: bool = True
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AdapterResult:
    adapter_id: str
    quotes: List[NormalizedQuote] = field(default_factory=list)
    reference_rates: List[NormalizedQuote] = field(default_factory=list)
    status: Optional[SourceStatus] = None
