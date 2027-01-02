# SendRate Global

Live site for real users. `README.md` explains the layout, commands and tests. `architecture/` explains the data sources.

The Ponytail plugin (`.claude/settings.json`) keeps changes small. Where it and this file disagree, this file wins.

## Before changing anything
- Read the code, its callers and its tests first. Fit the existing architecture.
- Keep every working feature. No rewrites, and no edits to unrelated files.
- No new dependency without a reason the standard library or existing code cannot meet.

## Rules that are easy to break
- Edit `web/`, never `docs/`. Then run `python3 scripts/build_pages.py`.
- Never invent a rate, fee, payout or delivery time. An unknown fee is shown as unknown, never as zero.
- Only verified provider quotes can be the best deal. A market rate is never a provider quote.
- Respect provider terms and robots files. Never approve a new source yourself: the owner does, with `/approve <id>`.
- Keep the 30-minute refresh and the strict Content-Security-Policy. No secrets in the repository or the site.

## Before calling it done
- Run the tests for what you changed, then the full set in `.github/workflows/security.yml`. Report real results, including failures.
- For a page change, check it at 360 px and desktop width, in light and dark, for layout, speed, accessibility and SEO tags.
- Review the diff for bugs, security and leftovers (`/ponytail-review` helps).
