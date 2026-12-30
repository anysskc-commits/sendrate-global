#!/usr/bin/env python3
"""Administrator approval registry and enforcement for SendRate provider sources.

New provider sources and modifications to existing source configurations (provider
name, country/currencies, URL, fetch endpoint, or rate kind) require explicit
administrator approval before their rates can be published publicly.

Routine 30-minute refreshes for already-approved, unchanged sources continue
automatically without manual intervention.
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "config" / "approved-sources.json"
WEB_MIRROR = ROOT / "web" / "data" / "approved-sources.json"
DOCS_MIRROR = ROOT / "docs" / "data" / "approved-sources.json"
UTC = dt.timezone.utc

POLICY_TEXT = (
    "New provider sources and changes to existing source URLs or configurations "
    "require administrator approval before appearing publicly. Routine 30-minute "
    "refreshes from already-approved sources run automatically."
)


def _iso(now=None):
    t = now or dt.datetime.now(UTC)
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def source_descriptor(source):
    """Return the canonical config fields hashed to detect source modifications."""
    desc = {
        "id": str(source["id"]),
        "provider": str(source.get("provider", "")),
        "url": str(source.get("url", "")),
        "kind": str(source.get("kind", "")),
    }
    if "country" in source:
        desc["country"] = str(source["country"])
    if "currencies" in source:
        desc["currencies"] = sorted(str(c) for c in source["currencies"])
    if "fetch" in source:
        desc["fetch"] = str(source["fetch"])
    return desc


def config_hash(source):
    payload = json.dumps(source_descriptor(source), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def all_code_sources():
    """Collect every configured source from fetch_gulf_rates and fetch_published_rates."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_gulf_rates as G  # noqa: E402
    import fetch_published_rates as P  # noqa: E402

    out = {}
    for s in G.SOURCES:
        out[s["id"]] = s
    for s in P.SOURCES:
        out[s["id"]] = s
    return out


def empty_registry(now=None, actor="anysskc-commits"):
    return {
        "schema": 1,
        "updatedAt": _iso(now),
        "updatedBy": actor,
        "policy": POLICY_TEXT,
        "approved": {},
        "pending": {},
        "rejected": {},
    }


def load_registry(path=REGISTRY_PATH):
    p = Path(path)
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError(f"Invalid approval registry schema in {p}")
    for section in ("approved", "pending", "rejected"):
        if not isinstance(data.get(section), dict):
            raise ValueError(f"Missing or invalid '{section}' map in {p}")
    return data


