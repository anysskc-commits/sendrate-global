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

from api.engine import QuoteEngine
from api.models import CorridorRequest, utc_now_iso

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


def make_handler(engine: QuoteEngine):
    limiter = ClientLimiter()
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
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")

            if path == "/api/v1/health":
                self._send_json(200, {"status": "ok", "service": "sendrate-quote-engine", "time": utc_now_iso()})
                return

            if path == "/api/v1/sources":
                self._send_json(200, {"sources": engine.list_sources(), "time": utc_now_iso()})
                return

            if path == "/api/v1/quotes":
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
                if not limiter.allow(self.client_address[0]):
                    self._send_json(429, {"error": "Too many requests. Try again in a minute."})
                    return
                if not slots.acquire(blocking=False):
                    self._send_json(503, {"error": "Server busy. Try again shortly."})
                    return
                try:
                    result = engine.compare(req, bypass_cache=bypass)
                finally:
                    slots.release()
                self._send_json(200, result)
                return

            self._send_json(404, {"error": "Endpoint not found. Use /api/v1/quotes, /api/v1/sources, or /api/v1/health."})

    return QuoteAPIHandler


def run_server(host: str = "127.0.0.1", port: int = 8787) -> None:
    engine = QuoteEngine()
    server = ThreadingHTTPServer((host, port), make_handler(engine))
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
