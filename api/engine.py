"""Central multi-source quote comparison engine."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Sequence

from api.adapters import (
    BankOfCanadaAdapter,
    BaseQuoteAdapter,
    EcbReferenceAdapter,
    FrankfurterReferenceAdapter,
    NrbOfficialAdapter,
    RemitlyDirectAdapter,
    WiseComparisonAdapter,
    get_unavailable_entries,
)
from api.cache import SourceRateLimiter, TTLCache
from api.models import AdapterResult, CorridorRequest, NormalizedQuote, SourceStatus, is_outdated, utc_now_iso


class QuoteEngine:
    """Queries all configured provider & bank adapters in parallel and normalizes output."""

    def __init__(self, adapters: Optional[Sequence[BaseQuoteAdapter]] = None) -> None:
        if adapters is not None:
            self.adapters = list(adapters)
        else:
            shared_cache = TTLCache(max_entries=1024)
            shared_rl = SourceRateLimiter()
            self.adapters = [
                WiseComparisonAdapter(cache=shared_cache, rate_limiter=shared_rl),
                RemitlyDirectAdapter(cache=shared_cache, rate_limiter=shared_rl),
                BankOfCanadaAdapter(cache=shared_cache, rate_limiter=shared_rl),
                EcbReferenceAdapter(cache=shared_cache, rate_limiter=shared_rl),
                NrbOfficialAdapter(cache=shared_cache, rate_limiter=shared_rl),
                FrankfurterReferenceAdapter(cache=shared_cache, rate_limiter=shared_rl),
            ]

    def list_sources(self) -> List[Dict[str, Any]]:
        return [
            {
                "adapterId": a.adapter_id,
                "label": a.label,
                "category": a.category,
                "cacheTtlSeconds": a.cache_ttl_seconds,
                "minRequestIntervalSeconds": a.min_request_interval_seconds,
                "sourceUrl": a.source_url,
            }
            for a in self.adapters
        ]

    def compare(self, raw_req: CorridorRequest, bypass_cache: bool = False) -> Dict[str, Any]:
        req = raw_req.normalized()
        results: List[AdapterResult] = []

        with ThreadPoolExecutor(max_workers=min(8, max(1, len(self.adapters)))) as pool:
            futures = {pool.submit(adapter.execute, req, bypass_cache): adapter for adapter in self.adapters}
            for fut in as_completed(futures):
                adapter = futures[fut]
                try:
                    results.append(fut.result())
                except Exception as exc:
                    results.append(
                        AdapterResult(
                            adapter_id=adapter.adapter_id,
                            status=SourceStatus(
                                adapterId=adapter.adapter_id,
                                label=adapter.label,
                                category=adapter.category,
                                status="error",
                                quoteCount=0,
                                retrievedAt=utc_now_iso(),
                                cacheTtlSeconds=adapter.cache_ttl_seconds,
                                latencyMs=0,
                                detail="Adapter execution failed.",
                                sourceUrl=adapter.source_url,
                            ),
                        )
                    )

        # Preserve configured adapter ordering for predictable status reporting.
        order = {a.adapter_id: idx for idx, a in enumerate(self.adapters)}
        results.sort(key=lambda r: order.get(r.adapter_id, 999))

        quotes_by_alias: Dict[str, NormalizedQuote] = {}
        reference_rates: List[NormalizedQuote] = []
        source_statuses: List[Dict[str, Any]] = []

        for res in results:
            if res.status is not None:
                source_statuses.append(res.status.to_dict())
            reference_rates.extend(res.reference_rates)
            for q in res.quotes:
                existing = quotes_by_alias.get(q.alias)
                if existing is None:
                    quotes_by_alias[q.alias] = q
                else:
                    # Prefer direct provider API over aggregator when both succeed, noting cross-source check.
                    if q.id.startswith("remitly_v3:") and existing.id.startswith("wise_v4:"):
                        q.notes = (q.notes + f" Cross-checked against {existing.source}.").strip()
                        quotes_by_alias[q.alias] = q

        # Prices collected over 48 hours ago are listed last and never called the best.
        quotes = sorted(quotes_by_alias.values(), key=lambda x: (is_outdated(x.quoteTimestamp), -x.recipientGets))
        current = [q for q in quotes if not is_outdated(q.quoteTimestamp)]
        live_aliases = {q.alias for q in quotes}
        unavailable = get_unavailable_entries(req.send_country, req.receive_country, live_aliases)

        best = current[0].to_dict() if current else None
        worst = current[-1].to_dict() if len(current) >= 2 else None
        spread_savings = round(best["recipientGets"] - worst["recipientGets"], 2) if (best and worst) else None

        return {
            "corridor": req.to_dict(),
            "generatedAt": utc_now_iso(),
            "summary": {
                "totalQuotes": len(quotes),
                "transferServiceCount": sum(1 for q in quotes if q.institutionType == "money_transfer"),
                "bankCount": sum(1 for q in quotes if q.institutionType == "bank"),
                "bestQuote": best,
                "payoutGapVsLowest": spread_savings,
            },
            "quotes": [q.to_dict() for q in quotes],
            "referenceRates": [r.to_dict() for r in reference_rates],
            "sourceStatuses": source_statuses,
            "unavailableProviders": [u.to_dict() for u in unavailable],
        }