def save_registry(registry, path=REGISTRY_PATH, mirrors=(WEB_MIRROR, DOCS_MIRROR)):
    text = json.dumps(registry, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    for target in (Path(path), *(Path(m) for m in mirrors)):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def check_source(source, registry):
    """Check whether a source is approved for public publishing.

    Returns (status, reason) where status is 'approved', 'rejected', or 'pending'.
    """
    if registry is None:
        return "approved", None
    sid = source["id"]
    chash = config_hash(source)
    if sid in registry.get("rejected", {}):
        return "rejected", registry["rejected"][sid].get("note") or "rejected_by_admin"
    rec = registry.get("approved", {}).get(sid)
    if not rec or rec.get("status") != "approved":
        return "pending", "new_source"
    if rec.get("configHash") != chash:
        return "pending", f"config_modified (approved={rec.get('configHash')}, current={chash})"
    return "approved", None


def filter_approved_sources(sources, registry, log=print):
    """Split sources into (approved_sources, quarantined_records)."""
    if registry is None:
        return list(sources), []
    ok, quarantined = [], []
    for s in sources:
        status, reason = check_source(s, registry)
        if status == "approved":
            ok.append(s)
        else:
            rec = {
                "id": s["id"],
                "provider": s.get("provider", ""),
                "status": status,
                "reason": reason,
                "configHash": config_hash(s),
            }
            quarantined.append(rec)
            log(f"approval quarantine [{status}] {s['id']}: {reason}")
    return ok, quarantined


def make_record(source, status, actor, note="", now=None):
    desc = source_descriptor(source)
    rec = {
        "id": desc["id"],
        "provider": desc["provider"],
        "url": desc["url"],
        "kind": desc["kind"],
        "configHash": config_hash(source),
        "status": status,
        "updatedAt": _iso(now),
        "updatedBy": actor,
        "note": note,
    }
    if "country" in desc:
        rec["country"] = desc["country"]
    if "currencies" in desc:
        rec["currencies"] = desc["currencies"]
    return rec


def cmd_init(args):
    sources = all_code_sources()
    now = dt.datetime.now(UTC)
    reg = empty_registry(now=now, actor=args.by)
    for sid, s in sorted(sources.items()):
        reg["approved"][sid] = make_record(
            s, "approved", args.by, args.note or "Grandfathered active source", now=now
        )
    save_registry(reg, path=args.registry, mirrors=() if args.no_mirror else (WEB_MIRROR, DOCS_MIRROR))
    print(f"Initialized {args.registry} with {len(reg['approved'])} approved sources.")
    return 0


def cmd_scan(args):
    reg = load_registry(args.registry) or empty_registry(actor=args.by)
    sources = all_code_sources()
    now = dt.datetime.now(UTC)
    found = 0
    for sid, s in sorted(sources.items()):
        status, reason = check_source(s, reg)
        if status == "pending":
            reg["pending"][sid] = make_record(s, "pending", args.by, reason or "Needs admin review", now=now)
            found += 1
        elif status == "approved" and sid in reg["pending"]:
            del reg["pending"][sid]
    reg["updatedAt"] = _iso(now)
    reg["updatedBy"] = args.by
    save_registry(reg, path=args.registry, mirrors=() if args.no_mirror else (WEB_MIRROR, DOCS_MIRROR))
    print(f"Scan complete: {len(reg['approved'])} approved, {len(reg['pending'])} pending ({found} detected), {len(reg['rejected'])} rejected.")
    return 0


def cmd_approve(args):
    reg = load_registry(args.registry)
    if reg is None:
        print(f"Registry not found: {args.registry}", file=sys.stderr)
        return 1
    sources = all_code_sources()
    sid = args.source_id.strip()
    if sid not in sources:
        print(f"Unknown source id '{sid}'. Known IDs: {', '.join(sorted(sources))}", file=sys.stderr)
        return 1
    now = dt.datetime.now(UTC)
    reg["approved"][sid] = make_record(sources[sid], "approved", args.by, args.note or "Approved by administrator", now=now)
    reg["pending"].pop(sid, None)
    reg["rejected"].pop(sid, None)
    reg["updatedAt"] = _iso(now)
    reg["updatedBy"] = args.by
    save_registry(reg, path=args.registry, mirrors=() if args.no_mirror else (WEB_MIRROR, DOCS_MIRROR))
    print(f"APPROVED {sid} ({sources[sid]['provider']}) hash={reg['approved'][sid]['configHash']} by {args.by}")
    return 0


def cmd_reject(args):
    reg = load_registry(args.registry)
    if reg is None:
        print(f"Registry not found: {args.registry}", file=sys.stderr)
        return 1
    sources = all_code_sources()
    sid = args.source_id.strip()
    now = dt.datetime.now(UTC)
    if sid in sources:
        rec = make_record(sources[sid], "rejected", args.by, args.note or "Rejected by administrator", now=now)
    elif sid in reg["approved"]:
        rec = {**reg["approved"][sid], "status": "rejected", "updatedAt": _iso(now), "updatedBy": args.by, "note": args.note or "Rejected by administrator"}
    elif sid in reg["pending"]:
        rec = {**reg["pending"][sid], "status": "rejected", "updatedAt": _iso(now), "updatedBy": args.by, "note": args.note or "Rejected by administrator"}
    else:
        print(f"Unknown source id '{sid}'.", file=sys.stderr)
        return 1
    reg["rejected"][sid] = rec
    reg["approved"].pop(sid, None)
    reg["pending"].pop(sid, None)
    reg["updatedAt"] = _iso(now)
    reg["updatedBy"] = args.by
    save_registry(reg, path=args.registry, mirrors=() if args.no_mirror else (WEB_MIRROR, DOCS_MIRROR))
    print(f"REJECTED {sid} by {args.by}")
    return 0


def cmd_list(args):
    reg = load_registry(args.registry)
    if reg is None:
        print("No approval registry found.")
        return 1
    sources = all_code_sources()
    print(f"Approval registry updated {reg['updatedAt']} by {reg['updatedBy']}")
    print(f"Approved ({len(reg['approved'])}): {', '.join(sorted(reg['approved'])) or 'none'}")
    print(f"Pending  ({len(reg['pending'])}): {', '.join(sorted(reg['pending'])) or 'none'}")
    print(f"Rejected ({len(reg['rejected'])}): {', '.join(sorted(reg['rejected'])) or 'none'}")
    drift = []
    for sid, s in sorted(sources.items()):
        st, reason = check_source(s, reg)
        if st != "approved":
            drift.append(f"  - {sid}: [{st}] {reason}")
    if drift:
        print("Sources currently quarantined by policy:")
        print("\n".join(drift))
    else:
        print("All configured code sources are currently approved and match their approved config hash.")
    return 0


def cmd_verify(args):
    reg = load_registry(args.registry)
    if reg is None:
        print(f"FAIL: missing {args.registry}", file=sys.stderr)
        return 1
    raw = Path(args.registry).read_text(encoding="utf-8")
    if not args.no_mirror:
        for m in (WEB_MIRROR, DOCS_MIRROR):
            if not m.exists():
                print(f"FAIL: missing mirror {m}", file=sys.stderr)
                return 1
            if m.read_text(encoding="utf-8") != raw:
                print(f"FAIL: mirror {m} differs from {args.registry}", file=sys.stderr)
                return 1
    print(f"PASS: approval registry valid ({len(reg['approved'])} approved, {len(reg['pending'])} pending, {len(reg['rejected'])} rejected) and synced.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--registry", default=str(REGISTRY_PATH), help="Path to approved-sources.json")
    ap.add_argument("--by", default="anysskc-commits", help="Administrator username")
    ap.add_argument("--note", default="", help="Approval or rejection note")
    ap.add_argument("--no-mirror", action="store_true", help="Do not sync web/ and docs/ mirrors")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="Bootstrap registry grandfathering active sources")
    sub.add_parser("list", help="List approved, pending, rejected, and quarantined sources")
    sub.add_parser("scan", help="Scan code sources and queue unapproved/modified ones as pending")
    p_app = sub.add_parser("approve", help="Approve a provider source by ID")
    p_app.add_argument("source_id")
    p_rej = sub.add_parser("reject", help="Reject (quarantine) a provider source by ID")
    p_rej.add_argument("source_id")
    sub.add_parser("verify", help="Verify registry schema and web/docs sync")
    args = ap.parse_args(argv)
    return {
        "init": cmd_init,
        "list": cmd_list,
        "scan": cmd_scan,
        "approve": cmd_approve,
        "reject": cmd_reject,
        "verify": cmd_verify,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
