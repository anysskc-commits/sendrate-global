"""Public email alert endpoints: sign up, confirm by link, see and delete."""
from __future__ import annotations

from html import escape
import json
import re
import urllib.parse

from api import mailer, settings
from api.store import Store

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,62}\.)+[A-Za-z]{2,24}", re.ASCII)
MAX_BODY = 4096


def page(title: str, body: str) -> bytes:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>{escape(title)} | SendRate</title>'
            f'<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:600px;margin:40px auto;padding:0 20px;color-scheme:light dark}}'
            f'button{{font:inherit;min-height:44px;padding:8px 16px;cursor:pointer}}li{{margin:16px 0}}form{{display:inline}}</style>'
            f'</head><body><h1>{escape(title)}</h1>{body}<p><a href="{escape(settings.site_url())}">SendRate</a></p></body></html>').encode()


def form(action: str, token: str, label: str, **extra) -> str:
    hidden = "".join(f'<input type="hidden" name="{k}" value="{escape(str(v))}">' for k, v in {"t": token, **extra}.items())
    return f'<form method="post" action="{action}">{hidden}<button>{escape(label)}</button></form>'


class AlertRoutes:
    def __init__(self, store: Store, limiter) -> None:
        self.store, self.limiter = store, limiter

    def html(self, h, status: int, title: str, body: str) -> None:
        data = page(title, body)
        h.send_response(status)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")):
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(data)

    def gone(self, h) -> None:
        self.html(h, 404, "This link no longer works", "<p>The alert was deleted or the link is incomplete.</p>")

    def get(self, h, path: str, qs: dict) -> None:
        token = qs.get("t", [""])[0]
        if path == "/api/v1/alerts/status":
            h._send_json(200, {"emailAlerts": settings.email_ready()})
        elif path == "/api/v1/alerts/confirm":
            # A button, because mail scanners open links and would otherwise confirm for the reader.
            if mailer.read(token, "confirm") is None:
                return self.gone(h)
            self.html(h, 200, "Switch on this alert?", form("/api/v1/alerts/confirm", token, "Switch on alert"))
        elif path == "/api/v1/alerts/manage":
            self.manage(h, token)
        else:
            h._send_json(404, {"error": "Endpoint not found."})

    def manage(self, h, token: str) -> None:
        sub = mailer.read(token, "manage")
        if sub is None or not self.store.one("SELECT 1 FROM subscribers WHERE id=?", sub):
            return self.gone(h)
        items = "".join(
            f"<li>{escape(mailer.describe(a))}<br>{'Waiting' if a['state'] == 'active' else 'Sent ' + escape(a['triggered_at'][:10])} "
            f"{form('/api/v1/alerts/delete', token, 'Delete', id=a['id'])}</li>" for a in self.store.alerts_of(sub))
        self.html(h, 200, "Your rate alerts", (f"<ul>{items}</ul>" if items else "<p>You have no alerts.</p>")
                  + "<h2>Delete everything</h2><p>Removes your email address and all alerts.</p>" + form("/api/v1/alerts/erase", token, "Delete my data"))

    def body(self, h) -> bytes:
        try:
            size = int(h.headers.get("Content-Length", "0"))
        except ValueError:
            size = -1
        if not 0 < size <= MAX_BODY:
            h.close_connection = True
            raise ValueError("The request body is missing or too large.")
        return h.rfile.read(size)

    def post(self, h, path: str) -> None:
        try:
            raw = self.body(h)
            if path == "/api/v1/alerts":
                return self.create(h, raw)
            data = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode("utf-8")).items()}
        except (ValueError, UnicodeDecodeError) as exc:
            return h._send_json(400, {"error": str(exc) if type(exc) is ValueError else "The request could not be read."})
        token = data.get("t", "")
        if path == "/api/v1/alerts/confirm":
            ident = mailer.read(token, "confirm")
            result = self.store.confirm_alert(ident) if ident is not None else "gone"
            if result == "gone":
                return self.gone(h)
            if result == "limit":
                return self.html(h, 409, "You are at your alert limit", "<p>Delete an alert first. Every alert email has a link to your alerts.</p>")
            return self.html(h, 200, "Alert switched on", "<p>We check rates about every 30 minutes and send one email when your target is reached.</p>")
        sub = mailer.read(token, "manage")
        if path == "/api/v1/alerts/delete" and sub is not None and data.get("id", "").isascii() and data.get("id", "").isdigit():
            self.store.delete_alert(sub, int(data["id"][:12]))
            return self.manage(h, token)
        if path == "/api/v1/alerts/erase" and sub is not None and self.store.delete_subscriber(sub):
            return self.html(h, 200, "Your data is deleted", "<p>Your email address and alerts have been removed.</p>")
        self.gone(h)

    def create(self, h, raw: bytes) -> None:
        if h.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return h._send_json(415, {"error": "Send JSON."})
        if not settings.email_ready():
            return h._send_json(503, {"error": "Email alerts are not switched on yet."})
        d = json.loads(raw)
        if not isinstance(d, dict):
            raise ValueError("Send a JSON object.")
        email, kind = str(d.get("email", "")).strip().lower(), d.get("kind", "reference")
        base, quote = str(d.get("base", "")).upper(), str(d.get("quote", "")).upper()
        country, direction, target = str(d.get("sendCountry") or "").upper() or None, d.get("direction", "above"), d.get("target")
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            raise ValueError("Enter a valid email address.")
        if not re.fullmatch(r"[A-Z]{3}", base) or not re.fullmatch(r"[A-Z]{3}", quote) or base == quote:
            raise ValueError("Choose two different currencies.")
        if isinstance(target, bool) or not isinstance(target, (int, float)) or not 0 < target < 1e9:
            raise ValueError("Enter a target rate above zero.")
        if kind not in ("reference", "provider") or direction not in ("above", "below"):
            raise ValueError("Unknown alert type.")
        if kind == "provider" and not (country and re.fullmatch(r"[A-Z]{2}", country)):
            raise ValueError("Choose the country you send from.")
        if not self.limiter.allow(settings.client_address(h)):
            return h._send_json(429, {"error": "Too many alert requests. Try again in an hour."})
        sub, alert = self.store.request_alert(email, kind, base, quote, float(target), direction, country if kind == "provider" else None)
        if self.store.may_mail(sub):
            what = mailer.describe({"kind": kind, "base": base, "quote": quote, "target": target, "direction": direction, "send_country": country})
            manage = mailer.manage_url(sub)
            try:
                if alert:
                    mailer.send(email, "Confirm your SendRate alert", f"Someone, hopefully you, asked for this alert:\n\n{what}\n\nSwitch it on: {mailer.confirm_url(alert)}\n\n"
                                f"If this was not you, ignore this email and nothing will be sent.\nSee or delete your alerts: {manage}\n", manage)
                else:
                    mailer.send(email, "You are at your SendRate alert limit", f"This alert was not added because you already have the most your plan allows:\n\n{what}\n\nSee or delete your alerts: {manage}\n", manage)
            except Exception as exc:  # noqa: BLE001
                self.store.failure("email", f"confirmation: {type(exc).__name__}")
                return h._send_json(502, {"error": "The confirmation email could not be sent. Please try again later."})
        # The same answer in every case, so the form does not reveal who is subscribed.
        h._send_json(202, {"message": "Check your email for a link to switch on the alert."})
