"""Private admin dashboard. A separate process from the public API, on its own port.

  python -m api.admin                       start on 127.0.0.1:8788
  python -m api.admin add-user NAME ROLE    create a user or reset a password (asks for it)
  python -m api.admin disable-user NAME     switch a user off and end their sessions

Roles: viewer reads everything except email addresses, editor also submits manual rates,
admin also approves rates and sources, and manages subscribers and users.
"""
from __future__ import annotations

import argparse
from datetime import timedelta
import getpass
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import re
import urllib.parse
import urllib.request

from api import feeds, settings
from api.plans import PLANS
from api.server import ClientLimiter
from api.store import ROLES, Store, iso, now

log = logging.getLogger("sendrate.admin")
RANK = {r: n for n, r in enumerate(ROLES)}
NAV = [("", "Overview"), ("providers", "Providers"), ("corridors", "Corridors"), ("sources", "Sources"), ("rates", "Manual rates"), ("history", "Rate history"),
       ("subscribers", "Subscribers"), ("alerts", "Alerts"), ("failures", "Failures"), ("usage", "Usage"), ("users", "Users"), ("audit", "Audit log")]
COOKIE = "sendrate_admin"
MAX_RATE_HOURS = 48
CSS = """:root{color-scheme:light dark;--line:#8884;--accent:light-dark(#0b6b63,#4fd1b8)}*{box-sizing:border-box}
body{font:15px/1.5 system-ui,sans-serif;margin:0}header{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center;padding:8px 20px;border-bottom:1px solid var(--line)}
header a{padding:10px 0;color:inherit}header a[aria-current]{color:var(--accent);font-weight:700}header form{margin-left:auto}
main{padding:20px;max-width:1200px;margin:auto}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 12px 8px 0;border-bottom:1px solid var(--line);vertical-align:top}
.n{text-align:right;font-variant-numeric:tabular-nums}.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:20px}.facts strong{display:block;font-size:1.6rem}
label{display:block;font-weight:600}input,select,button{font:inherit;min-height:40px;padding:6px 10px;max-width:100%}button{cursor:pointer}td form{display:inline}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;align-items:end}.grid input,.grid select{width:100%}.msg{padding:10px 14px;border:1px solid var(--accent)}"""


