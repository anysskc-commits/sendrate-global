# Running the backend

The site works without any of this. The backend adds email alerts, hand-checked rates and the admin dashboard. It has not been deployed yet: it needs a server, a domain and a mail account.

| Part | Command | Reachable from |
|---|---|---|
| Public API | `python -m api.server` | The internet, through HTTPS |
| Worker, every 30 minutes | `python -m api.worker` | Nowhere |
| Admin dashboard | `python -m api.admin` | The server itself only |
| Telegram bot | `python bot/bot.py` | Nowhere |

The API, worker and admin use only Python's standard library and share one SQLite file, so they must run on the same machine.

## You need

1. A small Linux server with Docker, and ports 80 and 443 open.
2. A domain name for the API, such as `api.example.org`, pointing at the server.
3. A mail account that allows SMTP. Set up SPF and DKIM for its domain, or alerts will land in spam.

## Set it up

```bash
git clone https://github.com/anysskc-commits/sendrate-global.git && cd sendrate-global && cp .env.example .env && chmod 600 .env
```

Fill in `.env`, then start it. Caddy gets the HTTPS certificate by itself.

```bash
docker compose up -d --build
```

Create the first admin. It asks for a password of 12 or more characters.

```bash
docker compose run --rm admin python -m api.admin add-user owner admin
```

Open the dashboard from your own computer through an SSH tunnel, then go to http://127.0.0.1:8788.

```bash
ssh -L 8788:127.0.0.1:8788 you@your-server
```

Do not publish port 8788. If you need it on the web, put it behind HTTPS and a second login, and remove `SENDRATE_INSECURE_COOKIE`.

## Connect the site

1. In `web/config.js` set `quoteApi` to the API address.
2. Add that address to `connect-src` in the security policy of every page, and to `EXPECTED_CSP` in `verify_security.py`, `web/vercel.json` and `web/_headers`:

```bash
grep -rl 'connect-src' web verify_security.py | xargs sed -i 's#https://open.er-api.com;#https://open.er-api.com https://api.example.org;#'
```

3. Update the "Email alerts" section of `web/privacy.html`, which says alerts are not available yet.
4. Run `python scripts/build_pages.py` and the tests, then merge.

The email form on the alerts page appears only when the server reports that email works.

## Roles

| | viewer | editor | admin |
|---|---|---|---|
| Read every page (email addresses hidden) | yes | yes | yes |
| Submit a hand-checked rate | | yes | yes |
| Approve rates, sources, plans and users; see addresses | | | yes |

Approving a source from the dashboard posts the owner's `/approve` comment on GitHub, so it needs a token from the repository owner. Without one the dashboard shows the comment to post by hand.

## Looking after it

- **Uptime:** point a monitor at `/api/v1/health`. The admin overview shows when the worker last ran. `.github/workflows/monitor.yml` watches the public site.
- **Logs:** `docker compose logs -f api worker admin`
- **Backup:** the command below makes a consistent copy inside the volume. Delete backups within 30 days, so erased addresses do not live on.

```bash
docker compose exec api python -c "import sqlite3; sqlite3.connect('/data/sendrate-api.db').execute(\"VACUUM INTO '/data/backup.db'\")"
```

- **Update:** `git pull && docker compose up -d --build`

## Telegram bot

Create it with @BotFather, copy `bot/.env.example` to `bot/.env`, fill it in, then:

```bash
docker compose --profile bot up -d --build
```

Test it with a test token first. Once it works, set `telegram.ready` to `true` in `web/config.js`. Details are in [bot/README.md](bot/README.md).

## Paid plans

The server already applies limits per plan (`api/plans.py`: 3 email alerts on Free, 25 on Premium), and an admin can change someone's plan. Nothing takes money. Charging needs a payment provider, its webhook, terms of sale and a refund policy.
