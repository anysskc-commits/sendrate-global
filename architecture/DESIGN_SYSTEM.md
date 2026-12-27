# Design system (current state)
- Tokens: CSS variables in `web/styles.css` (`:root`); dark values in `web/theme.css`.
- Theme: `web/theme.js` follows the device setting until the visitor chooses.
- Components: `.card`, `.btn` variants, `.quote`, `.chip`, `.dash` tables.
- Rules: 44px touch targets for controls, visible focus, wide tables scroll inside `.dash-scroll`.
- Gaps: two layers of overrides in styles.css and many dark-mode selectors should be consolidated; convert.html keeps its own inline styles.
