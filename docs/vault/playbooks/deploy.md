# Playbook: Deploy

This playbook moves a change from a branch to `testing`, then to production.
Sources: [AGENTS.md](../../../AGENTS.md), [WORKFLOW.md](../../WORKFLOW.md), [DATABASE.md](../../DATABASE.md), `.travis.yml`, `.travis/deploy-testing.rb`, `.ebextensions/django.config`.
See also: [[overview]], [[migrations]], [[gotchas]], [[decisions]].

## Branch to testing

> **Warning:** `main` is production. Every push to `main` deploys to the live site. Do not commit, push or open a PR into `main` from your branch (`AGENTS.md`).

1. Create your branch from the latest `testing`: `git fetch origin && git checkout -b <yourname>/<short-description> origin/testing`.
2. Make the change. If the change touches a template, CSS file or page, follow [DESIGN.md](../../DESIGN.md).
3. Install the dev tools: `pip install -r requirements-dev.txt`.
4. Format the code: `black .`.
5. Run the CI checks. Travis runs the same commands (`.travis.yml`):

   ```bash
   black --check .
   flake8 .
   coverage run manage.py test --parallel auto
   coverage combine
   coverage report --fail-under=80
   python manage.py makemigrations --check --dry-run
   ```

6. Run the tests on Postgres if the change uses `select_for_update` or raw SQL ([DATABASE.md](../../DATABASE.md#postgres-in-ci-and-locally)):
   `DATABASE_URL='postgres://USER:PASSWORD@localhost:5432/playnyu' python manage.py test --parallel auto`.

> **Warning:** Do not commit or push directly to `testing`.

7. Push your branch. Open a PR into `testing`.
8. Put the issue number in the PR title. Write "Closes #N" in the description.
9. Wait for the Travis PR build. It runs two jobs: "Lint, tests and coverage (SQLite)" and "Tests on Postgres". PR builds never deploy.
10. Get a review from a person other than the author. That person merges the PR.

## Testing deploy

> **Warning:** Migrations run on real data. A failed `migrate` fails the deploy ([DATABASE.md](../../DATABASE.md)). Read [[migrations]] first if the PR has a migration.

11. Travis builds the push to `testing`. When both jobs pass, the SQLite job runs `ruby .travis/deploy-testing.rb`.
12. The script deploys to `playnyu-test` in `us-east-2`. It skips the deploy when `testing` has a newer commit.
13. The script retries while the environment is not Ready. It tries up to 31 times, 10 seconds apart.
14. Elastic Beanstalk runs the `container_commands` in `.ebextensions/django.config`, in key order:
    - `01_migrate`: `python manage.py migrate --noinput` (leader only).
    - `02_collectstatic`: `python manage.py collectstatic --noinput`.
    - `03_*`: account and seed commands, then `advance_season_states` and `grant_awards`. Each ends in `|| true`, so it never fails the deploy.
    - `04_fix_permissions`: `chown -R webapp:webapp .`.
15. If nothing new waits to deploy, run `eb deploy playnyu-test` from an up-to-date `testing` checkout ([DATABASE.md](../../DATABASE.md)).

## Verify on the testing site

16. Check that the Travis build on `testing` is green.
17. Open http://playnyu-test.eba-t3ythqtj.us-east-2.elasticbeanstalk.com/health/. Expect the plain text `ok` (`core/views.py`).
18. Check the change by hand on http://playnyu-test.eba-t3ythqtj.us-east-2.elasticbeanstalk.com/.
19. Sign in as a non-admin with the `TEST_PLAYER_*` account or a demo player (`demo.captain1@nyu.edu`, `demo.player1@nyu.edu`, ...). Passwords come from the environment, not the repo (`README.md`).
20. Move the ZenHub card to Review/QA until a person checks the change on the testing site (`AGENTS.md`).
21. Delete your branch after the PR merges. First make sure the state is `MERGED`: `gh pr view <N> --json state`.
22. Then run `git push origin --delete <branch> && git switch --detach origin/testing && git branch -D <branch>`.

## Testing to production

> **Warning:** Agents do not open the `testing` → `main` PR unless the user asks (`AGENTS.md`).

23. Make sure that these checks pass: the change is in `testing`, the `testing` build is green, and a person checked the testing site.
24. A teammate opens a PR from `testing` into `main`.
25. Get a review and a green Travis build. Then merge.

> **Warning:** Do not set `SEED_DEMO_LEAGUE` on production (`.ebextensions/django.config`, `README.md`).

26. Travis deploys `main` to `playnyu-prod` in `us-east-2` with the `elasticbeanstalk` provider (`.travis.yml`). Only the SQLite job deploys.
27. Open http://playnyu-prod.eba-ax4phmwp.us-east-2.elasticbeanstalk.com/health/. Expect `ok`.
28. If `main` gets a change that `testing` does not have, merge `main` back into `testing` through a PR. Do this before the next `testing` → `main` PR ([WORKFLOW.md](../../WORKFLOW.md)).
