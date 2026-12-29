# Security

## Reporting
Please report vulnerabilities privately through the repository's **Security → Report a vulnerability** page
(the owner needs to enable private vulnerability reporting). Do not post secrets in public issues.

## Secret scanning
CI scans the full Git history with gitleaks. To run it locally on a full (not shallow) clone:

```bash
git fetch --all --tags
docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --redact --verbose --log-opts="--all"
```

A leaked secret must be **revoked first** (Telegram: @BotFather `/revoke`). Removing it from history does not make it safe again.

## Automated checks
`.github/workflows/security.yml` runs on pushes to `main`, on pull requests, and weekly. Its jobs are `tests`,
`browser`, `dependency-audit`, `secret-scan` (gitleaks over the full Git history) and `container` (Docker build,
non-root user). `.github/dependabot.yml` opens weekly update pull requests for pip, the Docker base image and
GitHub Actions, with a 14-day cooldown.

## GitHub settings
Secret scanning and push protection, and Dependabot alerts, should stay on. `main` is protected: changes go through
a pull request, the five security checks above must pass, and force pushes and deletion of `main` are blocked.
Repository administrators are not subject to the rule, so the owner can still make an emergency direct push.

## GitHub Pages header limitations
Pages cannot send custom response headers. The pages use a `<meta>` CSP and referrer policy; `app.js` refuses to
run when framed. `frame-ancestors`, `X-Content-Type-Options` and `Permissions-Policy` cannot be set this way.
`web/vercel.json` sets them only if the site is served by Vercel. `web/_headers` sets the same headers on
Cloudflare Pages. Both files stay out of `docs/`, so the live GitHub Pages site is unchanged. If real headers
become necessary, deploy `web/` to the free tier of Vercel or Cloudflare Pages.

## Remaining risks
- Framing protection is script-based (`theme.js`, loaded by every page), so it does nothing if scripts are blocked in the frame.
- The quote API's request limit is per client address and in memory. Behind a reverse proxy all callers share one
  address, so rate limit at the proxy before exposing it publicly.
- CSP keeps `style-src 'unsafe-inline'` because the pages use inline styles.
- Provider quotes come from a Wise endpoint that is not a guaranteed public API (see `config.js`). Anything moved to a
  server-side key must never be put in this front-end.
- Python packages are pinned by exact version and by SHA256 hash of every published distribution for that version.
  The Docker base image is pinned by tag and by the multi-architecture manifest digest
  (`python:3.12-slim@sha256:…`), so Dependabot can still propose digest updates for the same tag.
- Hash pins mean a Dependabot version bump must also refresh the hashes, or `pip install` will refuse the new files.
  Review those pull requests before merging.
- Rate limits are in memory and reset on restart; many accounts together can exhaust the global limit.
- The SQLite database is not encrypted at rest.

## Database backups and deletion
The Telegram bot is not live. In the active SQLite database, deleted rows are overwritten (`secure_delete`), and
`/deletedata` permanently removes that user's active records immediately. No backup copies are kept today.
If encrypted backups are enabled when the bot launches, deleted records roll off those backups within 30 days,
and a backup is never restored into the live database without re-applying deletions made since that backup was taken.
