# SendRate Global

Live site for real users. `README.md` explains the layout, commands and tests. `architecture/` explains the data sources.

## Plugins
Both are enabled in `.claude/settings.json`. This file wins over either one.
- **Ponytail** decides how much code: the smallest complete change.
- **Impeccable** decides how the frontend looks and works. Use it for any page, style or chart change. It reads `PRODUCT.md` and `DESIGN.md`.
- When they pull apart: no redesign or extra effects unless the user asks, and never cut accessibility, responsive layout or a requested design detail to save lines.
- Default to refinement (`polish`, `audit`, `adapt`, `typeset`, `layout`). Use `bolder`, `overdrive` or a new visual direction only on request.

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
