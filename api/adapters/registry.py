"""Official provider/bank metadata and honest unavailable-source registry."""
from __future__ import annotations

from typing import Dict, List, Set

from api.models import UnavailableEntry

# Instarem is excluded because individual remittance operations close Jan 31, 2027.
EXCLUDED_ALIASES: Set[str] = {"instarem"}

PROVIDER_LINKS: Dict[str, str] = {
    "wise": "https://wise.com/",
    "remitly": "https://www.remitly.com/",
    "world-remit": "https://www.worldremit.com/",
    "western-union": "https://www.westernunion.com/",
    "xoom": "https://www.xoom.com/",
    "skrill": "https://www.skrill.com/",
    "ofx": "https://www.ofx.com/",
    "paypal": "https://www.paypal.com/",
    "moneygram": "https://www.moneygram.com/",
    "xe": "https://www.xe.com/",
    "ria": "https://www.riamoneytransfer.com/",
    "taptap-send": "https://www.taptapsend.com/",
    "chase": "https://www.chase.com/personal/banking/wire-transfers",
    "wells-fargo": "https://www.wellsfargo.com/international-remittances/",
    "bank-of-america": "https://www.bankofamerica.com/foreign-exchange/wire-transfer/",
    "citibank": "https://www.citi.com/",
    "barclays": "https://www.barclays.co.uk/ways-to-bank/international-payments/",
    "hsbc": "https://www.hsbc.co.uk/international/send-money-abroad/",
    "sbi": "https://sbi.co.in/web/nri/remittances/nepal-remittance",
    "hdfc-bank": "https://www.hdfcbank.com/personal/pay/money-transfer/remitnow-send-money-abroad",
    "nabil-bank": "https://www.nabilbank.com/individual/remittance",
    "global-ime-bank": "https://www.globalimebank.com/remittance",
    "bangkok-bank": "https://www.bangkokbank.com/en/Personal/Other-Services/Transfers/Transferring-Out-of-Thailand",
    "kasikornbank": "https://www.kasikornbank.com/en/personal/services/payment/pages/international-transfer.aspx",
}

