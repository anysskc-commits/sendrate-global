"""SendRate Telegram alert bot (python-telegram-bot v21+, async).

Commands: /start /rates /alert /myalerts /deletedata /help /stats (admin only)
Jobs: alert check every 30 minutes; daily channel summaries (default 08:00 Nepal time).
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import time as monotonic_clock
from datetime import datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, TelegramError
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

import rates as R
from db import MAX_ACTIVE_ALERTS_PER_USER, AlertLimitError, Database
from ratelimit import RateLimiter

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
TOKEN_RE = re.compile(r"[0-9]{6,12}:[A-Za-z0-9_-]{30,}")


def redact(text: object) -> str:
    """Removes anything shaped like a bot token (library errors can contain request URLs)."""
    return TOKEN_RE.sub("[REDACTED]", str(text))


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


logging.basicConfig(format=LOG_FORMAT, level=logging.INFO)
for _handler in logging.getLogger().handlers:
    _handler.setFormatter(RedactingFormatter(LOG_FORMAT))
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("sendrate")

ASK_TARGET = 1
# Target-rate formats (ASCII digits only):
#   150, 149.50            plain number, dot decimal
#   1,500  12,345  1,500.25  thousands-separator commas (groups of exactly 3 digits)
#   149,5  149,50          decimal comma (a single comma followed by 1-2 digits)
PLAIN_RE = re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,6})?")
GROUPED_RE = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,6})?")
DECIMAL_COMMA_RE = re.compile(r"[0-9]{1,7},[0-9]{1,2}")
MENU_RE = re.compile(r"(?:dest|rates):(?:NPR|INR)|del:[0-9]{1,12}|myalerts")
LIMIT_MSG = "Too many requests. Please wait a minute and try again."
RATES_CACHE_SECONDS = 60.0


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env_int(name: str) -> int | None:
    v = os.environ.get(name, "").strip()
    try:
        return int(v) if v else None
    except ValueError:
        log.warning("%s is not an integer; ignoring", name)
        return None


# ---------------------------------------------------------------- validation
def parse_target(text: str) -> float | None:
    text = (text or "").strip()
    if GROUPED_RE.fullmatch(text):
        text = text.replace(",", "")  # 1,500 -> 1500 (never 1.5)
    elif DECIMAL_COMMA_RE.fullmatch(text):
        text = text.replace(",", ".")  # 149,50 -> 149.50
    elif not PLAIN_RE.fullmatch(text):
        return None  # malformed or ambiguous, e.g. 1,50,0 or 1.500,25
    if not PLAIN_RE.fullmatch(text):
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v


def parse_alert_args(args: list[str]) -> tuple[str, str, float] | str:
    """Returns (base, quote, target) or an error message."""
    usage = "Usage: /alert <FROM> <TO> <TARGET>\nExample: /alert USD NPR 149.50"
    if len(args) != 3:
        return usage
    base, quote = args[0].upper(), args[1].upper()
    shown = [a[:20] for a in args]  # keep error replies short whatever was typed
    if base not in R.SOURCES:
        return f"Unknown source currency “{shown[0]}”. Use one of: {', '.join(R.SOURCES)}.\n\n{usage}"
    if quote not in R.DESTINATIONS:
        return f"Unknown destination “{shown[1]}”. Use NPR (Nepal) or INR (India).\n\n{usage}"
    target = parse_target(args[2])
    if target is None:
        return f"“{shown[2]}” is not a valid target rate. Use a positive number, e.g. 149.50 or 1,500.\n\n{usage}"
    return base, quote, target


# ---------------------------------------------------------------- keyboards
def start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇳🇵 Nepal (NPR)", callback_data="dest:NPR"),
         InlineKeyboardButton("🇮🇳 India (INR)", callback_data="dest:INR")],
        [InlineKeyboardButton("📊 Today's Nepal rates", callback_data="rates:NPR"),
         InlineKeyboardButton("📊 Today's India rates", callback_data="rates:INR")],
        [InlineKeyboardButton("🔔 Set an alert", callback_data="alert:start"),
         InlineKeyboardButton("📋 My alerts", callback_data="myalerts")],
    ])


def source_keyboard(dest: str) -> InlineKeyboardMarkup:
    rows, row = [], []
    for s in R.SOURCES:
        row.append(InlineKeyboardButton(f"{s} → {dest}", callback_data=f"alert:{dest}:{s}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("← Back", callback_data="alert:start")])
    return InlineKeyboardMarkup(rows)


def dest_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇳🇵 To Nepal (NPR)", callback_data="alert:NPR"),
         InlineKeyboardButton("🇮🇳 To India (INR)", callback_data="alert:INR")],
    ])


WELCOME = (
    "👋 <b>Welcome to SendRate</b>\n\n"
    "Track indicative reference rates for sending money to <b>Nepal (NPR)</b> and <b>India (INR)</b>, "
    "and get a message when the rate reaches your target.\n\n"
    "Commands:\n"
    "• /rates NPR or /rates INR — today's reference rates\n"
    "• /alert USD NPR 149.50 — alert me when 1 USD reaches 149.50 NPR\n"
    "• /myalerts — view or delete your alerts\n"
    "• /deletedata — permanently delete all your stored data and alerts\n\n"
    f"🏷 All rates are <b>{R.RATE_LABEL}</b> from {R.SOURCE_LABEL}, not provider checkout quotes."
)


# ---------------------------------------------------------------- abuse protection
def classify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    q, msg = update.callback_query, update.effective_message
    data = (q.data or "") if q else ""
    text = "" if q else (getattr(msg, "text", None) or "")
    command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if command == "/deletedata" or data.startswith("deldata:"):
        return "privacy"
    if command in ("/rates", "/alert") or data.startswith(("rates:", "alert:")):
        return "costly"
    if not command and context.user_data.get("pending_pair"):
        return "costly"  # a target rate typed in the guided flow
    return "general"


async def guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Runs before every handler: private chats only, then per-user and global rate limits."""
    user, chat = update.effective_user, update.effective_chat
    if not user or not chat:
        raise ApplicationHandlerStop
    q = update.callback_query
    if chat.type != "private":
        # Alerts are personal, and in a group anyone could tap another person's buttons.
        if q:
            await q.answer("Please message the bot privately.")
        raise ApplicationHandlerStop
    limiter: RateLimiter = context.application.bot_data["limiter"]
    if limiter.allow(user.id, classify(update, context)):
        return
    warn = limiter.should_warn(user.id)
    if q:
        await q.answer(LIMIT_MSG if warn else None)
    elif warn and update.effective_message:
        await update.effective_message.reply_text(LIMIT_MSG)
    raise ApplicationHandlerStop


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # The update itself is deliberately not logged (it holds user IDs and message text).
    log.error("handler failed: %s: %s", type(context.error).__name__, redact(context.error))


