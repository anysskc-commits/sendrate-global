"""Base adapter interface for independent provider and bank integrations."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import time
from typing import Any, Callable, Optional, Tuple
import urllib.request

from api.cache import SourceRateLimiter, TTLCache, UpstreamHTTPError
from api.models import AdapterResult, CorridorRequest, NormalizedQuote, SourceStatus, utc_now_iso


class BaseQuoteAdapter(ABC):
    """Every provider or bank data source implements this interface independently."""

    adapter_id: str = "base"
    label: str = "Base Adapter"
    category: str = "direct_provider"
    cache_ttl_seconds: int = 300
    min_request_interval_seconds: float = 0.0
    source_url: str = ""

    def __init__(
        self,
        cache: Optional[TTLCache] = None,
        rate_limiter: Optional[SourceRateLimiter] = None,
        opener: Optional[Callable[[urllib.request.Request, float], Tuple[int, bytes]]] = None,
    ) -> None:
        self.cache = cache if cache is not None else TTLCache()
        self.rate_limiter = rate_limiter if rate_limiter is not None else SourceRateLimiter()
        self.opener = opener

    def cache_key(self, req: CorridorRequest) -> str:
        return (
            f"{self.adapter_id}:{req.send_country}:{req.receive_country}:"
            f"{req.source_currency}:{req.target_currency}:{req.send_amount:.2f}:{req.payment_method}"
        )

    @abstractmethod
    def fetch_live(self, req: CorridorRequest) -> Tuple[list[NormalizedQuote], list[NormalizedQuote], str]:
        """Return (quotes, reference_rates, detail_message) from the upstream source."""

    def _mark_cached(self, items: list[NormalizedQuote], stored_at_iso: str) -> list[NormalizedQuote]:
        cloned: list[NormalizedQuote] = []
        for q in items:
            d = q.to_dict()
            if d["dataType"] in ("live_provider_quote", "bank_transfer_quote"):
                d["freshness"] = "cached"
                d["notes"] = (d.get("notes") or "") + (
                    f" Served from {self.cache_ttl_seconds}s cache (collected {stored_at_iso})."
                ).strip()
            from api.models import DeliveryEstimate

            d["deliveryEstimate"] = DeliveryEstimate(**d["deliveryEstimate"])
            cloned.append(NormalizedQuote(**d))
        return cloned

    def execute(self, req: CorridorRequest, bypass_cache: bool = False) -> AdapterResult:
        started = time.monotonic()
        key = self.cache_key(req)
        now_iso = utc_now_iso()

        if not bypass_cache:
            cached, is_stale, stored_at = self.cache.get(key, allow_stale=False)
            if cached is not None and not is_stale:
                stored_iso = (
                    datetime.fromtimestamp(stored_at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if stored_at
                    else now_iso
                )
                quotes, refs, detail = cached
                c_quotes = self._mark_cached(quotes, stored_iso)
                c_refs = self._mark_cached(refs, stored_iso)
                return AdapterResult(
                    adapter_id=self.adapter_id,
                    quotes=c_quotes,
                    reference_rates=c_refs,
                    status=SourceStatus(
                        adapterId=self.adapter_id,
                        label=self.label,
                        category=self.category,
                        status="cached",
                        quoteCount=len(c_quotes) + len(c_refs),
                        retrievedAt=stored_iso,
                        cacheTtlSeconds=self.cache_ttl_seconds,
                        latencyMs=int((time.monotonic() - started) * 1000),
                        detail=f"Served from cache ({detail})",
                        sourceUrl=self.source_url,
                    ),
                )

        if not self.rate_limiter.allow(self.adapter_id, self.min_request_interval_seconds):
            stale_val, _, stored_at = self.cache.get(key, allow_stale=True)
            if stale_val is not None:
                stored_iso = (
                    datetime.fromtimestamp(stored_at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if stored_at
                    else now_iso
                )
                quotes, refs, detail = stale_val
                c_quotes = self._mark_cached(quotes, stored_iso)
                c_refs = self._mark_cached(refs, stored_iso)
                return AdapterResult(
                    adapter_id=self.adapter_id,
                    quotes=c_quotes,
                    reference_rates=c_refs,
                    status=SourceStatus(
                        adapterId=self.adapter_id,
                        label=self.label,
                        category=self.category,
                        status="cached",
                        quoteCount=len(c_quotes) + len(c_refs),
                        retrievedAt=stored_iso,
                        cacheTtlSeconds=self.cache_ttl_seconds,
                        latencyMs=int((time.monotonic() - started) * 1000),
                        detail=f"Local rate limit active; served cached copy ({detail})",
                        sourceUrl=self.source_url,
                    ),
                )
            return AdapterResult(
                adapter_id=self.adapter_id,
                status=SourceStatus(
                    adapterId=self.adapter_id,
                    label=self.label,
                    category=self.category,
                    status="rate_limited",
                    quoteCount=0,
                    retrievedAt=now_iso,
                    cacheTtlSeconds=self.cache_ttl_seconds,
                    latencyMs=int((time.monotonic() - started) * 1000),
                    detail="Per-source rate limit cooldown active; skipped upstream call.",
                    sourceUrl=self.source_url,
                ),
            )

        try:
            quotes, refs, detail = self.fetch_live(req)
            self.cache.set(key, (quotes, refs, detail), self.cache_ttl_seconds)
            count = len(quotes) + len(refs)
            return AdapterResult(
                adapter_id=self.adapter_id,
                quotes=quotes,
                reference_rates=refs,
                status=SourceStatus(
                    adapterId=self.adapter_id,
                    label=self.label,
                    category=self.category,
                    status="ok" if count > 0 else "empty",
                    quoteCount=count,
                    retrievedAt=now_iso,
                    cacheTtlSeconds=self.cache_ttl_seconds,
                    latencyMs=int((time.monotonic() - started) * 1000),
                    detail=detail,
                    sourceUrl=self.source_url,
                ),
            )
        except UpstreamHTTPError as exc:
            stale_val, _, stored_at = self.cache.get(key, allow_stale=True)
            if stale_val is not None:
                stored_iso = (
                    datetime.fromtimestamp(stored_at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if stored_at
                    else now_iso
                )
                quotes, refs, detail = stale_val
                c_quotes = self._mark_cached(quotes, stored_iso)
                c_refs = self._mark_cached(refs, stored_iso)
                return AdapterResult(
                    adapter_id=self.adapter_id,
                    quotes=c_quotes,
                    reference_rates=c_refs,
                    status=SourceStatus(
                        adapterId=self.adapter_id,
                        label=self.label,
                        category=self.category,
                        status="cached",
                        quoteCount=len(c_quotes) + len(c_refs),
                        retrievedAt=stored_iso,
                        cacheTtlSeconds=self.cache_ttl_seconds,
                        latencyMs=int((time.monotonic() - started) * 1000),
                        detail=f"Upstream HTTP {exc.status}; fell back to cached copy.",
                        sourceUrl=self.source_url,
                    ),
                )
            st = "rate_limited" if exc.status == 429 else "error"
            return AdapterResult(
                adapter_id=self.adapter_id,
                status=SourceStatus(
                    adapterId=self.adapter_id,
                    label=self.label,
                    category=self.category,
                    status=st,
                    quoteCount=0,
                    retrievedAt=now_iso,
                    cacheTtlSeconds=self.cache_ttl_seconds,
                    latencyMs=int((time.monotonic() - started) * 1000),
                    detail=f"Upstream HTTP {exc.status}.",
                    sourceUrl=self.source_url,
                ),
            )
        except Exception as exc:
            return AdapterResult(
                adapter_id=self.adapter_id,
                status=SourceStatus(
                    adapterId=self.adapter_id,
                    label=self.label,
                    category=self.category,
                    status="error",
                    quoteCount=0,
                    retrievedAt=now_iso,
                    cacheTtlSeconds=self.cache_ttl_seconds,
                    latencyMs=int((time.monotonic() - started) * 1000),
                    detail="Upstream fetch failed.",
                    sourceUrl=self.source_url,
                ),
            )