# Verified corridor-eligible providers and banks without open public quote APIs.
CATALOG: List[Dict[str, object]] = [
    {
        "alias": "taptap-send",
        "name": "TapTap Send",
        "institutionType": "money_transfer",
        "sendCountries": {"US", "GB", "CA", "AU", "DE", "FR", "ES", "IT", "NL", "IE", "BE"},
        "receiveCountries": {"NP"},
        "reason": "TapTap Send requires partner API authorization (public endpoint rejects unauthenticated requests). Check live rate in the official TapTap Send app.",
        "officialUrl": PROVIDER_LINKS["taptap-send"],
    },
    {
        "alias": "xe",
        "name": "Xe Money Transfer",
        "institutionType": "money_transfer",
        "sendCountries": {"US", "GB", "CA", "AU", "NZ", "DE", "FR", "ES", "IT", "NL", "IE"},
        "receiveCountries": {"IN", "NP", "PH", "MX", "GB", "EU", "CA", "AU"},
        "reason": "Xe's quote API requires an authenticated commercial API key (HTTP 403 without partner credentials). Check live rate on xe.com.",
        "officialUrl": PROVIDER_LINKS["xe"],
    },
    {
        "alias": "ria",
        "name": "Ria Money Transfer",
        "institutionType": "money_transfer",
        "sendCountries": {"US", "GB", "CA", "AU", "DE", "FR", "ES", "IT"},
        "receiveCountries": {"IN", "NP", "PH", "MX"},
        "reason": "Ria does not expose an open unauthenticated public quote API. Check live pricing on riamoneytransfer.com.",
        "officialUrl": PROVIDER_LINKS["ria"],
    },
    {
        "alias": "moneygram",
        "name": "MoneyGram",
        "institutionType": "money_transfer",
        "sendCountries": {"US", "GB", "CA", "AU", "DE", "FR"},
        "receiveCountries": {"IN", "NP", "PH", "MX"},
        "reason": "MoneyGram live pricing requires an approved partner API agreement. Check live pricing on moneygram.com.",
        "officialUrl": PROVIDER_LINKS["moneygram"],
    },
    {
        "alias": "bank-of-america",
        "name": "Bank of America",
        "institutionType": "bank",
        "sendCountries": {"US"},
        "receiveCountries": {"IN", "NP", "GB", "CA", "AU", "MX", "PH"},
        "reason": "Customer wire exchange rates are account-specific and not published via a public quote API.",
        "officialUrl": PROVIDER_LINKS["bank-of-america"],
    },
    {
        "alias": "barclays",
        "name": "Barclays",
        "institutionType": "bank",
        "sendCountries": {"GB"},
        "receiveCountries": {"IN", "NP", "US", "EU"},
        "reason": "Barclays international payment quotes are shown inside online banking after login.",
        "officialUrl": PROVIDER_LINKS["barclays"],
    },
    {
        "alias": "hsbc",
        "name": "HSBC UK",
        "institutionType": "bank",
        "sendCountries": {"GB"},
        "receiveCountries": {"IN", "NP", "US", "EU"},
        "reason": "HSBC Global Money / wire rates require customer login and have no public quote API.",
        "officialUrl": PROVIDER_LINKS["hsbc"],
    },
    {
        "alias": "sbi",
        "name": "State Bank of India (SBI)",
        "institutionType": "bank",
        "sendCountries": {"IN"},
        "receiveCountries": {"NP", "US", "GB"},
        "receiveOnlyCountries": {"IN"},
        "reason": "SBI publishes branch/card TT rates on its portal without a machine-readable public quote API.",
        "officialUrl": PROVIDER_LINKS["sbi"],
    },
    {
        "alias": "hdfc-bank",
        "name": "HDFC Bank",
        "institutionType": "bank",
        "sendCountries": {"IN"},
        "receiveCountries": {"NP", "US", "GB"},
        "receiveOnlyCountries": {"IN"},
        "reason": "HDFC RemitNow / inward wire rates are account-specific and have no public quote API.",
        "officialUrl": PROVIDER_LINKS["hdfc-bank"],
    },
    {
        "alias": "nabil-bank",
        "name": "Nabil Bank",
        "institutionType": "bank",
        "sendCountries": {"NP"},
        "receiveCountries": {"IN"},
        "receiveOnlyCountries": {"NP"},
        "reason": "Nabil Bank publishes daily counter forex sheets rather than a real-time transfer quote API.",
        "officialUrl": PROVIDER_LINKS["nabil-bank"],
    },
    {
        "alias": "global-ime-bank",
        "name": "Global IME Bank",
        "institutionType": "bank",
        "sendCountries": {"NP"},
        "receiveCountries": {"IN"},
        "receiveOnlyCountries": {"NP"},
        "reason": "Global IME Bank remittance rates are counter-published without an open public quote API.",
        "officialUrl": PROVIDER_LINKS["global-ime-bank"],
    },
    {
        "alias": "bangkok-bank",
        "name": "Bangkok Bank",
        "institutionType": "bank",
        "sendCountries": {"TH"},
        "receiveCountries": {"IN", "US", "GB", "SG"},
        "reason": "Bangkok Bank outward wire fees and TT selling rates are published on its website without a public quote API.",
        "officialUrl": PROVIDER_LINKS["bangkok-bank"],
    },
    {
        "alias": "kasikornbank",
        "name": "Kasikornbank (KBank)",
        "institutionType": "bank",
        "sendCountries": {"TH"},
        "receiveCountries": {"IN", "US", "GB", "SG"},
        "reason": "KBank international transfer quotes are generated inside K PLUS without an open public quote API.",
        "officialUrl": PROVIDER_LINKS["kasikornbank"],
    },
]


def get_unavailable_entries(
    send_country: str,
    receive_country: str,
    live_aliases: Set[str],
) -> List[UnavailableEntry]:
    sc = send_country.upper()
    tc = receive_country.upper()
    out: List[UnavailableEntry] = []
    for item in CATALOG:
        alias = str(item["alias"]).lower()
        if alias in EXCLUDED_ALIASES or alias in live_aliases:
            continue
        send_ok = sc in item.get("sendCountries", set())
        recv_ok = tc in item.get("receiveCountries", set())
        recv_only = tc in item.get("receiveOnlyCountries", set())
        if (send_ok and recv_ok) or recv_only:
            out.append(
                UnavailableEntry(
                    alias=alias,
                    name=str(item["name"]),
                    institutionType=str(item["institutionType"]),
                    reason=str(item["reason"]),
                    officialUrl=str(item["officialUrl"]),
                    corridorEligible=True,
                )
            )
    return out
