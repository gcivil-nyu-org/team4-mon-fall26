# 2026-12-28 — File structure and duplication (#387)

- Reduce repeated code while preserving URLs, permissions, data and page behavior.
- Split league setup from team views. Share moderation, role checks, ranking, match seeding and signup logic.
- Reuse templates for match groups, stat tables, setup cards and moderation cards.
- Queue tests caught a changed empty label and whitespace. Restored the original text and compared rendered HTML.
- SQLite ran 2,124 tests with two skips and 99% coverage. Black, Flake8, Django checks and the migration dry run passed.
- Check PostgreSQL in CI. Local Docker was unavailable. Browser screenshots remain unverified.
