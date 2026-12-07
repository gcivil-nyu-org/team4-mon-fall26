# Playbook: Migrations

This playbook covers schema migrations and data migrations, from the model change to production.
Sources: [DATABASE.md](../../DATABASE.md), [E2_CONTRACT.md](../../E2_CONTRACT.md#migrating-existing-data), `.ebextensions/django.config`, `.travis.yml`, existing files in `*/migrations/`.
See also: [[overview]], [[deploy]], [[gotchas]], [[decisions]].

## Before you start

> **Warning:** Agents must ask the user before they write or run a migration. The reviewer agent flags each new migration that the user did not approve (`.claude/agents/reviewer.md`).

1. Ask the user for approval. Name the app, the models and the fields that change.
2. Say if the migration changes existing rows. Testing and production keep their data on Neon, so migrations run on real data ([DATABASE.md](../../DATABASE.md#what-changes-when-data-persists)).
3. Plan how to fix a failed migration. Deleting the database is no longer a normal fix.

## Make a schema migration

4. Change the model in `<app>/models.py`.
5. Run `python manage.py makemigrations <app> --name <short_description>`.
6. Use a short descriptive name. Examples: `teams/migrations/0010_season_state.py`, `profiles/migrations/0004_kudos.py`.
7. Read the generated file. Make sure that it changes only what you planned.

## Make a data migration

8. Run `python manage.py makemigrations <app> --empty --name <short_description>`.
9. Add `migrations.RunPython(forwards, backwards)`. Examples: `teams/migrations/0007_backfill_sports.py`, `chat/migrations/0004_move_team_chats.py`.
10. Load models with `apps.get_model("<app>", "<Model>")`. Do not import models from `<app>/models.py`.
11. Use `schema_editor.connection.alias` with `.using(...)` for queries (`teams/migrations/0007_backfill_sports.py`, `accounts/migrations/0003_scorekeeper_role.py`).
12. Copy constants into the migration file. Later app code changes then do not change the migration (`teams/migrations/0016_mark_scoring_event_types.py`).
13. Write a reverse function. If no reverse makes sense, use `migrations.RunPython.noop` (`accounts/migrations/0003_scorekeeper_role.py`).
14. Use `get_or_create` when the migration adds fixed rows (`accounts/migrations/0003_scorekeeper_role.py`).

## Change a field type on existing data

Follow the three-migration pattern from [E2_CONTRACT.md](../../E2_CONTRACT.md#migrating-existing-data). Example: `teams/migrations/0006` to `0008`.

15. Add the new field as nullable, next to the old field.
16. Backfill the new field in a data migration. The reverse writes the old field back.
17. Make the new field required. Drop the old field.
18. Change all code that reads the old field in the same PR.

## Check the migration

19. Apply it to your local database: `python manage.py migrate`.
20. Test it against existing rows, not only an empty database ([WORKFLOW.md](../../WORKFLOW.md#data)).
21. Test the reverse: `python manage.py migrate <app> <previous_migration_number>`. Then apply it again.
22. Add a migration test for a data migration. Use `TransactionTestCase` with `MigrationExecutor`, as in `chat/test_migrations.py`.
23. Run the CI checks from [[deploy]]. `python manage.py makemigrations --check --dry-run` fails when a model change has no migration.
24. Run the tests on Postgres: `DATABASE_URL='postgres://USER:PASSWORD@localhost:5432/playnyu' python manage.py test --parallel auto`.
25. If two migrations share a parent, run `python manage.py makemigrations --merge`. Example: `teams/migrations/0009_merge_20261102_1821.py`.

## Ship the migration

26. List each migration in the PR description, with what it changes ([WORKFLOW.md](../../WORKFLOW.md#pull-requests)).
27. Open the PR into `testing`. Follow [[deploy]].

> **Warning:** `01_migrate` runs `python manage.py migrate --noinput` on every deploy, on the leader instance. If it fails, the deploy fails (`.ebextensions/django.config`, [DATABASE.md](../../DATABASE.md)).

28. After the merge, watch the Travis deploy to `testing`.
29. Check the changed data on the testing site.
30. Ship to production only through the `testing` → `main` PR. The same `01_migrate` step runs on `playnyu-prod`.
31. For backup and restore steps on Neon, read [BACKUP_RESTORE.md](../../BACKUP_RESTORE.md).
