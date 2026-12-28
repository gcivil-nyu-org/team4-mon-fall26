# 2026-12-28 — Simplify PlayNYU (#387)

- Reduce duplicate queries and checks without changing permissions.
- Team views share season visibility and lock the season before the team for adds, handoffs and disbands.
- Match views share score checks. Leaderboards reuse game counts to identify players.
- Chat uses one filtered lookup for valid recipients. GET flags self-selection. POST ignores it.
- The first check lacked qrcode. Installing the existing development requirements fixed it.
- SQLite ran 2,123 tests with two skips and 99% coverage. Lint and migration checks passed.
- Check PostgreSQL in CI. Docker was unavailable locally.