def table(head: list, rows: list) -> str:
    """Cells are escaped unless they are ('html', markup) pairs built in this file."""
    def cell(c):
        if isinstance(c, tuple):
            return f"<td>{c[1]}</td>"
        return f'<td class="n">{c:,}</td>' if isinstance(c, int) else f"<td>{e('' if c is None else str(c))}</td>"
    if not rows:
        return "<p>Nothing here yet.</p>"
    return ('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(map(cell, r)) + "</tr>" for r in rows) + "</tbody></table></div>")


def link(url: str) -> tuple:
    return ("html", f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(urllib.parse.urlparse(url).hostname or "")}</a>' if str(url).startswith("https://") else "")


def github_comment(body: str) -> None:
    """Post the owner command that the approval workflow acts on. Needs a token that belongs to the repository owner."""
    g = settings.github()
    if not g["token"] or not g["issue"].isdigit() or not re.fullmatch(r"[\w.-]+/[\w.-]+", g["repo"]):
        raise RuntimeError("not configured")
    req = urllib.request.Request(f"https://api.github.com/repos/{g['repo']}/issues/{g['issue']}/comments", data=json.dumps({"body": body}).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {g['token']}", "Accept": "application/vnd.github+json", "Content-Type": "application/json", "User-Agent": "sendrate-admin"})
    with urllib.request.urlopen(req, timeout=15) as res:
        if res.status != 201:
            raise RuntimeError(f"GitHub answered {res.status}")


def parse_rate(f: dict) -> dict:
    """Validate a manual rate. Raises ValueError with a message for the form."""
    def code(name, size, label, optional=False):
        v = f.get(name, "").strip().upper()
        if optional and not v:
            return None
        if not re.fullmatch(rf"[A-Z]{{{size}}}", v):
            raise ValueError(f"{label} needs {size} letters.")
        return v

    def number(name, label):
        try:
            v = float(f.get(name, "").replace(",", ""))
        except ValueError:
            raise ValueError(f"{label} must be a number.") from None
        if not 0 <= v < 1e9:
            raise ValueError(f"{label} is out of range.")
        return v

    provider, url = f.get("provider", "").strip(), f.get("source_url", "").strip()
    if not 2 <= len(provider) <= 80:
        raise ValueError("Enter the provider's name.")
    parts = urllib.parse.urlparse(url)
    if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname or parts.username or len(url) > 500:
        raise ValueError("Enter the https address of the page that shows this rate.")
    try:
        hours = int(f.get("hours", ""))
    except ValueError:
        hours = 0
    if not 1 <= hours <= MAX_RATE_HOURS:
        raise ValueError(f"A manual rate can be shown for 1 to {MAX_RATE_HOURS} hours.")
    r = {"provider": provider, "country": code("country", 2, "Sending country"), "currency": code("currency", 3, "Sending currency"),
         "to_currency": code("to_currency", 3, "Receiving currency"), "to_country": code("to_country", 2, "Receiving country", True),
         "rate": number("rate", "Rate"), "fee": number("fee", "Fee") if f.get("fee", "").strip() else None, "source_url": url,
         "observed_at": iso(), "expires_at": iso(now() + timedelta(hours=hours))}
    if r["rate"] <= 0 or r["currency"] == r["to_currency"]:
        raise ValueError("Enter a rate above zero between two different currencies.")
    return r


class Pages:
    """Each method returns the body of one page. `who` is the session row: username, role, csrf."""

    def __init__(self, store: Store) -> None:
        self.s = store

    def button(self, who, action: str, label: str, **fields) -> str:
        hidden = "".join(f'<input type="hidden" name="{k}" value="{e(str(v))}">' for k, v in {"csrf": who["csrf"], **fields}.items())
        return f'<form method="post" action="/{action}">{hidden}<button>{e(label)}</button></form> '

    def overview(self, who, q) -> str:
        cov, health = feeds.load("coverage.json").get("summary", {}), feeds.load("source-health.json").get("counts", {})
        prov = feeds.load("providers.json").get("providers", [])
        def n(sql, *a):
            return self.s.one("SELECT COUNT(*) c FROM " + sql, *a)["c"]
        facts = [(sum(p["integration"] != "directory_only" for p in prov), f"providers with rate data, of {len(prov)}"), (cov.get("corridors", 0), "routes covered"),
                 (health.get("failing", 0), "sources failing"), (n("manual_rates WHERE state='pending'"), "manual rates to review"),
                 (n("alerts WHERE state='active'"), "email alerts waiting"), (n("failures WHERE at>?", iso(now() - timedelta(days=1))), "failures in 24 hours")]
        g = settings.github()
        size = os.path.getsize(self.s.path) // 1024 if os.path.exists(self.s.path) else 0
        system = [("Worker last ran", self.s.get_state("worker_last_run") or "Never"), ("Its result", self.s.get_state("worker_last_result") or ""),
                  ("Rates last collected", feeds.load("published-rates.json").get("generatedAt", "Unknown")), ("Email", "Ready" if settings.email_ready() else "Not configured"),
                  ("Approve sources from here", "Ready" if g["token"] and g["issue"] else "Not configured"), ("Database", f"{size:,} KB")]
        return ('<div class="facts">' + "".join(f"<div><strong>{v:,}</strong>{e(t)}</div>" for v, t in facts) + "</div><h2>System</h2>" + table(["Part", "State"], system))

    def providers(self, who, q) -> str:
        term = q.get("q", "").lower()
        rows = [(p["name"], p["category"].replace("_", " "), p["integration"].replace("_", " "), p["verification"].replace("_", " "), p["method"] or "", p["corridorCount"], p["lastUpdated"], link(p["website"] or ""))
                for p in feeds.load("providers.json").get("providers", []) if term in p["name"].lower()]
        return (f'<form><label for="q">Name</label><input id="q" name="q" value="{e(q.get("q", ""))}"> <button>Search</button></form>'
                "<p>Built from <code>config/provider-research.json</code> and the collected rates. Edit that file to add or correct a provider.</p>"
                + table(["Provider", "Type", "Integration", "Verification", "How collected", "Routes", "Updated", "Site"], rows))

    def corridors(self, who, q) -> str:
        return table(["From", "To", "Currency", "Providers", "With a fee", "Names", "Updated"],
                     [(c["from"], c["to"], c["toCurrency"], c["providers"], c["withFee"], ", ".join(c["published"] + c["liveSeen"]), c["lastUpdated"]) for c in feeds.load("coverage.json").get("corridors", [])])

    def sources(self, who, q) -> str:
        reg, health = feeds.load("approved-sources.json"), feeds.load("source-health.json")
        rows = []
        for group in ("pending", "approved", "rejected", "quarantined"):
            for sid, r in sorted((reg.get(group) or {}).items()):
                h = health.get("sources", {}).get(sid, {})
                act = ""
                if who["role"] == "admin":
                    act = (self.button(who, "sources", "Approve", id=sid, do="approve") if group != "approved" else "") + (self.button(who, "sources", "Reject", id=sid, do="reject") if group in ("pending", "approved") else "")
                rows.append((sid, r.get("provider", ""), group, h.get("state", ""), h.get("consecutiveFailures", 0), h.get("lastSuccess", ""), link(r.get("url", "")), ("html", act)))
        bad = [(d["provider"], d["id"], f"{d['percent']:+.2f}%: {d['rate']:g}" + (f", others about {d['median']:g}" if d["type"] == "outlier" else ", changed in a day")) for d in health.get("discrepancies", [])]
        events = [(v["at"], v["source"], f"{v['from']} to {v['to']}") for v in reversed(health.get("events", [])[-50:])]
        return (table(["Source", "Provider", "Approval", "Health", "Failures in a row", "Last success", "Page", ""], rows)
                + "<h2>Rates that look wrong</h2><p>More than 1.5% away from other providers, or a jump of more than 1.5% in a day.</p>" + table(["Provider", "Entry", "What was seen"], bad)
                + "<h2>Recent source events</h2>" + table(["When", "Source", "Event"], events))

    def rates(self, who, q) -> str:
        out = ""
        if RANK[who["role"]] >= RANK["editor"]:
            fields = [("provider", "Provider", 'maxlength="80" required'), ("country", "Sending country (AE)", 'maxlength="2" required'), ("currency", "Sending currency (AED)", 'maxlength="3" required'),
                      ("to_country", "Receiving country (optional)", 'maxlength="2"'), ("to_currency", "Receiving currency (INR)", 'maxlength="3" required'), ("rate", "Rate for 1 unit", 'inputmode="decimal" required'),
                      ("fee", "Flat fee, blank if unknown", 'inputmode="decimal"'), ("source_url", "Page that shows the rate", 'type="url" required'), ("hours", f"Show for hours (up to {MAX_RATE_HOURS})", 'type="number" min="1" max="48" value="24" required')]
            out = ('<h2>Submit a rate you have checked</h2><p>Only enter a rate you can see right now on the provider\'s own page. Leave the fee blank unless it is the same for every amount.</p><form method="post" action="/rates" class="grid">'
                   f'<input type="hidden" name="csrf" value="{e(who["csrf"])}">' + "".join(f'<div><label for="{k}">{e(t)}</label><input id="{k}" name="{k}" {a}></div>' for k, t, a in fields) + "<button>Submit for approval</button></form>")
        rows = []
        for r in self.s.rows("SELECT * FROM manual_rates ORDER BY state='pending' DESC, id DESC LIMIT 200"):
            act = ""
            if who["role"] == "admin" and r["expires_at"] > iso():
                act = "".join(self.button(who, "rates/review", t, id=r["id"], do=d) for d, t in (("approved", "Approve"), ("rejected", "Reject")) if r["state"] != d)
            state = "expired" if r["expires_at"] <= iso() else r["state"]
            rows.append((r["provider"], f"{r['country']} to {r['to_country'] or 'any'}", f"1 {r['currency']} = {r['rate']:g} {r['to_currency']}", "Unknown" if r["fee"] is None else f"{r['fee']:g} {r['currency']}",
                         link(r["source_url"]), state, r["submitted_by"], r["reviewed_by"] or "", r["expires_at"], ("html", act)))
        return out + "<h2>Submitted rates</h2>" + table(["Provider", "Route", "Rate", "Fee", "Source", "State", "By", "Reviewed by", "Expires", ""], rows)

    def history(self, who, q) -> str:
        cc = q.get("country", "AE").upper()
        codes = sorted(p.stem[8:] for p in (settings.ROOT / "web" / "data").glob("history-*.json"))
        pick = '<form><label for="c">Sending country</label><select id="c" name="country">' + "".join(f'<option{" selected" if c == cc else ""}>{c}</option>' for c in codes) + "</select> <button>Show</button></form>"
        if cc not in codes:
            return pick
        h = json.loads((settings.ROOT / "web" / "data" / f"history-{cc}.json").read_text(encoding="utf-8"))
        days = h["dates"][-14:]
        rows = [[" ".join(filter(None, h["labels"].get(k, [k]))), *["" if v is None else f"{v:g}" for v in s[-14:]]] for k, s in sorted(h["series"].items())]
        return pick + table(["Provider and currency", *days], rows)

    def subscribers(self, who, q) -> str:
        rows = []
        for r in self.s.rows("SELECT s.*, COUNT(a.id) n FROM subscribers s LEFT JOIN alerts a ON a.subscriber_id=s.id AND a.state='active' GROUP BY s.id ORDER BY s.id DESC LIMIT 500"):
            admin = who["role"] == "admin"
            act = "".join(self.button(who, "subscribers", f"Set {p['label'].lower()}", id=r["id"], do=k) for k, p in PLANS.items() if k != r["plan"]) + self.button(who, "subscribers", "Delete", id=r["id"], do="delete") if admin else ""
            rows.append((r["email"] if admin else re.sub(r"(?<=.).*(?=@)", "…", r["email"]), r["plan"], r["n"], r["created_at"], ("html", act)))
        return "<p>Plans are set by hand. No payments are taken.</p>" + table(["Email", "Plan", "Active alerts", "Since", ""], rows)

    def alerts(self, who, q) -> str:
        return table(["Type", "From", "Pair", "Target", "State", "Attempts", "Last error", "Triggered", "At"],
                     [(a["kind"], a["send_country"], f"{a['base']}/{a['quote']}", f"{'≥' if a['direction'] == 'above' else '≤'} {a['target']:g}", a["state"], a["attempts"], a["last_error"], a["triggered_at"], a["triggered_rate"])
                      for a in self.s.rows("SELECT * FROM alerts ORDER BY id DESC LIMIT 500")])

    def failures(self, who, q) -> str:
        return table(["When", "Area", "Detail"], [(r["at"], r["area"], r["detail"]) for r in self.s.rows("SELECT * FROM failures ORDER BY id DESC LIMIT 300")])

    def usage(self, who, q) -> str:
        since = iso(now() - timedelta(days=30))[:10]
        return ("<p>Comparisons asked of this API in the last 30 days, by route. Counts only: no addresses or cookies. Visits to the GitHub Pages site are not measured.</p>"
                + table(["Route", "Comparisons"], [(r["route"], r["n"]) for r in self.s.rows("SELECT route, SUM(hits) n FROM usage WHERE day>=? GROUP BY route ORDER BY n DESC LIMIT 100", since)]))

    def users(self, who, q) -> str:
        rows = [(r["username"], r["role"], "off" if r["disabled"] else "on",
                 ("html", self.button(who, "users", "Switch on" if r["disabled"] else "Switch off", name=r["username"], do="on" if r["disabled"] else "off") if who["role"] == "admin" and r["username"] != who["username"] else ""))
                for r in self.s.rows("SELECT * FROM admins ORDER BY username")]
        return "<p>Add a user or reset a password on the server: <code>python -m api.admin add-user NAME ROLE</code></p>" + table(["Name", "Role", "State", ""], rows)

    def audit(self, who, q) -> str:
        return table(["When", "Who", "Action", "Detail"], [(r["at"], r["who"], r["action"], r["detail"]) for r in self.s.rows("SELECT * FROM audit ORDER BY id DESC LIMIT 300")])


def make_handler(store: Store):
    pages, attempts = Pages(store), ClientLimiter(limit=5, window=300.0)
    secure = "" if os.environ.get("SENDRATE_INSECURE_COOKIE") == "1" else "; Secure"

    class AdminHandler(BaseHTTPRequestHandler):
        timeout = 15
        server_version, sys_version = "SendRate", ""

        def log_message(self, fmt, *args) -> None:
            log.info("%s %s", settings.client_address(self), fmt % args)

        def reply(self, status: int, body: bytes, ctype="text/html; charset=utf-8", headers=()) -> None:
            self.send_response(status)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin"),
                         ("Content-Security-Policy", "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"), *headers):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def go(self, where: str, *headers) -> None:
            self.reply(303, b"", headers=(("Location", where), *headers))

        def page(self, title: str, body: str, who=None, msg="", status=200, current=None) -> None:
            nav = ""
            if who:
                nav = ("<header>" + "".join(f'<a href="/{p}"{" aria-current=page" if p == current else ""}>{t}</a>' for p, t in NAV)
                       + f'<form method="post" action="/logout"><input type="hidden" name="csrf" value="{e(who["csrf"])}"><button>Sign out {e(who["username"])}</button></form></header>')
            note = f'<p class="msg" role="status">{e(msg)}</p>' if msg else ""
            self.reply(status, (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} | SendRate admin</title>'
                                f'<link rel="stylesheet" href="/style.css"></head><body>{nav}<main><h1>{e(title)}</h1>{note}{body}</main></body></html>').encode())

        def token(self) -> str:
            for part in self.headers.get("Cookie", "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    return v
            return ""

        def login_page(self, msg="", status=200) -> None:
            self.page("Sign in", '<form method="post" action="/login"><p><label for="u">Name</label><input id="u" name="username" autocomplete="username" required></p>'
                      '<p><label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required></p><button>Sign in</button></form>', msg=msg, status=status)

        def do_GET(self) -> None:
            url = urllib.parse.urlparse(self.path)
            if url.path == "/style.css":
                return self.reply(200, CSS.encode(), "text/css; charset=utf-8")
            who = store.session(self.token())
            if not who:
                return self.login_page()
            name = url.path.strip("/")
            if name not in dict(NAV):
                return self.page("Not found", "<p>There is no such page.</p>", who, status=404)
            q = {k: v[0][:200] for k, v in urllib.parse.parse_qs(url.query).items()}
            self.page(dict(NAV)[name], getattr(pages, name or "overview")(who, q), who, current=name)

        def do_POST(self) -> None:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    raise ValueError
                f = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8"), keep_blank_values=True).items()}
            except ValueError:
                self.close_connection = True
                return self.page("Bad request", "", status=400)
            path = urllib.parse.urlparse(self.path).path.strip("/")
            # Browsers always send Origin with a POST. A page on another site cannot fake it.
            origin = self.headers.get("Origin")
            if origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host"):
                return self.page("Request refused", "<p>It came from another site.</p>", status=403)
            if path == "login":
                if not attempts.allow(settings.client_address(self)):
                    return self.login_page("Too many attempts. Wait five minutes.", 429)
                name = f.get("username", "").strip()[:80]
                token = store.login(name, f.get("password", ""))
                store.audit(name or "?", "sign in" if token else "failed sign in", settings.client_address(self))
                if not token:
                    return self.login_page("The name or password is wrong.", 401)
                return self.go("/", ("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200{secure}"))
            who = store.session(self.token())
            if not who:
                return self.login_page("Your session has ended. Sign in again.", 401)
            if f.get("csrf") != who["csrf"]:
                return self.page("Request refused", "<p>Reload the page and try again.</p>", who, status=403)
            if path == "logout":
                store.logout(self.token())
                return self.go("/", ("Set-Cookie", f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0{secure}"))
            need = {"rates": "editor", "rates/review": "admin", "sources": "admin", "subscribers": "admin", "users": "admin"}.get(path)
            if not need:
                return self.page("Not found", "", who, status=404)
            if RANK[who["role"]] < RANK[need]:
                return self.page("Not allowed", f"<p>This needs the {need} role.</p>", who, status=403)
            status, msg = 200, ""
            try:
                msg = self.act(path, f, who)
            except ValueError as exc:
                status, msg = 400, str(exc)
            name = path.split("/")[0]
            self.page(dict(NAV)[name], getattr(pages, name)(who, {}), who, msg, status, name)

        def act(self, path: str, f: dict, who) -> str:
            me, do = who["username"], f.get("do", "")
            ident = int(f["id"]) if f.get("id", "").isascii() and f.get("id", "").isdigit() and len(f["id"]) < 12 else 0
            if path == "rates":
                r = parse_rate(f)
                n = store.submit_rate(me, r)
                store.audit(me, "submit rate", f"#{n} {r['provider']} {r['currency']}/{r['to_currency']} {r['rate']:g}")
                return "Submitted. It is not public until an admin approves it."
            if path == "rates/review":
                if do not in ("approved", "rejected") or not store.review_rate(me, ident, do):
                    raise ValueError("That rate was already reviewed or does not exist.")
                store.audit(me, f"{do} rate", f"#{ident}")
                return f"Rate {do}."
            if path == "subscribers":
                if do == "delete":
                    done = store.delete_subscriber(ident)
                else:
                    done = store.set_plan(ident, do)
                if not done:
                    raise ValueError("That did not work. The subscriber may be gone already.")
                store.audit(me, "delete subscriber" if do == "delete" else f"set plan {do}", f"#{ident}")
                return "Done."
            if path == "users":
                if do not in ("on", "off") or f.get("name") == me or not store.set_admin_disabled(f.get("name", ""), do == "off"):
                    raise ValueError("That user cannot be changed.")
                store.audit(me, f"switch user {do}", f["name"])
                return "Done."
            sid = f.get("id", "")
            if do not in ("approve", "reject") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", sid):
                raise ValueError("Unknown source or action.")
            command = f"/{do} {sid}"
            try:
                github_comment(command)
            except RuntimeError:
                return f"GitHub is not connected. Comment this on any open issue in the repository, signed in as its owner: {command}"
            except OSError as exc:
                store.failure("github", type(exc).__name__)
                raise ValueError("GitHub did not accept the request. See Failures.") from None
            store.audit(me, f"{do} source", sid)
            return f"Sent to GitHub. {sid} changes when the approval workflow finishes, usually within a few minutes."

    return AdminHandler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("add-user")
    p.add_argument("name")
    p.add_argument("role", choices=ROLES)
    sub.add_parser("disable-user").add_argument("name")
    args = ap.parse_args()
    store = Store(settings.db_path())
    if args.cmd == "add-user":
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,40}", args.name):
            ap.error("the name can use letters, digits, dot, dash and underscore")
        first = getpass.getpass("Password (12 characters or more): ")
        if first != getpass.getpass("Again: "):
            ap.error("the passwords do not match")
        try:
            store.add_admin(args.name, first, args.role)
        except ValueError as exc:
            ap.error(str(exc))
        store.audit("command line", "add user", f"{args.name} ({args.role})")
        print(f"{args.name} can now sign in as {args.role}.")
        return
    if args.cmd == "disable-user":
        print("Done." if store.set_admin_disabled(args.name, True) else "No such user.")
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    address = (os.environ.get("SENDRATE_ADMIN_HOST", "127.0.0.1"), int(os.environ.get("SENDRATE_ADMIN_PORT", "8788")))
    log.info("Admin dashboard on http://%s:%s", *address)
    ThreadingHTTPServer(address, make_handler(store)).serve_forever()


if __name__ == "__main__":
    main()
