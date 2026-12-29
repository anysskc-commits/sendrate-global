"""Security tests for the quote API (no network: the engine is a stub)."""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import server  # noqa: E402


class Stub:
    bypass = None

    def compare(self, req, bypass_cache=False):
        Stub.bypass = bypass_cache
        return {"ok": True}


class ApiSecurityTest(unittest.TestCase):
    def setUp(self):
        os.environ["SENDRATE_API_QUIET"] = "1"
        os.environ.pop("SENDRATE_API_ALLOW_REFRESH", None)
        os.environ.pop("SENDRATE_ALLOWED_ORIGINS", None)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(Stub()))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/v1/quotes"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def status(self, query=""):
        try:
            with urllib.request.urlopen(self.base + query, timeout=5) as res:
                json.load(res)
                return res.status
        except urllib.error.HTTPError as exc:
            return exc.code

    def test_refresh_ignored_by_default(self):
        self.assertEqual(self.status("?refresh=1"), 200)
        self.assertFalse(Stub.bypass)

    def test_bad_input_rejected(self):
        for q in ("?paymentMethod=anything", "?amount=nan", "?amount=inf", "?amount=-1", "?sc=US%0A"):
            self.assertEqual(self.status(q), 400, q)

    def test_rate_limit(self):
        codes = [self.status() for _ in range(server.RATE_LIMIT + 1)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(set(codes[:-1]), {200})

    def test_origin_matching(self):
        self.assertEqual(server._allowed_origin("http://localhost:3000"), "http://localhost:3000")
        for bad in ("http://localhost.evil.example", "http://localhost:1@evil.example", "null"):
            self.assertIsNone(server._allowed_origin(bad), bad)


if __name__ == "__main__":
    unittest.main()
