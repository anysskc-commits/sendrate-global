# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Migrant workers and their families sending money home, mostly by phone, who want to know which service leaves the recipient with the most. Nepal and India routes come first when choices conflict.

## Product Purpose
SendRate Global compares what a recipient actually gets. Success is a visitor finding the best trustworthy option for their route and amount, then finishing on the provider's own site.

## Positioning
Ranks by amount received after fees, says where each number came from and when, and says plainly when a provider has no usable rate.

## Operating Context
A free, read-only static site on GitHub Pages. Visitors arrive on a route page or the calculator, compare, and leave for a provider. Shared links open the same comparison.

## Capabilities and Constraints
- Plain HTML, CSS and JavaScript with no build tools, a strict Content-Security-Policy and self-hosted fonts.
- Published rates refresh about every 30 minutes. Quotes are fetched for each comparison.
- Keep these terms apart: live quote, quote collected by Wise, published rate, past price, market reference. Labels are defined in `architecture/RATE_ACQUISITION.md`.
- SendRate never holds, sends or exchanges money.

## Brand Commitments
The SendRate name and mark. Professional, premium-quality financial platform. Plain, factual wording.

## Evidence on Hand
Real rate data in `web/data/`. There are no testimonials, user counts, awards, partnerships or approved affiliate links. Never invent them.

## Product Principles
1. The true amount received comes first.
2. An unknown fee, time or rate is shown as unknown.
3. Get visitors to the best option in the fewest taps, without hiding where a number came from.
4. Improve the existing pages step by step. Working features stay.
5. Phones first. Fast on a slow connection.

## Accessibility & Inclusion
44 px touch targets, visible focus, readable contrast in light and dark, and no meaning carried by color alone.
