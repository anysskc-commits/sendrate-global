# Alerts, admin and plans
Built in `api/`, tested, not deployed.

- **Email alerts:** no passwords for visitors. Each alert is confirmed by a signed email link, sent once, and marked sent only after the mail server accepts it. A failed send is retried on the next pass. Limits: 3 confirmation emails per address per day, 5 sign-ups per visitor per hour.
- **Alert types:** the market reference rate, or the best published provider rate from a country. No rate never triggers an alert.
- **Admin:** a separate process and port. Passwords use scrypt. Sessions last 12 hours, are stored as hashes, and use HttpOnly, SameSite=Strict cookies. Every change needs a form token, the right role and a same-site request, and is written to the audit log.
- **Hand-checked rates:** submitted by an editor with a source page, approved by an admin, and gone after 48 hours at most.
- **Plans:** limits are applied on the server. There are no payments.
- **Browser alerts** on the site are separate: they stay in the browser and only run while the page is open.
- **Telegram:** the bot keeps its own database and is not launched.
