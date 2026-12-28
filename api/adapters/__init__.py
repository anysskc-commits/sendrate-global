"""Provider and bank quote adapters for SendRate Global."""
from .base import BaseQuoteAdapter
from .wise import WiseComparisonAdapter
from .remitly import RemitlyDirectAdapter
from .central_banks import BankOfCanadaAdapter, EcbReferenceAdapter, NrbOfficialAdapter
from .frankfurter import FrankfurterReferenceAdapter
from .registry import PROVIDER_LINKS, EXCLUDED_ALIASES, get_unavailable_entries

__all__ = [
    "BaseQuoteAdapter",
    "WiseComparisonAdapter",
    "RemitlyDirectAdapter",
    "BankOfCanadaAdapter",
    "EcbReferenceAdapter",
    "NrbOfficialAdapter",
    "FrankfurterReferenceAdapter",
    "PROVIDER_LINKS",
    "EXCLUDED_ALIASES",
    "get_unavailable_entries",
]
