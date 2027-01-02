---
name: SendRate Global
description: Compare what the recipient actually gets
colors:
  teal: "#0d7c75"
  teal-deep: "#0a6560"
  teal-bright: "#14b8a6"
  mint-ground: "#f6fcf9"
  card: "#ffffff"
  elevated: "#eaf7f2"
  line: "#d8efe7"
  ink: "#112226"
  muted: "#426e70"
  gold: "#f59e0b"
  gold-light: "#fbbf24"
  gold-ink: "#2e1a00"
  gain: "#0a6e5c"
  loss: "#b42334"
  dark-ground: "#041b1d"
  dark-card: "#08282b"
  dark-ink: "#ebf9f6"
typography:
  display:
    fontFamily: "Manrope, Inter, sans-serif"
    fontWeight: 800
    letterSpacing: "-.02em"
  body:
    fontFamily: "Inter, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  md: "12px"
  lg: "18px"
---

# Design System: SendRate Global

Describes the site as it is today. The CSS variables in `web/theme.css` are the source of truth.

## Overview

**Creative North Star: "The Clear Receipt"**

Calm and factual, with every number explained, like a good receipt. Pale mint ground, white cards, deep teal for action, and one gold button for the best deal. The numbers are the visual focus.

## Colors

- **Teal** carries actions, links and selected states. **Gold** is only for the best-deal button.
- **Gain** and **loss** always come with a sign or a word, never color alone.
- Dark mode has its own values under `:root[data-theme="dark"]`. Use the variables, not hex values.

## Typography

Manrope for headings and large amounts, Inter for everything else. Both are self-hosted in `web/fonts/`. Numbers use tabular figures.

## Layout

One column on phones. The homepage changes layout at 768 px and 1001 px. Wide tables scroll inside `.dash-scroll`, never the page.

## Elevation & Depth

Cards use a thin border and the soft `--shadow`. Only the homepage globe and the gold button have a colored glow.

## Shapes

Cards 18 px, small controls 12 px, badges and filter chips fully round.

## Components

- `.card`: the standard container. Do not nest one inside another.
- `.btn-gold-cta`: best-deal action. `.btn-secondary`: everything else.
- `.qbadge`: says what kind of rate a number is. Its wording is defined in `web/home.js`.
- `.dash`: data tables, with numbers right-aligned.

## Do's and Don'ts

- **Do** keep touch targets at 44 px, focus visible, and text at 11 px or larger.
- **Do** put the amount received before the rate and the fee.
- **Do** check 360 px and desktop widths in both themes.
- **Don't** add a font, color or component when an existing one works.
- **Don't** add to the known debt: two layers of overrides in `styles.css`, many dark-mode selectors, and inline styles in `convert.html`.
