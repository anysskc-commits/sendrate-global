# Proposed architecture (design only, nothing here is built)
- Accounts: a managed auth service (for example Supabase); never store passwords ourselves. Row-level security so users read only their own rows.
- Tables: profiles, favourites(user, from, to), alerts(user, from, to, condition: above|below|percent, value, baseline, status), preferences.
- Alerts: a scheduled server job reads reference rates once per pair, evaluates, marks before re-sending, supports pause and delete.
- Telegram: the existing bot stays separate and undeployed until tested with a test token.
- Premium: entitlement checked on the server, never only in the browser. No payments until the owner approves pricing and provider.
- Owner needed: accounts for the services, secrets kept in their settings (not in Git), privacy policy and legal review.
- Free-tier limits and costs of any service must be checked before choosing it.
