# Playbook: Local and seed

This playbook covers a local run and the seed command order.
Sources: [README.md](../../../README.md#local-setup), [DATABASE.md](../../DATABASE.md), `.ebextensions/django.config`.
See also: [[overview]], [[gotchas]], [[decisions]], [[deploy]], [[migrations]].

## Local run

1. Create and activate a Python 3.12 virtual environment using [Local setup](../../../README.md#local-setup).
2. Run `pip install -r requirements-dev.txt` to install the app and the CI tools.
3. Check the database before writing. Leave `DATABASE_URL` unset for local SQLite.

> **Warning:** Agents need approval before applying migrations. See [[migrations]].

4. Run `python manage.py migrate`.
5. Follow the optional seed steps below before starting `python manage.py runserver`.

## Local demo league

> **Warning:** Keep `SEED_DEMO_LEAGUE` and `--force` off production. See [configuration](../../../README.md#configuration-environment-variables).

1. Run `python manage.py seed_league_data` to create sports.
2. Run `python manage.py seed_semester_seasons` to create seasons and divisions.
3. Run `python manage.py seed_facilities`. Without an active facility, the demo league creates teams but skips matches.
4. Set `DEMO_USERS_PASSWORD` locally and run `python manage.py seed_demo_users`. The command skips an empty password and resets existing demo passwords otherwise.
5. Run `python manage.py seed_demo_league --force`. The flag bypasses the environment switch only.

## Class league

Keep the roster outside the repository. Deploys never run this command.
Preview with `python manage.py seed_class_league --roster PATH --dry-run`.
Follow [Class league](../../../README.md#class-league) or the [Elastic Beanstalk steps](../../DATABASE.md#class-league-on-elastic-beanstalk) to apply it.
