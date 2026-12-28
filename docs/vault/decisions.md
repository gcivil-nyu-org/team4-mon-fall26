# Decisions

Architecture decision log. Newest first.

- **2026-12-28 | Share rules across apps without importing other views (#387)**
  - Keep permission checks in `accounts/roles.py` and reporting actions in `chat/moderation.py`.
  - Keep object lookups in each view. Chat moderation must only load flagged, visible messages.
  - Separate League Admin setup views from player pages in `teams/setup_views.py`. Keep route names in `teams/urls.py`.
  - Run `python manage.py test core.test_league_admin_urls chat.test_moderation forums matches.test_comments` after changing these boundaries.

- **2026-11-16 | Travis builds only PRs and pushes to testing and main**
  - **Reason:** A pushed feature branch gets its build from its PR. This stops duplicate builds.
  - **Tradeoff:** A feature branch with no open PR gets no CI build.
  - **Source:** `.travis.yml` (`if:` line), commit 92ac299 (#267)

- **2026-11-12 | NYC Open Data Athletic Facilities is the facility base dataset**
  - **Reason:** It has per-facility sport flags, stable `SYSTEM` IDs for upserts, and coordinates.
  - **Tradeoff:** It excludes campuses, so NYU venues come from a hand-made CSV. Permit status is unknown.
  - **Source:** `docs/DATA.md`, commit ded0008

- **2026-11-11 | CI runs the tests on SQLite and on Postgres**
  - **Reason:** SQLite ignores `select_for_update`, so some queries pass on SQLite and fail on Postgres.
  - **Tradeoff:** Builds take longer. Only the SQLite job measures coverage and deploys.
  - **Source:** `.travis.yml`, `docs/DATABASE.md`, commit 1cde43b (#136)

- **2026-11-11 | Neon Postgres, one project for each environment**
  - **Reason:** `playnyu-test` and `playnyu-prod` stay separate. Neon runs in US East 2, the same region as Elastic Beanstalk.
  - **Tradeoff:** The free plan stops writes when storage is full. The database pauses after 5 idle minutes.
  - **Source:** `docs/DATABASE.md`, commit 1cde43b (#136)

- **2026-11-06 | DATABASE_URL selects the database**
  - **Reason:** SQLite on Elastic Beanstalk loses its data on every deploy. Set, the URL points to persistent Postgres.
  - **Tradeoff:** Unset on AWS, the site silently falls back to SQLite and loses data.
  - **Source:** `playnyu/database.py`, `docs/DATABASE.md`, commit 24df917 (#136)

- **2026-11-04 | SQLite starts write transactions with the lock held**
  - **Reason:** The loser of a race waits, then fails the normal form checks instead of a 500.
  - **Tradeoff:** Local SQLite writes run one at a time.
  - **Source:** `playnyu/database.py`, commit 3eddf77 (#135)

- **2026-10-30 | Season lifecycle rules live in code helpers**
  - **Reason:** All E2 cards use one set of rules: draft, open, active, closed. Closed is final.
  - **Tradeoff:** A rule change must update `docs/E2_CONTRACT.md` and the helper in the same PR.
  - **Source:** `docs/E2_CONTRACT.md`, `teams/season_rules.py`, commit a58d357 (#105)

- **2026-10-26 | Changes reach main only through testing**
  - **Reason:** Every push to `main` deploys production. The testing site checks each change first.
  - **Tradeoff:** Each change needs two reviewed PRs: feature into `testing`, then `testing` into `main`.
  - **Source:** `docs/WORKFLOW.md`, commit 9d9b4f2

- **2026-10-26 | Every page extends templates/base.html**
  - **Reason:** One layout and the design system in `docs/DESIGN.md` keep pages consistent.
  - **Tradeoff:** No page may add its own layout.
  - **Source:** `docs/WORKFLOW.md`, `AGENTS.md`, commit 9d9b4f2
