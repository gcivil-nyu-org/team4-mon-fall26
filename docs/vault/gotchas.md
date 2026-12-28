# Gotchas

Non-obvious traps. Format: problem -> cause -> fix. Newest first.

- **2026-12-28 | Demo teams have no matches**
  - **Problem:** The local demo league creates teams without scheduling games.
  - **Cause:** `seed_demo_league` skips matches when no facility is active.
  - **Fix:** Run `seed_facilities` before seeding the demo league. See [[playbooks/local-and-seed]].

- **2026-12-02 | Testing deploy fails while Elastic Beanstalk is busy**
  - **Problem:** A Travis deploy to `playnyu-test` fails, or deploys an old build.
  - **Cause:** Elastic Beanstalk rejects an update until the environment is Ready. Merges close together queue stale builds.
  - **Fix:** `.travis/deploy-testing.rb` retries for about five minutes and skips builds that `testing` has passed (PR #360, commit 64e9eef).

- **2026-11-16 | New databases keep 4 Q periods for every sport**
  - **Problem:** Sports seeded on a fresh database show 4 quarters, not their default periods.
  - **Cause:** Migration 0014 set the defaults. `seed_league_data` created the sports after that migration ran.
  - **Fix:** Run `python manage.py fix_sport_periods --dry-run`, then without `--dry-run`. It is not a deploy step (commit 1606a94, #262).

- **2026-11-16 | Coverage report misses the parallel test workers**
  - **Problem:** `coverage report` shows low or wrong numbers after `manage.py test --parallel auto`.
  - **Cause:** Each worker writes its own `.coverage.*` file.
  - **Fix:** Run `coverage combine` before `coverage report`. `setup.cfg` sets `parallel = true` (commit 42b17aa, #267).

- **2026-11-15 | FOR UPDATE fails on Postgres with a nullable join**
  - **Problem:** Postgres rejects the query: "FOR UPDATE cannot be applied to the nullable side of an outer join".
  - **Cause:** `select_for_update` locks every joined table, including a nullable `select_related` field. SQLite ignores the lock, so tests passed.
  - **Fix:** Use `select_for_update(of=("self",))` (commit fe58382, #228; `docs/DATABASE.md`).

- **2026-11-11 | Postgres CI job conflicts with the build image**
  - **Problem:** The Postgres container did not start, and the SQLite job stopped running.
  - **Cause:** The build image already runs Postgres on 5432. With `jobs.include`, Travis runs only the listed jobs.
  - **Fix:** Map the container to port 5433, and list the SQLite job in `jobs.include` (commit 7f0ccda, `.travis.yml`).

- **2026-11-11 | Neon pooled connection breaks persistent connections**
  - **Problem:** The app fails with the default Neon connection string.
  - **Cause:** The app keeps each connection for up to 60 seconds. Neon's pooled connection does not support that setup.
  - **Fix:** Turn off pooling in Neon's Connect dialog. The host must not contain `-pooler` (`docs/DATABASE.md`, commit 1cde43b).

- **2026-11-11 | Admin changes to seeded facilities disappear**
  - **Problem:** A League Admin deactivates a facility, and it is active again after the next deploy.
  - **Cause:** `seed_facilities` runs on every deploy and updates the seeded facilities.
  - **Fix:** Change facilities in `facilities/data/*.csv`, not only in the admin (`docs/DATABASE.md`, `.ebextensions/django.config`).

- **2026-11-06 | Changing DJANGO_SUPERUSER_PASSWORD has no effect**
  - **Problem:** A new superuser password in `eb setenv` does not change the admin password.
  - **Cause:** `createsuperuser` runs only when the user is missing. On a persistent database the user already exists.
  - **Fix:** Use `python manage.py changepassword` or the admin site (`docs/DATABASE.md`, `.ebextensions/django.config`, commit 24df917).

- **2026-11-04 | Concurrent roster changes return a 500 on SQLite**
  - **Problem:** Two concurrent roster changes give the loser "database is locked" instead of a form error.
  - **Cause:** SQLite ignores `select_for_update`, so both requests read the same roster.
  - **Fix:** SQLite uses `"transaction_mode": "IMMEDIATE"` in `playnyu/database.py` (commit 3eddf77, #135).

- **2026-11-03 | OpenStreetMap tiles do not load**
  - **Problem:** The facility map shows no tiles.
  - **Cause:** OSM blocks tile requests with no Referer. Django's default `same-origin` Referrer-Policy strips it.
  - **Fix:** Set `referrerPolicy: "strict-origin-when-cross-origin"` on the tile layer in `static/js/facility_map.js` (commit b2f6316, #137).

- **2026-10-30 | Moving a closed issue on ZenHub reopens it**
  - **Problem:** Closed issues reopen on GitHub after a card move.
  - **Cause:** ZenHub `moveIssue` reopens a closed issue, even into Done. The Closed pipeline is hidden from the API.
  - **Fix:** Check the GitHub state before `moveIssue`. Close the issue instead of moving its card (GitHub "reopened" events on 2026-10-30, #2-#24).

- **2026-10-17 | SQLite writes fail on Elastic Beanstalk**
  - **Problem:** Writes fail with "attempt to write a readonly database".
  - **Cause:** `migrate` runs as root, but gunicorn runs as `webapp`. SQLite needs the file and its folder writable.
  - **Fix:** `04_fix_permissions` runs `chown -R webapp:webapp .` (`.ebextensions/django.config`, commit cba6729).
