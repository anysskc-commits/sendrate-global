#!/usr/bin/env python3
"""SendRate static security checks (no network, no browser).

Usage: python verify_security.py
Verifies the tightened CSP <meta> + referrer meta on all pages, web/ <-> docs/ sync,
the provider-logo host allowlist in app.js, rel="noopener noreferrer" on target=_blank
links, absence of common secret patterns in tracked files, and web/vercel.json headers.
Exit code 0 = PASS.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
DOCS = os.path.join(ROOT, "docs")
LOGO_HOSTS = ["dq8dwmysp7hk1.cloudfront.net", "wise.com"]
EXPECTED_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: " + " ".join("https://" + h for h in LOGO_HOSTS) + "; "
    "connect-src 'self' https://api.frankfurter.dev https://api.wise.com https://www.bankofcanada.ca https://open.er-api.com; font-src 'self'; "
    "object-src 'none'; base-uri 'self'; form-action 'self';"
)
REFERRER = '<meta name="referrer" content="strict-origin-when-cross-origin">'

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""))


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def csp_directives(policy):
    out = {}
    for part in policy.split(";"):
        toks = part.split()
        if toks:
            out[toks[0].lower()] = toks[1:]
    return out


def check_pages():
    for folder in (WEB, DOCS):
        label = os.path.basename(folder)
        pages = sorted(f for f in os.listdir(folder) if f.endswith(".html"))
        check(f"{label}/ has 44 HTML pages", len(pages) == 44, f"found {len(pages)}")
        for page in pages:
            html = read(os.path.join(folder, page))
            metas = re.findall(r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]*)"', html, re.I)
            tag = f"{label}/{page}"
            if len(metas) != 1:
                check(f"{tag} has exactly one CSP meta", False, f"found {len(metas)}")
                continue
            policy = metas[0]
            d = csp_directives(policy)
            img = d.get("img-src", [])
            problems = []
            if policy.strip() != EXPECTED_CSP:
                problems.append("CSP differs from expected policy")
            if any(v in ("https:", "http:", "*") or v.startswith("https://*") for v in img):
                problems.append("wildcard in img-src")
            if "frame-ancestors" in d:
                problems.append("frame-ancestors in <meta> CSP")
            if d.get("object-src") != ["'none'"]:
                problems.append("object-src 'none' missing")
            if d.get("base-uri") != ["'self'"]:
                problems.append("base-uri 'self' missing")
            if d.get("form-action") != ["'self'"]:
                problems.append("form-action 'self' missing")
            hosts = sorted(v[len("https://"):] for v in img if v.startswith("https://"))
            if hosts != sorted(LOGO_HOSTS):
                problems.append(f"img-src hosts {hosts}")
            if REFERRER not in html:
                problems.append("referrer meta missing")
            check(f"{tag} tightened CSP + referrer meta", not problems, "; ".join(problems))


HOST_ONLY = {"vercel.json", "_headers"}


def check_sync():
    web_files = sorted(f for f in os.listdir(WEB) if f not in HOST_ONLY and os.path.isfile(os.path.join(WEB, f)))
    docs_files = sorted(f for f in os.listdir(DOCS) if os.path.isfile(os.path.join(DOCS, f)))
    check("docs/.nojekyll exists", os.path.isfile(os.path.join(DOCS, ".nojekyll")))
    check("docs/vercel.json does not exist", not os.path.exists(os.path.join(DOCS, "vercel.json")))
    check("docs/_headers does not exist", not os.path.exists(os.path.join(DOCS, "_headers")))
    check("docs/ has 67 top-level files (66 site files + .nojekyll)", len(docs_files) == 67, f"found {len(docs_files)}")
    check("web/ has 70 top-level entries (66 site files + fonts/ + data/ + vercel.json + _headers)", len(os.listdir(WEB)) == 70, f"found {len(os.listdir(WEB))}")
    expected_docs = sorted(web_files + [".nojekyll"])
    check("docs/ file list equals web/ minus vercel.json and _headers plus .nojekyll", docs_files == expected_docs,
          f"docs-only {sorted(set(docs_files) - set(expected_docs))}, web-only {sorted(set(expected_docs) - set(docs_files))}")
    mismatched = []
    for f in web_files:
        a, b = os.path.join(WEB, f), os.path.join(DOCS, f)
        if not os.path.exists(b) or open(a, "rb").read() != open(b, "rb").read():
            mismatched.append(f)
    check(f"web/ and docs/ match byte-for-byte ({len(web_files)} files)", not mismatched, ", ".join(mismatched))
    wf = sorted(os.listdir(os.path.join(WEB, "fonts"))) if os.path.isdir(os.path.join(WEB, "fonts")) else []
    df = sorted(os.listdir(os.path.join(DOCS, "fonts"))) if os.path.isdir(os.path.join(DOCS, "fonts")) else []
    font_bad = [f for f in wf if f not in df or open(os.path.join(WEB, "fonts", f), "rb").read() != open(os.path.join(DOCS, "fonts", f), "rb").read()]
    check(f"web/fonts/ and docs/fonts/ match byte-for-byte ({len(wf)} files)", wf == df and not font_bad and len(wf) >= 7, ", ".join(font_bad))
    wd = sorted(os.listdir(os.path.join(WEB, "data"))) if os.path.isdir(os.path.join(WEB, "data")) else []
    dd = sorted(os.listdir(os.path.join(DOCS, "data"))) if os.path.isdir(os.path.join(DOCS, "data")) else []
    data_bad = [f for f in wd if f not in dd or open(os.path.join(WEB, "data", f), "rb").read() != open(os.path.join(DOCS, "data", f), "rb").read()]
    check(f"web/data/ and docs/data/ match byte-for-byte ({len(wd)} files)", wd == dd and not data_bad and "gulf-rates.json" in wd and "published-rates.json" in wd, ", ".join(data_bad))


def check_logo_allowlist():
    js = read(os.path.join(WEB, "app.js"))
    m = re.search(r"var ALLOWED_LOGO_HOSTS\s*=\s*\[([^\]]*)\]", js)
    hosts = re.findall(r'"([^"]+)"', m.group(1)) if m else []
    check("app.js ALLOWED_LOGO_HOSTS equals CSP img-src hosts", sorted(hosts) == sorted(LOGO_HOSTS), f"{hosts}")
    fn = re.search(r"function safeLogoUrl\(u\)\s*\{(.*?)\n  \}", js, re.S)
    body = fn.group(1) if fn else ""
    check("safeLogoUrl parses with new URL()", "new URL(" in body)
    check('safeLogoUrl requires protocol === "https:"', 'protocol !== "https:"' in body)
    check("safeLogoUrl rejects credentials in URL", "username" in body and "password" in body)
    check("safeLogoUrl requires exact allowlisted hostname", "ALLOWED_LOGO_HOSTS.indexOf(parsed.hostname)" in body)
    check("safeLogoUrl no longer accepts arbitrary https hosts", "https:\\/\\/[a-z0-9" not in js)
    check("logoBadge uses safeLogoUrl for svg and png",
          "safeLogoUrl(logo.svg)" in js and "safeLogoUrl(logo.png)" in js)
    docs_js = read(os.path.join(DOCS, "app.js"))
    check("docs/app.js carries the same allowlist", "ALLOWED_LOGO_HOSTS" in docs_js and all(h in docs_js for h in LOGO_HOSTS))


ANCHOR = re.compile(r"<a\b[^>]*>", re.I | re.S)


def check_blank_links():
    bad, total = [], 0
    files = []
    for folder in (WEB, DOCS):
        for f in sorted(os.listdir(folder)):
            if f.endswith((".html", ".js")):
                files.append(os.path.join(folder, f))
    for path in files:
        text = read(path)
        for m in ANCHOR.finditer(text):
            tag = m.group(0)
            if re.search(r"target\s*=\s*[\"']_blank[\"']", tag, re.I):
                total += 1
                rel = re.search(r"rel\s*=\s*[\"']([^\"']*)[\"']", tag, re.I)
                rels = rel.group(1).lower().split() if rel else []
                if "noopener" not in rels or "noreferrer" not in rels:
                    bad.append(f"{os.path.relpath(path, ROOT)}: {tag[:120]}")
    check(f'all {total} target="_blank" links include noopener and noreferrer', not bad and total > 0, "; ".join(bad))


SECRET_PATTERNS = {
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    "AWS access key ID": re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "Stripe live key": re.compile(r"\b[sr]k_live_[A-Za-z0-9]{20,}"),
    "GitHub fine-grained token": re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    "Google API key (AIza)": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "sk- secret key": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Telegram bot token": re.compile(r"(?<![0-9])\d{6,12}:[A-Za-z0-9_\-]{35}(?![A-Za-z0-9_\-])"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
    "personal email": re.compile(r"[A-Za-z0-9._%+\-]+@(gmail|yahoo|outlook|hotmail|icloud|proton|protonmail)\.[a-z.]+", re.I),
}


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        return [p.decode() for p in out.split(b"\0") if p]
    except Exception:
        files = []
        for base, dirs, names in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", ".venv", ".pw", "qa", "node_modules")]
            files += [os.path.relpath(os.path.join(base, n), ROOT) for n in names]
        return files


def check_secrets():
    files = tracked_files()
    hits = []
    for rel in files:
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            continue
        try:
            text = read(path)
        except UnicodeDecodeError:
            continue
        for label, rx in SECRET_PATTERNS.items():
            for m in rx.finditer(text):
                hits.append(f"{rel}: {label}")
    check(f"no secret patterns in {len(files)} tracked files", not hits, "; ".join(hits))
    env = [f for f in files if os.path.basename(f).startswith(".env") and not f.endswith(".env.example")]
    check("no .env files are tracked", not env, "; ".join(env))
    data = [f for f in files if f.endswith((".db", ".sqlite", ".sqlite3", ".pem", ".key"))]
    check("no database or key files are tracked", not data, "; ".join(data))


def check_hardening():
    reqs = [l.strip() for l in read(os.path.join(ROOT, "bot", "requirements.txt")).splitlines()]
    logical = []
    buf = ""
    for l in reqs:
        if not l or l.startswith("#"):
            continue
        buf = (buf + " " + l).strip() if buf else l
        if buf.endswith("\\"):
            buf = buf[:-1].strip()
            continue
        logical.append(buf)
        buf = ""
    if buf:
        logical.append(buf)
    loose = [l for l in logical if "==" not in l]
    unhashed = [l.split()[0] for l in logical if "--hash=sha256:" not in l]
    check("every bot requirement is pinned exactly", not loose, "; ".join(loose))
    check("every bot requirement is hash-pinned", logical and not unhashed, "; ".join(unhashed))
    dockerfile = read(os.path.join(ROOT, "bot", "Dockerfile"))
    check("Dockerfile runs as a non-root user", "\nUSER 10001:10001\n" in dockerfile)
    check("Dockerfile pins the base image by sha256 digest",
          re.search(r"^FROM python:3\.12-slim@sha256:[0-9a-f]{64}\s*$", dockerfile, re.M) is not None)
    check("bot/.dockerignore exists", os.path.isfile(os.path.join(ROOT, "bot", ".dockerignore")))


def check_vercel():
    path = os.path.join(WEB, "vercel.json")
    try:
        cfg = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        check("web/vercel.json is valid JSON", False, str(e))
        return
    check("web/vercel.json is valid JSON", True)
    headers = {}
    for rule in cfg.get("headers", []):
        for h in rule.get("headers", []):
            headers[h.get("key", "").lower()] = h.get("value", "")
    csp = headers.get("content-security-policy", "")
    d = csp_directives(csp)
    check("vercel.json CSP matches tightened meta CSP", csp.replace(" frame-ancestors 'none'", "").strip() == EXPECTED_CSP, csp)
    check("vercel.json CSP has frame-ancestors 'none'", d.get("frame-ancestors") == ["'none'"])
    required = {
        "x-frame-options": "DENY",
        "strict-transport-security": "max-age=31536000; includeSubDomains",
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin-when-cross-origin",
        "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    }
    for key, value in required.items():
        check(f"vercel.json {key}: {value}", headers.get(key) == value, headers.get(key, "missing"))


def check_cloudflare_headers():
    path = os.path.join(WEB, "_headers")
    check("web/_headers exists", os.path.isfile(path))
    if not os.path.isfile(path):
        return
    headers = {}
    for line in read(path).splitlines():
        if not line.strip() or line.strip().startswith("#") or not line[:1].isspace():
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    vercel = {}
    try:
        cfg = json.load(open(os.path.join(WEB, "vercel.json"), encoding="utf-8"))
        for rule in cfg.get("headers", []):
            for h in rule.get("headers", []):
                vercel[h.get("key", "").lower()] = h.get("value", "")
    except Exception as e:
        check("web/_headers can be compared with vercel.json", False, str(e))
        return
    check("web/_headers matches vercel.json headers", headers == vercel,
          f"headers-only {sorted(set(headers) - set(vercel))}, vercel-only {sorted(set(vercel) - set(headers))}, "
          + ", ".join(k for k in headers if k in vercel and headers[k] != vercel[k]))
    csp = headers.get("content-security-policy", "")
    d = csp_directives(csp)
    check("_headers CSP has frame-ancestors 'none'", d.get("frame-ancestors") == ["'none'"])
    required = {
        "x-frame-options": "DENY",
        "strict-transport-security": "max-age=31536000; includeSubDomains",
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin-when-cross-origin",
        "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    }
    for key, value in required.items():
        check(f"_headers {key}: {value}", headers.get(key) == value, headers.get(key, "missing"))


def main():
    check_pages()
    check_sync()
    check_logo_allowlist()
    check_blank_links()
    check_secrets()
    check_vercel()
    check_cloudflare_headers()
    check_hardening()
    failed = [r for r in results if not r[1]]
    print(f"\nverify_security.py: {len(results) - len(failed)}/{len(results)} checks passed - {'PASS' if not failed else 'FAIL'}")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
