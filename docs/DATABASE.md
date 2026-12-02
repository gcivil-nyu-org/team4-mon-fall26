# Database

The app reads `DATABASE_URL` from the environment.

| Where | `DATABASE_URL` | Database | Data after a deploy |
|---|---|---|---|
| Local development | Unset | SQLite (`db.sqlite3`) | Not affected |
| Testing and production | Set with `eb setenv` | Postgres on [Neon](https://neon.com) | Kept |

If `DATABASE_URL` is unset on AWS, the site still runs on SQLite and loses its data on every deploy.

`.ebextensions/django.config` runs `migrate` on every deploy. If the database can't be reached, the migration fails and so does the deploy.

## Set up an environment

Do this once for `playnyu-test`, then once for `playnyu-prod`. Set up testing and check it before you merge to `main`.

1. **Create a Neon project.** Use one project for each environment, named `playnyu-test` and `playnyu-prod`, so testing data never mixes with production data.
   - Region: AWS US East 2 (Ohio), the same region as Elastic Beanstalk.
   - Postgres version: 15 or newer. [Django 6.1 needs 15 or newer.](https://docs.djangoproject.com/en/6.1/ref/databases/#postgresql-notes)
2. **Copy the direct connection string.** In the project's **Connect** dialog, turn off connection pooling. The host should not contain `-pooler`. The app keeps each connection open for up to 60 seconds, and Neon's pooled connection doesn't support that setup.
3. **Set the variable.** Copy the whole string, including `?sslmode=require`:

   ```bash
   eb setenv DATABASE_URL='postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require' -e playnyu-test
   ```

   For an existing site with SQLite data, follow the [testing cutover](#preserve-existing-testing-data) below before setting this variable.

   Keep the quotes, because the shell treats `?` and `&` as special characters. If you build the string yourself and the password has characters like `@`, `/`, `:` or `#`, percent-encode them. For example, `@` becomes `%40`.
4. **Deploy.** Travis deploys when a change reaches `testing` (or `main` for production). If nothing new is waiting to deploy, run `eb deploy playnyu-test` from an up-to-date `testing` checkout so the migrations run.
5. **Check that data survives.** Sign in, create something (a team, for example), and deploy again. It should still be there.

Never put the connection string or password in the repo, a PR, an issue or a chat.

## Neon free plan

- The free plan doesn't charge for going over a limit. Instead, writes that need more storage fail until you free space or upgrade. Check the current limits in [Neon's free plan FAQ](https://neon.com/faqs/free-plan-limits-and-quotas).
- After about 5 minutes with no queries, Neon pauses the database. The first request after that takes a moment longer while it wakes up.

## What changes when data persists

- **An empty database starts fresh.** The first deploy creates the tables, accounts, sports and facilities. To keep existing testing data, import it before switching the application over.
- **Migrations run on real data.** Test a migration against existing rows, and plan how to fix it if it fails. Deleting the database is no longer a normal fix.
- **Accounts:**
  - `DJANGO_SUPERUSER_*` only creates the admin on the first deploy. Changing the password variable later has no effect. Use `python manage.py changepassword` or the admin site instead.
  - `TEST_PLAYER_*` and `DEMO_USERS_PASSWORD` accounts have their password and active status reset on every deploy. Their teams and other data stay.
- **Seed data:** `seed_league_data` only adds sports when they are missing. It creates no season: `--demo-season` and `SEED_DEMO_SEASON` are retired and do nothing. No seed command changes or deletes an existing plain "Fall 2026" season. `seed_semester_seasons` only adds this and next semester's season for each sport when they are missing; it never changes existing seasons or their divisions. A new season gets a registration close date three weeks after the semester start, or no date when that day is already past. `advance_season_states` then changes season states by date (see the README); it never changes a draft season, a season with no date, or a season with automatic state changes off. `seed_facilities` updates the seeded facilities on every deploy, so admin changes to them (for example, deactivating one) are undone at the next deploy. `seed_demo_league` (only when `SEED_DEMO_LEAGUE` is set) only adds demo teams and matches that are missing; it never changes existing teams or matches. Its rows create no notifications and no audit log rows. `seed_class_league` runs only by hand; it only adds teams, players and matches that are missing.

## Preserve existing testing data

Use this procedure for the existing `playnyu-test` environment. Rehearse the
import before scheduling the final cutover with whoever can suspend writes to
testing. You'll need SSH access to the testing instance, a separate fresh Neon
database for testing, the PostgreSQL client, and a checkout containing the
fixture-loading signal fixes tracked in #355.

1. Pause writes to testing before the final export and keep them paused through
   the post-cutover checks. On the testing instance, make a consistent copy
   outside the application directory. Verify that the source file exists before
   opening it.

   ```bash
   umask 077
   test -f /var/app/current/db.sqlite3 &&
     sqlite3 -readonly /var/app/current/db.sqlite3 ".backup '$HOME/playnyu-testing.sqlite3'" &&
     sqlite3 -readonly "$HOME/playnyu-testing.sqlite3" 'PRAGMA integrity_check;'
   ```

   Expect `ok`. Keep this snapshot in restricted storage and transfer it to the
   operator host over SSH. The snapshot and fixture contain account and session
   data. If more than one instance took writes on SQLite, identify which data
   needs reconciling before importing.

2. In the migration checkout on the operator host, serialize the snapshot via
   Django. Use a private directory and supply its absolute path. Keep numeric
   keys so links and audit object IDs still refer to the same records. State
   migrations may change the copy, so keep the original snapshot separate.

   ```bash
   umask 077
   cp "$cutover_dir/playnyu-testing.sqlite3" "$cutover_dir/import.sqlite3"
   DATABASE_URL="sqlite:///$cutover_dir/import.sqlite3" python manage.py migrate --noinput
   DATABASE_URL="sqlite:///$cutover_dir/import.sqlite3" python manage.py dumpdata --all \
     --output "$cutover_dir/testing.json"
   ```

3. Set `DATABASE_URL` only in a local operator shell using the fresh testing
   database's direct URL. Confirm the host and database name in Neon before
   running any commands. Build the schema. Clear the rows generated by
   migrations so the fixture can restore the original primary keys without
   conflicts. The flush SQL also clears application tables, so run it only on
   this new, unused database.

   ```bash
   python manage.py migrate --noinput &&
     python manage.py sqlflush > "$cutover_dir/empty-new-database.sql" &&
     python manage.py dbshell -- --set ON_ERROR_STOP=1 --file "$cutover_dir/empty-new-database.sql" &&
     python manage.py loaddata "$cutover_dir/testing.json"
   ```

4. Export the target with `python manage.py dumpdata --all` and compare the two
   fixtures before switching the site. Check that all models have the same row
   counts, the same primary keys, and the same field values. Sort the exported
   records by model and primary key before comparing them. Compare many-to-many
   memberships as sets. Investigate any mismatch before continuing.

5. Set the new URL on `playnyu-test` and deploy the verified `testing` revision
   using the setup steps above. Limit access to operators until validation
   finishes. Check that a League Admin can sign in and that
   teams, schedules, scores, and chat history are present. Create a test record,
   redeploy, and verify it is still there. Resume writes when the checks pass.

Keep the SQLite snapshot until the PostgreSQL cutover and the [restore drill
(#167)](https://github.com/gcivil-nyu-org/team4-mon-fall26/issues/167) are
verified. If cutover fails while writes are paused, retain both databases. To
return to SQLite, restore the verified snapshot with the matching application
version before resuming writes. Clearing `DATABASE_URL` alone may point the app
at a new, empty SQLite file.

## Class league on Elastic Beanstalk

`seed_class_league` writes to the database once. Set `DATABASE_URL` on the environment first, or the next deploy loses the league with the SQLite file.

1. Connect: `eb ssh <environment>`.
2. Make the roster file outside the app folder: `cat > /tmp/class-league-roster.json`, paste the JSON, then press Ctrl-D.
3. Load the app and its environment:

   ```bash
   source /var/app/venv/*/bin/activate
   cd /var/app/current
   export $(sudo /opt/elasticbeanstalk/bin/get-config --output YAML environment | sed -r 's/: /=/' | xargs)
   ```

4. Check: `python manage.py seed_class_league --roster /tmp/class-league-roster.json --dry-run`.
5. Run: `python manage.py seed_class_league --roster /tmp/class-league-roster.json`.
6. Delete the roster file: `rm /tmp/class-league-roster.json`.

Do not commit the roster file. It holds real names and emails, and the repo is public.

### Match details for the class league

`seed_match_details` adds period scores, appearances and player stats to scored matches that have none. It never changes a final score or standings. Run it by hand, after `seed_class_league`.

1. Connect and load the app, as in steps 1 and 3 above.
2. Check: `python manage.py seed_match_details --default-event-types --dry-run`.
3. Run: `python manage.py seed_match_details --default-event-types`.

`--default-event-types` adds stat types to each sport that has none, before it fills the matches:

| Sport | Event types | Scoring stat |
|---|---|---|
| Basketball | Points, Assists, Rebounds | Points |
| Futsal | Goals, Assists, Yellow cards | Goals |
| Volleyball | Kills, Aces | None (the final score is sets won) |

A sport with any event type keeps its types. The scoring stat adds up to each team's final score. A League Admin changes it on the event types page. `--dry-run` saves no event types and no match details.

A second run changes nothing. Volleyball matches get no period scores, because their final score counts sets won. The command docstring has the details.

## Go back to SQLite

Remove the variable: `eb setenv DATABASE_URL= -e playnyu-test`. The site goes back to SQLite and to losing data on each deploy. The data in Neon stays until you delete the project.

## Postgres in CI and locally

Travis runs the tests twice: on SQLite with coverage, and on Postgres. SQLite ignores `select_for_update`, so some queries pass on SQLite and fail on Postgres. Only the SQLite job deploys.

To run the tests on Postgres locally:

```bash
DATABASE_URL='postgres://USER:PASSWORD@localhost:5432/playnyu' python manage.py test --parallel auto
```

Use `select_for_update(of=("self",))` when the query also uses `select_related` on a nullable field. Otherwise Postgres rejects it with "FOR UPDATE cannot be applied to the nullable side of an outer join".
