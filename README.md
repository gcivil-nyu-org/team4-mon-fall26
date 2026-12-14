# team4-mon-fall26 (PlayNYU)

[![Build Status](https://app.travis-ci.com/gcivil-nyu-org/team4-mon-fall26.svg?branch=main)](https://app.travis-ci.com/gcivil-nyu-org/team4-mon-fall26)
[![Coverage Status](https://coveralls.io/repos/github/gcivil-nyu-org/team4-mon-fall26/badge.svg?branch=muskan/issue158-hidden-messages)](https://coveralls.io/github/gcivil-nyu-org/team4-mon-fall26?branch=muskan/issue158-hidden-messages)

Django project for Team 4.

## Links
- Prod: http://playnyu-prod.eba-ax4phmwp.us-east-2.elasticbeanstalk.com/
- Testing: http://playnyu-test.eba-t3ythqtj.us-east-2.elasticbeanstalk.com/ (deploys from `testing`)

## Docs

Team docs live in [`docs/`](docs/). Link to them instead of copying their content into PRs, chats or prompts.

| Doc | What it covers | Read it when |
|---|---|---|
| [docs/WORKFLOW.md](docs/WORKFLOW.md) | Branches, pull requests, definition of done, working agreements | Before your first PR, and whenever you're unsure where code goes |
| [docs/DESIGN.md](docs/DESIGN.md) | The UI design system: stack, tokens, components, page recipes, UI PR checklist | Before touching any template, CSS or page |
| [docs/E2_CONTRACT.md](docs/E2_CONTRACT.md) | E2 rules: sports, event types, season lifecycle, divisions, data migration | Before working on #106, #107, #108 or #109 |
| [docs/DATA.md](docs/DATA.md) | Facility data: dataset choice, sport codes, dictionary, quality, permits | Before touching facility data, the import or the seed files |
| [docs/DATABASE.md](docs/DATABASE.md) | Database setup: `DATABASE_URL`, Postgres on Neon, migrations on deploy, testing on Postgres | Before setting up an environment, or when using `select_for_update` or raw SQL |
| [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) | Backup and restore rehearsal on Neon | When verifying database recovery |
| [docs/ERROR_TRACKING.md](docs/ERROR_TRACKING.md) | Sentry setup, privacy filtering and testing environment verification | When configuring or verifying error tracking |
| [docs/PROFILE_EDITING.md](docs/PROFILE_EDITING.md) | Editable profile fields, validation, privacy and save behavior | When changing profile editing or its design docs |
| [docs/PLAN.md](docs/PLAN.md) | Roadmap for E5/E6/E7/E9: what is on `testing`, the Nov 9–15 wave, and what remains | Before picking up results, notifications, chat, or secure/observe work |
| [docs/vault/](docs/vault/00-index.md) | Shared agent memory (Obsidian vault): overview, gotchas, decisions, playbooks, session logs, eval cases | At the start and end of each non-trivial task |
| [docs/IDEAS.md](docs/IDEAS.md) | Backlog of feature ideas: leaderboards, awards, MVP, social, stats, playoffs and tournaments, esports, campus events | Before you plan a new sprint or pitch a feature |

Coding agents start from [AGENTS.md](AGENTS.md), which points to these docs. To add a doc: one topic per file in `docs/`, named in caps like the ones above, with a row added to this table in the same PR.

## Branches

- `main`: production (deploys to the production AWS account)
- `testing`: testing (deploys to the testing AWS account)

Work lands on `testing` first. Only tested changes are merged into `main`.

## Local setup

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/ to see the home page and http://127.0.0.1:8000/health/ for the health check.

## Run the tests

```bash
python manage.py test --parallel auto
```

## CI and deployment (Travis CI)

Every pull request, and every push to `testing` or `main`, runs two jobs (`.travis.yml`):

- **Lint, tests and coverage (SQLite):** `black --check`, `flake8`, the tests, a coverage check
  (at least 80%), and a check that fails the build when a model change has no migration.
- **Tests on Postgres:** the tests again on Postgres 17, because SQLite ignores some database
  behavior, such as `select_for_update` ([docs/DATABASE.md](docs/DATABASE.md)).

When both jobs pass, a push to `testing` deploys to the testing environment and a push to
`main` deploys to production (`playnyu-prod`, us-east-2). Pull request builds never deploy.

Run the same checks locally:

```bash
pip install -r requirements-dev.txt
black --check .
flake8 .
coverage run manage.py test --parallel auto && coverage combine && coverage report --fail-under=80
python manage.py makemigrations --check --dry-run
```

To run the tests on Postgres locally, see [docs/DATABASE.md](docs/DATABASE.md).

Travis needs these variables (Settings > Environment Variables, "Display value in build log" off):

| Variable | Used for |
|---|---|
| `AWS_ACCESS_KEY_ID_PROD`, `AWS_SECRET_ACCESS_KEY_PROD` | Deploy to production |
| `AWS_ACCESS_KEY_ID_TESTING`, `AWS_SECRET_ACCESS_KEY_TESTING` | Deploy to testing |
| `COVERALLS_REPO_TOKEN` | Send coverage to Coveralls (optional: without it, the upload is skipped) |

## Configuration (environment variables)

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_DEBUG` | `True` | Set to `False` on AWS |
| `DJANGO_SECRET_KEY` | dev-only key (only when debug is on) | Required when `DJANGO_DEBUG=False` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated; add the AWS hostname |
| `DATABASE_URL` | unset (uses SQLite) | Set on AWS to a persistent database; see [docs/DATABASE.md](docs/DATABASE.md) |
| `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | unset (emails print to the console) | Set to send real verification and team invite emails over SMTP |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` | unset | Admin user created on deploy if it doesn't exist |
| `TEST_PLAYER_EMAIL`, `TEST_PLAYER_PASSWORD` | unset | Regular player account created on each deploy (testing site only) |
| `DEMO_USERS_PASSWORD` | unset | Password for the demo players created on each deploy (`demo.captain1@nyu.edu` to `demo.captain4@nyu.edu`, `demo.player1@nyu.edu` to `demo.player10@nyu.edu`; testing site only). Locally: `DEMO_USERS_PASSWORD=... python manage.py seed_demo_users` |
| `SEED_DEMO_LEAGUE` | unset | Set to any value on the testing site only. Each deploy then runs `seed_demo_league`, which adds demo teams and matches to this semester's seasons. Never set it on production |
| `SEED_DEMO_SEASON` | unset | Retired. It does nothing: `seed_league_data` no longer creates the plain "Fall 2026" season. Remove it with `eb setenv SEED_DEMO_SEASON=` |

Each deploy also runs `seed_league_data` (sports) and then `seed_semester_seasons` (this and next semester's season for every sport). Run them locally in that order: `python manage.py seed_league_data && python manage.py seed_semester_seasons`. Add `--today YYYY-MM-DD` to `seed_semester_seasons` to try another date. `seed_league_data --demo-season` is retired and does nothing. No seed command changes or deletes an existing plain "Fall 2026" season.

Each deploy then runs `advance_season_states`. It makes an open season active on the day after its "Registration closes on" date, and an active season closed on the day after its end date. It skips draft seasons, seasons with no such date, and seasons with automatic state changes off. A deploy does not happen every day, so run the command daily on the server to change states on time. A cron example for the Elastic Beanstalk instance (not installed by this repo), at 05:10 UTC:

```
10 5 * * * root cd /var/app/current && set -a && . /opt/elasticbeanstalk/deployment/env && set +a && /var/app/venv/*/bin/python manage.py advance_season_states >> /var/log/advance_season_states.log 2>&1
```

Locally: `python manage.py advance_season_states --dry-run` lists the changes and saves nothing. It also takes `--today YYYY-MM-DD`.

Each deploy then runs `grant_awards`. It gives players the badges their results earn (rules in `awards/rules.py`, names in `awards/catalog.py`) and removes badges a score correction took away. Only counted matches in non-draft seasons count, and season badges (Champion, Unbeaten, Iron player) wait for the season to close. A badge earned in the last 7 days sends a notification; older ones are saved quietly, so the first run doesn't flood anyone. Run it daily next to `advance_season_states` so badges arrive soon after a score (same cron pattern, `grant_awards` in place of the command). Locally: `python manage.py grant_awards --dry-run` lists the changes and saves nothing. It also takes `--today YYYY-MM-DD` and `--no-notify`.

`seed_demo_league` puts four demo teams ("Demo Violets", "Demo Bobcats", "Demo Torches", "Demo Arches") in each of this semester's seasons, with demo players as captains and roster members. It then schedules a round-robin: half the matches are played with scores, half are upcoming. It only adds what is missing and never changes existing teams or matches. Its demo rows create no notifications and no audit log rows. It needs the demo players, the seasons and the facilities, so run it last. Locally, use `--force` in place of the variable: `python manage.py seed_demo_league --force`. It also takes `--today YYYY-MM-DD`.

### Class league

`seed_class_league --roster PATH` creates a class league from a roster JSON file. The file format is in the docstring of `matches/management/commands/seed_class_league.py`. The command creates teams, placeholder players and a half-played double round-robin in this semester's seasons. The `leader` team is first in every sport. It sends no email, creates no notifications or audit rows, and a second run creates nothing new. It is not in `.ebextensions`: run it once by hand. Add `--dry-run` to see what it would create, and `--today YYYY-MM-DD` to try another date.

The roster file holds real names and emails. Keep it out of the repo: `.gitignore` lists `class-league-roster*.json`. See [docs/DATABASE.md](docs/DATABASE.md#class-league-on-elastic-beanstalk) to run it on Elastic Beanstalk.

## Project layout

```
manage.py
playnyu/        project settings, root URLs and the database setting
core/           home dashboard, League Admin overview and health check
accounts/       sign up, email verification, log in and the roles page
profiles/       player profiles
teams/          sports, event types, seasons, divisions, teams, rosters and free agents
matches/        matches, the schedule, scores and stats, standings and round-robin scheduling
facilities/     NYU and NYC facilities, the map and facility pages
chat/           team, direct and group chat, blocking, and the moderation queue
forums/         forum topics and replies
notifications/  in-app notifications
audit/          audit log of League Admin changes
awards/         badges: the catalog, the rules and the grant_awards command
templates/      the base layout and shared partials (templates/components/)
static/         CSS and JavaScript
docs/           team docs (see Docs above)
.ebextensions/  Elastic Beanstalk deploy config
```

Database: SQLite locally (`db.sqlite3`, not committed), Postgres on Neon for the deployed sites ([docs/DATABASE.md](docs/DATABASE.md)).
