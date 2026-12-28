# Overview

PlayNYU is a Django app with server-rendered templates and no JavaScript framework (`AGENTS.md`).
Related notes: [[gotchas]], [[decisions]], [[deploy]], [[migrations]].

## Django apps

The order matches `INSTALLED_APPS` in `playnyu/settings.py`.

- `core`: home dashboard, League Admin overview, fair page and `/health/` check. It has no models.
- `teams`: sports, event types, seasons, divisions, teams, rosters, free-agent requests and team follows.
- `profiles`: player profiles and kudos between teammates.
- `accounts`: sign up, email verification, log in, roles, rate limits and placeholder accounts.
- `facilities`: NYU and NYC facilities, the map and facility pages.
- `matches`: matches, schedule, scores, player stats, standings, round-robin, MVP votes and picks.
- `notifications`: in-app notifications for one user.
- `chat`: team, direct and group chat, blocking and moderation.
- `forums`: forum topics and flat replies, filed under one sport or General.
- `audit`: `audit/signals.py` logs changes to teams, seasons, sports, matches, and facilities. `AuditMiddleware` supplies the current user.
- `awards`: badges, with the catalog, the rules and the `grant_awards` command.
- `sportsmanship`: one 1-to-5 sportsmanship rating per team per match, from the match official.
- `pickup`: drop-in pickup games with RSVP and a waitlist.

## Key entry points

- Settings: `playnyu/settings.py`.
- Database choice: `playnyu/settings.py` passes `DATABASE_URL` to `database_config` in `playnyu/database.py`.
- Root URLs: `playnyu/urls.py`. `core` mounts at `/`. `audit` and `awards` have no URL prefix.
- Base template: `templates/base.html`. Every page extends it.
- Shared partials: `templates/components/`.
- WSGI: `playnyu.wsgi:application` (`.ebextensions/django.config`).

## Where to change shared behavior

- Check League Admin access in `accounts/roles.py`. Keep role changes and their transactional checks in `accounts/role_admin.py`.
- Edit player and captain pages in `teams/views.py`. Edit league setup and free-agent placement in `teams/setup_views.py`.
- Handle reports in `chat/moderation.py`. Hide chat messages to preserve history. Audit deletions of forum posts and match comments.
- Look in `matches/leaderboards.py` for visibility filters, `matches/stats.py` for totals and `matches/standings.py` for tie handling.
- Change shared venue selection and match creation in `matches/management/seeding.py`. Each command still owns its schedule and score rules.

## Main data flow

Verified in `teams/models.py` and `matches/models.py`.

1. A `Sport` owns `EventType` rows.
2. A `Season` links to one `Sport`, or to none for "any sport".
3. A `Division` belongs to one `Season`. Divisions are optional.
4. A `Team` links to a `Sport`, an optional `Season`, an optional `Division`, and a captain.
5. A `Roster` row puts one player on one `Team`.
6. A `FreeAgentRequest` asks for a place in a `Season` and `Sport`.
7. A `Match` links a `Season`, a home `Team`, an away `Team` and a `Facility`.
8. Results hang off a `Match`: `MatchPeriodScore`, `PlayerStat` and `MatchAppearance`.
9. `awards` reads stored results and writes `PlayerAward` rows.

A season moves through `draft`, `open`, `active` and `closed` (`teams/season_rules.py`, [E2_CONTRACT.md](../E2_CONTRACT.md)).

## Environments

All environments fall back to SQLite when `DATABASE_URL` is empty or missing.

| Environment | Branch | Intended database | URL |
|---|---|---|---|
| Local | any | SQLite `db.sqlite3` | http://127.0.0.1:8000/ |
| Testing (`playnyu-test`) | `testing` | Postgres on Neon | http://playnyu-test.eba-t3ythqtj.us-east-2.elasticbeanstalk.com/ |
| Production (`playnyu-prod`) | `main` | Postgres on Neon | http://playnyu-prod.eba-ax4phmwp.us-east-2.elasticbeanstalk.com/ |

Sources: `README.md`, [DATABASE.md](../DATABASE.md), `.travis.yml`. Both AWS environments are in `us-east-2`.

## Repo docs

- [WORKFLOW.md](../WORKFLOW.md): branches, PRs, definition of done.
- [DESIGN.md](../DESIGN.md): UI design system. Read it before template or CSS work.
- [DATABASE.md](../DATABASE.md): `DATABASE_URL`, Neon, migrations on deploy.
- [E2_CONTRACT.md](../E2_CONTRACT.md): sports, seasons, divisions and the E2 data migration.
- [DATA.md](../DATA.md), [BACKUP_RESTORE.md](../BACKUP_RESTORE.md), [ERROR_TRACKING.md](../ERROR_TRACKING.md), [PROFILE_EDITING.md](../PROFILE_EDITING.md), [PLAN.md](../PLAN.md), [IDEAS.md](../IDEAS.md).
- Agent rules: [AGENTS.md](../../AGENTS.md).
