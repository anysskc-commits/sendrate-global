# SendRate Telegram alert bot

Async Telegram bot (python-telegram-bot v21+) that serves **Indicative Market Rate (Reference)** values from Frankfurter API v2 and sends target-rate alerts. Rates are never hardcoded: if Frankfurter is unavailable the bot replies "Live rate temporarily unavailable — please retry" and the daily channel post is skipped rather than posting an old or guessed number.

## Commands

| Command | What it does |
| --- | --- |
| `/start` | Welcome message with buttons: Nepal (NPR), India (INR), today's rates, set an alert, my alerts |
| `/rates [NPR\|INR]` | Live indicative rates for USD, GBP, AUD, CAD, EUR, AED into NPR or INR, with rate date and label |
| `/alert <FROM> <TO> <TARGET>` | e.g. `/alert USD NPR 149.50`. Validates the pair and target and saves to SQLite. `/alert` with no arguments starts the guided button flow |
| `/myalerts` | Lists active and triggered alerts with delete buttons |
| `/deletedata` | Asks for confirmation, then permanently deletes your stored user record and all your alerts |
| `/stats` | Admin only (`ADMIN_USER_ID`): total users, genuinely active alert users (200-user gate), alerts by country |
| `/cancel` | Cancels the guided alert flow |

## Security and data retention

- Personal commands work in private chats only.
- Per user and per minute: 20 interactions, of which 6 may call the rate API; `/deletedata` has its own limit.
- `/myalerts` deletion and `/deletedata` remove rows permanently. A daily job removes triggered or blocked alerts after 90 days, and user records with no alerts after 365 days of inactivity. The `/stats` "triggered" count therefore covers the last 90 days.
- Backups or volume snapshots are outside these deletions; expire them yourself.

## Scheduled jobs

- **Every 30 minutes:** fetches Frankfurter v2 once per source currency that has active alerts, notifies users when `current_rate >= target_rate`. An alert is marked triggered **only after** Telegram confirms delivery. A transient Telegram/network error leaves the alert active, records the failed attempt (`delivery_attempts`, `last_delivery_error`) and retries at the next check; if the user blocked the bot (`Forbidden`) the alert is closed as `blocked` so it is not retried forever. Checks never overlap, so an alert is not delivered twice.
- **Daily summary (default 08:00 Asia/Kathmandu):** posts one forwardable summary to `NEPAL_CHANNEL_ID` and one to `INDIA_CHANNEL_ID` if set. A small job log prevents duplicate posts after a restart; if the bot starts after the summary time it posts once.

## Active alert user definition (Go/No-Go gate)

A user counts as a genuinely active alert user if they have at least one alert that is still **active**, or one alert that **triggered within the last 30 days**. Deleted alerts and users who only pressed /start do not count.

## Setup

1. Create the bot with @BotFather and copy the token.
2. `cp .env.example .env` and fill in `TELEGRAM_BOT_TOKEN`, `ADMIN_USER_ID`, and optionally the channel IDs.
3. Add the bot as an administrator of each channel with permission to post.
4. Install and run:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python bot.py
```

## Tests

```bash
python test_bot.py                                  # includes live API checks
SENDRATE_OFFLINE=1 python -m unittest discover -v   # offline tests only, incl. security regressions
```

Checks all 12 live corridors, 30-day history for each corridor, failure handling, alert trigger math, input validation, active-user stats counting, and daily summary formatting.

## Docker

```bash
docker build -t sendrate-bot .
docker run -d --env-file .env -v sendrate-data:/data \
  --read-only --cap-drop ALL --security-opt no-new-privileges sendrate-bot
```

The container runs as UID 10001. A volume created by an older (root) image must be re-owned once:
`docker run --rm -u 0 -v sendrate-data:/data sendrate-bot chown -R 10001:10001 /data

The SQLite database lives at `/data/sendrate.db` inside the container; mount a volume so alerts survive redeploys.
