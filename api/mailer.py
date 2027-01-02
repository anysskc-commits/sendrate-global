"""Alert emails and the signed links inside them."""
from __future__ import annotations

from email.message import EmailMessage
import hashlib
import hmac
import smtplib
import ssl
from typing import Optional

from api import settings


def sign(purpose: str, ident: int) -> str:
    """A link token: what it is for, which record, and a signature only this server can make."""
    body = f"{purpose}.{ident}"
    return body + "." + hmac.new(settings.secret(), body.encode(), hashlib.sha256).hexdigest()


def read(token: str, purpose: str) -> Optional[int]:
    parts = (token or "").split(".")
    if len(settings.secret()) < 32 or len(parts) != 3 or parts[0] != purpose or not parts[1].isascii() or not parts[1].isdigit() or len(parts[1]) > 12:
        return None
    return int(parts[1]) if hmac.compare_digest(sign(purpose, int(parts[1])).encode(), token.encode()) else None


def manage_url(subscriber_id: int) -> str:
    return f"{settings.public_url()}/api/v1/alerts/manage?t={sign('manage', subscriber_id)}"


def confirm_url(alert_id: int) -> str:
    return f"{settings.public_url()}/api/v1/alerts/confirm?t={sign('confirm', alert_id)}"


def send(to: str, subject: str, text: str, unsubscribe: Optional[str] = None) -> None:
    """Send one plain-text email. Raises on any failure, so callers never record an unsent message as sent."""
    s = settings.smtp()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s["from"], to, subject
    if unsubscribe:
        msg["List-Unsubscribe"] = f"<{unsubscribe}>"
    msg.set_content(text)
    if s["port"] == 465:
        client = smtplib.SMTP_SSL(s["host"], s["port"], timeout=15, context=ssl.create_default_context())
    else:
        client = smtplib.SMTP(s["host"], s["port"], timeout=15)
    with client:
        if s["port"] != 465 and s["host"] not in ("127.0.0.1", "localhost"):
            client.starttls(context=ssl.create_default_context())
        if s["user"]:
            client.login(s["user"], s["password"])
        client.send_message(msg)


def describe(a) -> str:
    what = "the market reference rate" if a["kind"] == "reference" else f"the best published provider rate from {a['send_country']}"
    return f"{a['base']} to {a['quote']}: {what} at {a['target']:g} or {'higher' if a['direction'] == 'above' else 'lower'}"
