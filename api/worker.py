"""Background job: refresh data, check email alerts, clean up. Runs every 30 minutes.

  python -m api.worker          keep running
  python -m api.worker --once   one pass (for cron or a scheduled container)
"""
from __future__ import annotations

import argparse
import logging
import time
import urllib.parse

from api import feeds, mailer, settings
from api.cache import fetch_json_with_retry
from api.store import Store, iso

INTERVAL = 30 * 60
log = logging.getLogger("sendrate.worker")


def reference_rates(pairs, opener=None) -> dict:
    """{(base, quote): (rate, date)} from Frankfurter. One request per base currency."""
    out, by_base = {}, {}
    for base, quote in pairs:
        by_base.setdefault(base, set()).add(quote)
    for base, quotes in by_base.items():
        url = "https://api.frankfurter.dev/v2/rates?" + urllib.parse.urlencode({"base": base, "quotes": ",".join(sorted(quotes))})
        for row in fetch_json_with_retry(url, timeout=10.0, opener=opener):
            if row.get("quote") in quotes and isinstance(row.get("rate"), (int, float)) and row["rate"] > 0:
                out[(base, row["quote"])] = (float(row["rate"]), str(row.get("date", "")))
    return out


def check_alerts(store: Store, opener=None, send=mailer.send) -> dict:
    """Email every alert whose target is met. An alert only becomes 'triggered' after the mail server accepts the message."""
    alerts, result = store.active_alerts(), {"checked": 0, "sent": 0, "noRate": 0, "failed": 0}
    refs = {}
    for base in {a["base"] for a in alerts if a["kind"] == "reference"}:
        try:
            refs.update(reference_rates({(a["base"], a["quote"]) for a in alerts if a["kind"] == "reference" and a["base"] == base}, opener))
        except Exception as exc:  # noqa: BLE001 - one currency failing must not stop the others
            store.failure("reference rate", f"{base}: {type(exc).__name__}")
    manual = store.public_rates()
    for a in alerts:
        if a["kind"] == "reference":
            found = refs.get((a["base"], a["quote"]))
            rate, detail = (found[0], f"Market reference rate dated {found[1]}. It is not a transfer quote.") if found else (None, "")
        else:
            e = feeds.best_rate(a["send_country"], a["base"], a["quote"], manual)
            rate = e["rate"] if e else None
            detail = f"{e['provider']} publishes this rate at {e['sourceUrl']}. Fees are not included: check them before you send." if e else ""
        if rate is None:
            result["noRate"] += 1
            continue
        result["checked"] += 1
        if not (rate >= a["target"] if a["direction"] == "above" else rate <= a["target"]):
            continue
        manage = mailer.manage_url(a["subscriber_id"])
        text = (f"1 {a['base']} = {rate:g} {a['quote']}\n\nYour alert was for {mailer.describe(a)}.\n{detail}\n\n"
                f"Compare providers: {settings.site_url()}\n\nThis alert has now ended. See or delete your alerts: {manage}\n")
        try:
            send(a["email"], f"{a['base']} to {a['quote']} reached {rate:g}", text, manage)
        except Exception as exc:  # noqa: BLE001 - stays active and is retried on the next pass
            result["failed"] += 1
            store.mark_failed(a["id"], type(exc).__name__)
            store.failure("email", f"alert {a['id']}: {type(exc).__name__}")
            continue
        store.mark_triggered(a["id"], rate)
        result["sent"] += 1
    return result


def run_once(store: Store, opener=None, send=mailer.send) -> dict:
    failed = feeds.refresh(opener)
    for name in failed:
        store.failure("data file", name)
    result = check_alerts(store, opener, send) if settings.email_ready() else {"skipped": "email is not configured"}
    store.purge()
    store.set_state("worker_last_run", iso())
    summary = "Email is not configured, so no alerts were checked" if "skipped" in result else "{sent} sent, {checked} checked, {noRate} without a rate, {failed} not delivered".format(**result)
    store.set_state("worker_last_result", f"{summary}. Data files that failed: {', '.join(failed) or 'none'}.")
    log.info("pass finished: %s, data files failed: %s", result, failed)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = Store(settings.db_path())
    while True:
        started = time.monotonic()
        try:
            run_once(store)
        except Exception:
            log.exception("pass failed")
            if args.once:
                raise
        if args.once:
            return
        time.sleep(max(60, INTERVAL - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
