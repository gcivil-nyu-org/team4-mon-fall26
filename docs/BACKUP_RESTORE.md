# Neon backup and restore rehearsal

Use the `playnyu-test` Neon project after [testing is on Postgres](DATABASE.md).
The rehearsal copies a database into a new database on a temporary branch and
leaves the application connected to its existing database. Use an authorized
testing dataset and a trusted checkout of the app revision that the backup
represents.

## Prepare the source and destination

1. In the Neon Console, confirm the testing project and its source branch.
   Use **Connect** with pooling off. Use a Postgres client version at least as
   recent as the source server and a destination on the same Postgres major
   version.
2. Create a temporary branch in the testing project and create a new empty
   database on it named `playnyu_restore_drill`. Use a direct connection for
   that branch and database. A new branch can inherit existing databases, so
   explicitly create and select the empty drill database.
3. Set up two libpq [connection services](https://www.postgresql.org/docs/current/libpq-pgservice.html)
   outside the checkout. Name them `playnyu-test-source` and
   `playnyu-test-restore`. For each, set `host`, `port`, `dbname`, `user`,
   and `sslmode` from Neon Connect. Keep passwords in a private
   [password file](https://www.postgresql.org/docs/current/libpq-pgpass.html).
   Set file permissions to `0600`. Check the services' hosts and database
   names against the Console before running the restore.

## Back up and restore

Run these commands in a dedicated Bash shell on an approved machine. The
private directory keeps the archive out of the checkout. Treat the archive
as testing data with the same access restrictions as the source database.

```bash
set -eu
umask 077
backup_dir=$(mktemp -d)

psql 'service=playnyu-test-source' -X -v ON_ERROR_STOP=1 \
  -c 'SELECT current_database(), current_user;'
psql 'service=playnyu-test-restore' -X -v ON_ERROR_STOP=1 \
  -c 'SELECT current_database(), current_user;'

pg_dump --dbname='service=playnyu-test-source' --format=custom \
  --no-owner --no-privileges --file="$backup_dir/playnyu-test.dump"
pg_restore --list "$backup_dir/playnyu-test.dump" >/dev/null

restore_db='service=playnyu-test-restore'
test "$(psql "$restore_db" -XAt -v ON_ERROR_STOP=1 -c 'SELECT current_database();')" = playnyu_restore_drill
test "$(psql "$restore_db" -XAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public';")" = 0

pg_restore --dbname="$restore_db" --single-transaction \
  --no-owner --no-privileges "$backup_dir/playnyu-test.dump"
```

The restore uses the destination role for ownership and omits source grants.
If the restore fails, its transaction rolls back. Investigate the error and
confirm the destination is still empty before retrying.

## Verify and record the result

1. Query the restored database for app records expected in the archive, such
   as an existing synthetic drill record. Verify `django_migrations` and
   representative counts for teams and matches. When comparing live source
   counts, account for writes that may have occurred after the dump.
2. Run `python manage.py migrate --check` from the matching app revision
   with the restore database as `DATABASE_URL` in a local shell. Confirm
   that Django connects to `playnyu_restore_drill` before testing a
   representative read through the ORM.
3. Record the result on [#167](https://github.com/gcivil-nyu-org/team4-mon-fall26/issues/167).
   Include the date, app revision, database versions, backup and restore
   durations, checks performed, and any errors. Keep credentials, dumps, and
   record details out of the issue.
4. After recording the outcome, remove the temporary Neon branch and clean up
   the local archive and drill credentials according to the team's retention
   policy. Use the source environment only for application traffic.

Neon's [pg_dump and pg_restore reference](https://neon.com/docs/import/migrate-from-postgres)
covers client compatibility and direct connections.