# ---------------------------------------------------------------- helpers
def db_of(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["db"]


def touch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u, c = update.effective_user, update.effective_chat
    if u and c:
        db_of(context).touch_user(u.id, c.id, u.username)


async def reply(update: Update, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    elif update.effective_message:
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


_rates_cache: tuple[float, dict] | None = None


async def rates_text(dest: str) -> str:
    """Successful results are reused for a minute so users cannot amplify load on the API."""
    global _rates_cache
    now = monotonic_clock.monotonic()
    try:
        if _rates_cache and now - _rates_cache[0] < RATES_CACHE_SECONDS:
            data = _rates_cache[1]
        else:
            data = await R.fetch_all_latest()
            _rates_cache = (now, data)
    except R.RateUnavailable as exc:
        log.warning("rates unavailable: %s", exc)
        return f"⚠️ {R.UNAVAILABLE_MSG}"
    return R.format_rates_message(dest, data)


async def save_alert(update: Update, context: ContextTypes.DEFAULT_TYPE, base: str, quote: str, target: float) -> str:
    db = db_of(context)
    user, chat = update.effective_user, update.effective_chat
    try:
        alert_id = db.add_alert(user.id, chat.id, base, quote, target)
    except AlertLimitError:
        return f"You already have {MAX_ACTIVE_ALERTS_PER_USER} active alerts. Delete one with /myalerts first."
    if alert_id is None:
        return f"You already have an active alert for 1 {base} = {R.fmt_rate(target)} {quote}."
    note = ""
    try:
        current = (await R.fetch_latest_for_base(base, (quote,)))[quote]
        note = f"\n\nCurrent: 1 {base} = {R.fmt_rate(current.rate)} {quote} ({R.RATE_LABEL}, {R.fmt_date(current.date)})."
        if R.should_trigger(current.rate, target):
            note += "\nℹ️ The current reference rate is already at or above your target, so you'll be notified at the next check (within 30 minutes)."
    except R.RateUnavailable:
        note = f"\n\n({R.UNAVAILABLE_MSG} Your alert is saved and will be checked automatically.)"
    return (f"✅ Alert #{alert_id} saved: notify me when <b>1 {base} ≥ {R.fmt_rate(target)} {quote}</b> "
            f"({R.COUNTRY[quote]}).{note}")


def alerts_view(db: Database, user_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
    rows = db.list_alerts(user_id)
    if not rows:
        return ("You have no alerts yet.\nCreate one with /alert USD NPR 149.50 or tap “Set an alert” in /start.", None)
    lines = ["📋 <b>Your alerts</b>", ""]
    buttons = []
    for r in rows:
        if r["status"] == "active":
            lines.append(f"🔔 #{r['id']} 1 {r['base']} ≥ {R.fmt_rate(r['target'])} {r['quote']} — active")
        else:
            when = (r["triggered_at"] or "")[:10]
            lines.append(f"✅ #{r['id']} 1 {r['base']} ≥ {R.fmt_rate(r['target'])} {r['quote']} — triggered {when}")
        buttons.append([InlineKeyboardButton(f"🗑 Delete #{r['id']}", callback_data=f"del:{r['id']}")])
    lines += ["", f"🏷 Alerts use the {R.RATE_LABEL} ({R.SOURCE_LABEL}), checked every 30 minutes."]
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


# ---------------------------------------------------------------- handlers
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    touch(update, context)
    await update.effective_message.reply_text(WELCOME, parse_mode=ParseMode.HTML, reply_markup=start_keyboard())


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    touch(update, context)
    await update.effective_message.reply_text(WELCOME, parse_mode=ParseMode.HTML, reply_markup=start_keyboard())


async def cmd_rates(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    touch(update, context)
    dest = (context.args[0].upper() if context.args else "NPR")
    if dest in ("NEPAL",):
        dest = "NPR"
    if dest in ("INDIA",):
        dest = "INR"
    if dest not in R.DESTINATIONS:
        await update.effective_message.reply_text("Usage: /rates NPR or /rates INR")
        return
    await update.effective_message.reply_text(await rates_text(dest), parse_mode=ParseMode.HTML)


async def cmd_alert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    touch(update, context)
    if not context.args:
        await update.effective_message.reply_text("Where should the money be sent?", reply_markup=dest_keyboard())
        return ConversationHandler.END
    parsed = parse_alert_args(list(context.args))
    if isinstance(parsed, str):
        await update.effective_message.reply_text(parsed)
        return ConversationHandler.END
    base, quote, target = parsed
    await update.effective_message.reply_text(await save_alert(update, context, base, quote, target),
                                              parse_mode=ParseMode.HTML)
    return ConversationHandler.END


async def cmd_myalerts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    touch(update, context)
    text, markup = alerts_view(db_of(context), update.effective_user.id)
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    admin = env_int("ADMIN_USER_ID")
    if admin is None or update.effective_user.id != admin:
        await update.effective_message.reply_text("This command is for the SendRate admin only.")
        return
    s = db_of(context).stats()
    np_, in_ = s["by_country"]["NPR"], s["by_country"]["INR"]
    text = (
        "📈 <b>SendRate stats</b>\n\n"
        f"Total users: <b>{s['total_users']}</b>\n"
        f"Genuinely active alert users (30-day gate): <b>{s['active_alert_users']}</b> / 200\n\n"
        f"🇳🇵 Nepal (NPR): {np_['active']} active alerts, {np_['triggered']} triggered, {np_['active_users']} active alert users\n"
        f"🇮🇳 India (INR): {in_['active']} active alerts, {in_['triggered']} triggered, {in_['active_users']} active alert users\n\n"
        "Active alert user = has at least one alert still active, or one triggered in the last 30 days."
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


def delete_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🗑 Yes, delete all my data", callback_data="deldata:yes"),
        InlineKeyboardButton("Cancel", callback_data="deldata:no"),
    ]])


async def cmd_deletedata(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/deletedata asks for confirmation; nothing is deleted until the user taps the confirm button."""
    await update.effective_message.reply_text(
        "⚠️ <b>Delete all your SendRate data?</b>\n\n"
        "This permanently deletes your stored user record (Telegram user ID, chat ID, username if set, "
        "first/last seen) and every alert you created. This cannot be undone.",
        parse_mode=ParseMode.HTML,
        reply_markup=delete_confirm_keyboard(),
    )


async def cb_deletedata(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    if (q.data or "") == "deldata:yes":
        res = db_of(context).delete_user_data(update.effective_user.id)
        context.user_data.clear()
        if res["alerts"] or res["users"]:
            text = (f"✅ Deleted. Your user record and {res['alerts']} alert(s) have been permanently removed from SendRate. "
                    "Send /start if you want to use the bot again.")
        else:
            text = "✅ Nothing to delete: SendRate holds no stored data for your Telegram ID."
        await q.edit_message_text(text)
    else:
        await q.edit_message_text("Cancelled. Your data was not deleted.")


# guided alert flow via buttons
async def cb_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    touch(update, context)
    data = q.data or ""
    if not MENU_RE.fullmatch(data):
        return  # callback data comes from the client and is not trusted
    if data.startswith("dest:"):
        dest = data.split(":")[1]
        await q.edit_message_text(
            f"{R.FLAG[dest]} <b>{R.COUNTRY[dest]} ({dest})</b>\nChoose an option:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📊 Today's rates", callback_data=f"rates:{dest}")],
                [InlineKeyboardButton("🔔 Set an alert", callback_data=f"alert:{dest}")],
                [InlineKeyboardButton("📋 My alerts", callback_data="myalerts")],
            ]),
        )
    elif data.startswith("rates:"):
        dest = data.split(":")[1]
        await q.edit_message_text(await rates_text(dest), parse_mode=ParseMode.HTML,
                                  reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔔 Set an alert", callback_data=f"alert:{dest}")]]))
    elif data == "myalerts":
        text, markup = alerts_view(db_of(context), update.effective_user.id)
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    elif data.startswith("del:"):
        alert_id = int(data.split(":")[1])
        ok = db_of(context).delete_alert(alert_id, update.effective_user.id)
        text, markup = alerts_view(db_of(context), update.effective_user.id)
        prefix = f"🗑 Alert #{alert_id} deleted.\n\n" if ok else "That alert was already removed.\n\n"
        await q.edit_message_text(prefix + text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def cb_alert_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    touch(update, context)
    await q.edit_message_text("Where should the money be sent?", reply_markup=dest_keyboard())
    return ConversationHandler.END


async def cb_alert_dest(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    dest = (q.data or "").split(":")[1]
    if dest not in R.DESTINATIONS:
        return ConversationHandler.END
    await q.edit_message_text(f"Which currency are you sending to {R.COUNTRY[dest]}?", reply_markup=source_keyboard(dest))
    return ConversationHandler.END


async def cb_alert_pair(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    _, dest, src = (q.data or "").split(":")
    if dest not in R.DESTINATIONS or src not in R.SOURCES:
        return ConversationHandler.END
    context.user_data["pending_pair"] = (src, dest)
    await q.edit_message_text(
        f"Send me your target rate for <b>1 {src} → {dest}</b>.\nExample: <code>149.50</code>\n\nSend /cancel to stop.",
        parse_mode=ParseMode.HTML,
    )
    return ASK_TARGET


async def got_target(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pair = context.user_data.get("pending_pair")
    if not pair:
        return ConversationHandler.END
    target = parse_target(update.effective_message.text or "")
    if target is None:
        await update.effective_message.reply_text("Please send a positive number, e.g. 149.50 or 1,500, or /cancel.")
        return ASK_TARGET
    src, dest = pair
    context.user_data.pop("pending_pair", None)
    touch(update, context)
    await update.effective_message.reply_text(await save_alert(update, context, src, dest, target), parse_mode=ParseMode.HTML)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("pending_pair", None)
    await update.effective_message.reply_text("Cancelled.")
    return ConversationHandler.END


# ---------------------------------------------------------------- jobs
_check_lock = asyncio.Lock()


async def check_alerts(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Runs one alert check at a time, so overlapping runs can never deliver the same alert twice."""
    if _check_lock.locked():
        log.info("alert check skipped: previous check still running")
        return
    async with _check_lock:
        await _check_alerts(context)


async def _check_alerts(context: ContextTypes.DEFAULT_TYPE) -> None:
    db: Database = context.application.bot_data["db"]
    alerts = db.active_alerts()
    if not alerts:
        return
    bases = sorted({a["base"] for a in alerts})
    latest: dict[str, dict[str, R.Rate]] = {}
    async with httpx.AsyncClient(headers={"User-Agent": "SendRate/1.0"}) as client:
        for base in bases:  # one request per base currency
            try:
                latest[base] = await R.fetch_latest_for_base(base, R.DESTINATIONS, client)
            except R.RateUnavailable as exc:
                log.warning("alert check: %s rates unavailable: %s", base, exc)
    sent = 0
    retried = 0
    for a in alerts:
        cur = latest.get(a["base"], {}).get(a["quote"])
        if cur is None or not R.should_trigger(cur.rate, a["target"]):
            continue
        if not db.is_active(a["id"]):
            continue  # deleted (for example by /deletedata) while this check was running
        # Deliver first; the alert is marked triggered only after Telegram confirms delivery,
        # so a temporary Telegram/network failure never loses the alert.
        text = (
            f"🔔 <b>Rate alert #{a['id']}</b>\n\n"
            f"1 {a['base']} = <b>{R.fmt_rate(cur.rate)}</b> {a['quote']}\n"
            f"Your target: {R.fmt_rate(a['target'])} {a['quote']}\n\n"
            f"🏷 {R.RATE_LABEL} · Source: {R.SOURCE_LABEL} · Rate date: {R.fmt_date(cur.date)}\n"
            "Indicative only — confirm the final rate and fees with your provider.\n\n"
            "Set another alert with /alert."
        )
        try:
            await context.bot.send_message(a["chat_id"], text, parse_mode=ParseMode.HTML)
        except Forbidden:
            db.mark_blocked(a["id"], cur.rate)
            log.info("bot blocked by user; alert %s closed as blocked", a["id"])
            continue
        except Exception as exc:  # TelegramError or network failure: keep the alert active and retry next check
            db.record_delivery_failure(a["id"], redact(f"{type(exc).__name__}: {exc}"))
            retried += 1
            log.warning("could not deliver alert %s (will retry next check): %s", a["id"], exc)
            continue
        if db.mark_triggered(a["id"], cur.rate):
            sent += 1
    log.info("alert check done: %s active, %s notified, %s pending retry", len(alerts), sent, retried)


async def daily_summary(context: ContextTypes.DEFAULT_TYPE) -> None:
    db: Database = context.application.bot_data["db"]
    tz = context.application.bot_data["tz"]
    today = datetime.now(tz).date().isoformat()
    channels = {"NPR": os.environ.get("NEPAL_CHANNEL_ID", "").strip(),
                "INR": os.environ.get("INDIA_CHANNEL_ID", "").strip()}
    site = os.environ.get("SITE_URL", "").strip() or None
    pending = {d: c for d, c in channels.items() if c and db.get_job_date(f"daily_{d}") != today}
    if not pending:
        return
    try:
        data = await R.fetch_all_latest()
    except R.RateUnavailable as exc:
        # Never post stale or guessed numbers. Retry is left to the next scheduled run.
        log.warning("daily summary skipped, rates unavailable: %s", exc)
        return
    for dest, channel in pending.items():
        try:
            await context.bot.send_message(channel, R.format_daily_summary(dest, data, site), parse_mode=ParseMode.HTML)
            db.set_job_date(f"daily_{dest}", today)
            log.info("posted daily %s summary to %s", dest, channel)
        except TelegramError as exc:
            log.error("daily %s summary failed: %s", dest, exc)


async def catchup_daily(context: ContextTypes.DEFAULT_TYPE) -> None:
    """If the bot starts after today's summary time, post it once (job_log prevents duplicates)."""
    tz = context.application.bot_data["tz"]
    if datetime.now(tz).time() >= context.application.bot_data["summary_time"]:
        await daily_summary(context)


async def purge_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    removed = context.application.bot_data["db"].purge_expired()
    log.info("retention purge: %s alerts, %s user records removed", removed["alerts"], removed["users"])


def build_app(token: str, db_path: str) -> Application:
    tz_name = os.environ.get("SUMMARY_TIMEZONE", "Asia/Kathmandu").strip() or "Asia/Kathmandu"
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        log.warning("unknown SUMMARY_TIMEZONE %s; using Asia/Kathmandu", tz_name)
        tz = ZoneInfo("Asia/Kathmandu")
    try:
        hh, mm = (int(x) for x in os.environ.get("SUMMARY_TIME", "08:00").split(":"))
        summary_time = time(hh, mm, tzinfo=tz)
    except ValueError:
        summary_time = time(8, 0, tzinfo=tz)

    app = Application.builder().token(token).build()
    app.bot_data["db"] = Database(db_path)
    app.bot_data["tz"] = tz
    app.bot_data["summary_time"] = summary_time.replace(tzinfo=None)
    app.bot_data["limiter"] = RateLimiter()
    app.add_handler(TypeHandler(Update, guard), group=-1)
    app.add_error_handler(on_error)

    guided = ConversationHandler(
        entry_points=[CallbackQueryHandler(cb_alert_pair, pattern=r"^alert:(NPR|INR):(USD|GBP|AUD|CAD|EUR|AED)$")],
        states={ASK_TARGET: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_target)]},
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )
    app.add_handler(guided)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("rates", cmd_rates))
    app.add_handler(CommandHandler("alert", cmd_alert))
    app.add_handler(CommandHandler("myalerts", cmd_myalerts))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("deletedata", cmd_deletedata))
    app.add_handler(CallbackQueryHandler(cb_deletedata, pattern=r"^deldata:(yes|no)$"))
    app.add_handler(CallbackQueryHandler(cb_alert_start, pattern=r"^alert:start$"))
    app.add_handler(CallbackQueryHandler(cb_alert_dest, pattern=r"^alert:(NPR|INR)$"))
    app.add_handler(CallbackQueryHandler(cb_menu, pattern=r"^((dest|rates|del):|myalerts$)"))

    jq = app.job_queue
    if jq is None:
        raise RuntimeError("JobQueue missing. Install with: pip install 'python-telegram-bot[job-queue]'")
    jq.run_repeating(check_alerts, interval=30 * 60, first=20, name="check_alerts")
    jq.run_daily(daily_summary, time=summary_time, name="daily_summary")
    jq.run_once(catchup_daily, when=60, name="catchup_daily")
    jq.run_repeating(purge_job, interval=24 * 60 * 60, first=90, name="purge")
    return app


def main() -> None:
    load_dotenv()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    db_path = os.environ.get("DB_PATH", "data/sendrate.db")
    app = build_app(token, db_path)
    log.info("SendRate bot starting")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
