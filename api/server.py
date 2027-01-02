"""Zero-dependency HTTP server for SendRate Global's multi-source quote API."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import threading
import time
from typing import Optional
import urllib.parse

from api import feeds, rate_entry, settings, standard
from api.engine import QuoteEngine
from api.models import CorridorRequest, utc_now_iso
from api.public_alerts import AlertRoutes
from api.store import Store

MAX_AMOUNT = 1_000_000_000.0
ISO2_RE = re.compile(r"^[A-Z]{2}$")
ISO3_RE = re.compile(r"^[A-Z]{3}$")
# Closed list: free text here would let a caller create unlimited cache entries.
PAYMENT_METHODS = {"bank", "debit", "debit_card", "credit", "credit_card", "cash", "wallet"}
RATE_LIMIT = 30          # quote requests per client address per window
RATE_WINDOW = 60.0       # seconds
MAX_CLIENTS = 10_000
MAX_CONCURRENT = 8       # quote requests being processed at once


class ClientLimiter:
    """Fixed-window request limit per client address (in memory)."""

    def __init__(self, limit: int = RATE_LIMIT, window: float = RATE_WINDOW) -> None:
        self.limit, self.window = limit, window
        self._lock = threading.Lock()
        self._start = time.monotonic()
        self._hits: dict = {}

    def allow(self, client: str) -> bool:
        with self._lock:
            now = time.monotonic()
            if now - self._start >= self.window:
                self._start, self._hits = now, {}
            if client not in self._hits and len(self._hits) >= MAX_CLIENTS:
                return False
            self._hits[client] = self._hits.get(client, 0) + 1
            return self._hits[client] <= self.limit


def _allowed_origin(req_origin: str) -> Optional[str]:
    allowed_raw = os.environ.get(
        "SENDRATE_ALLOWED_ORIGINS",
        "https://anysskc-commits.github.io,http://127.0.0.1,http://localhost",
    )
    allowed = [o.strip() for o in allowed_raw.split(",") if o.strip()]
    if "*" in allowed:
        return "*"
    for prefix in allowed:
        if req_origin == prefix or re.fullmatch(re.escape(prefix) + r":[0-9]{1,5}", req_origin):
            return req_origin
    return None


def make_handler(engine: QuoteEngine, store: Optional[Store] = None):
    """Request handler. Without a store only quotes, sources, published rates and health are served."""
    limiter = ClientLimiter()
    alerts = AlertRoutes(store, ClientLimiter(limit=5, window=3600.0)) if store else None
    submissions = ClientLimiter(limit=5, window=3600.0)
    slots = threading.BoundedSemaphore(MAX_CONCURRENT)

    class QuoteAPIHandler(BaseHTTPRequestHandler):
        timeout = 15  # drop clients that stall while sending a request

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if os.environ.get("SENDRATE_API_QUIET") != "1":
                super().log_message(format, *args)

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            origin = self.headers.get("Origin", "")
            cors = _allowed_origin(origin) if origin else None
            if cors:
                self.send_header("Access-Control-Allow-Origin", cors)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            origin = self.headers.get("Origin", "")
            cors = _allowed_origin(origin) if origin else None
            if cors:
                self.send_header("Access-Control-Allow-Origin", cors)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")

            if path == "/api/v1/health":
                self._send_json(200, {"status": "ok", "service": "sendrate-quote-engine", "time": utc_now_iso()})
                return

            if path == "/api/v1/openapi.json":
                self._send_json(200, json.loads((settings.ROOT / "api" / "openapi.json").read_text(encoding="utf-8")))
                return

            if path == "/api/v1/manual-rates":
                self._send_json(200, {"rates": store.public_rates() if store else []})
                return

            if path == "/api/v1/published":
                self._published(urllib.parse.parse_qs(parsed.query))
                return

            if path.startswith("/api/v1/alerts") and alerts:
                alerts.get(self, path, urllib.parse.parse_qs(parsed.query))
                return

            if path == "/api/v1/sources":
                self._send_json(200, {"sources": engine.list_sources(), "time": utc_now_iso()})
                return

            if path == "/api/v1/acquisition":
                self._send_json(200, feeds.load("acquisition.json"))
                return

            if path in ("/api/v1/quotes", "/api/v1/compare"):
                qs = urllib.parse.parse_qs(parsed.query)
                sc = (qs.get("send", ["US"])[0] or "US").upper()
                tc = (qs.get("receive", ["IN"])[0] or "IN").upper()
                s_cur = (qs.get("sc", ["USD"])[0] or "USD").upper()
                t_cur = (qs.get("tc", ["INR"])[0] or "INR").upper()
                pay = (qs.get("paymentMethod", ["bank"])[0] or "bank").lower()
                # Skipping the cache costs upstream calls, so it is off unless the operator enables it.
                bypass = (
                    os.environ.get("SENDRATE_API_ALLOW_REFRESH") == "1"
                    and qs.get("refresh", ["0"])[0] in ("1", "true")
                )
                try:
                    amt = float(qs.get("amount", ["1000"])[0])
                except (TypeError, ValueError):
                    self._send_json(400, {"error": "Invalid amount parameter."})
                    return

                if not ISO2_RE.match(sc) or not ISO2_RE.match(tc):
                    self._send_json(400, {"error": "send and receive must be 2-letter ISO country codes."})
                    return
                if not ISO3_RE.match(s_cur) or not ISO3_RE.match(t_cur):
                    self._send_json(400, {"error": "sc and tc must be 3-letter ISO currency codes."})
                    return
                if not (0 < amt <= MAX_AMOUNT):
                    self._send_json(400, {"error": "amount must be > 0 and <= 1,000,000,000."})
                    return

                if pay not in PAYMENT_METHODS:
                    self._send_json(400, {"error": "Unsupported paymentMethod."})
                    return

                req = CorridorRequest(
                    send_country=sc,
                    receive_country=tc,
                    source_currency=s_cur,
                    target_currency=t_cur,
                    send_amount=amt,
                    payment_method=pay,
                )
                if not limiter.allow(settings.client_address(self)):
                    self._send_json(429, {"error": "Too many requests. Try again in a minute."})
                    return
                if not slots.acquire(blocking=False):
                    self._send_json(503, {"error": "Server busy. Try again shortly."})
                    return
                try:
                    result = engine.compare(req, bypass_cache=bypass)
                finally:
                    slots.release()
                if store:
                    store.count(f"{sc}-{tc}")
                    for src in result.get("sourceStatuses", []):
                        if src.get("status") == "error":
                            store.failure("quote source", f"{src.get('adapterId')}: {src.get('detail', '')}")
                self._send_json(200, standard.compare(result, store) if path == "/api/v1/compare" else result)
                return

            self._send_json(404, {"error": "Endpoint not found. See /api/v1/openapi.json."})

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path.rstrip("/")
            if path.startswith("/api/v1/alerts") and alerts:
                alerts.post(self, path)
                return
            if path == "/api/v1/submissions" and store:
                rate_entry.submit(self, store, submissions)
                return
            self._send_json(404, {"error": "Endpoint not found. See /api/v1/openapi.json."})

        def _published(self, qs: dict) -> None:
            want = {k: (qs.get(k, [""])[0] or "").upper() for k in ("send", "receive", "sc", "tc")}
            if any(v and not (ISO2_RE if k in ("send", "receive") else ISO3_RE).match(v) for k, v in want.items()):
                self._send_json(400, {"error": "send and receive are 2-letter country codes; sc and tc are 3-letter currency codes."})
                return
            if not limiter.allow(settings.client_address(self)):
                self._send_json(429, {"error": "Too many requests. Try again in a minute."})
                return
            rows = [e for e in feeds.current_rates() + (store.public_rates() if store else [])
                    if (not want["send"] or e["country"] == want["send"]) and (not want["receive"] or e.get("toCountry") in (None, want["receive"]))
                    and (not want["sc"] or e["currency"] == want["sc"]) and (not want["tc"] or e["toCurrency"] == want["tc"])]
            self._send_json(200, {"dataType": "published_indicative_rate", "note": "Published rates, not checkout quotes. fee is null when the provider does not publish it.",
                                  "generatedAt": feeds.load("published-rates.json").get("generatedAt"), "rates": rows})

    return QuoteAPIHandler


def run_server(host: str = "127.0.0.1", port: int = 8787) -> None:
    engine = QuoteEngine()
    server = ThreadingHTTPServer((host, port), make_handler(engine, Store(settings.db_path())))
    print(f"SendRate Quote API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server(
        host=os.environ.get("SENDRATE_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("SENDRATE_API_PORT", "8787")),
    )
