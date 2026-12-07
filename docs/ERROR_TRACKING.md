# Error tracking

PlayNYU sends unhandled Django exceptions to Sentry when `SENTRY_DSN` is set.
The SDK reads no credentials from the repository. Without the DSN, error
reporting stays disabled, which is the default for local development.

## Configure Elastic Beanstalk

Create a Sentry project for the Python/Django application, then set its project
DSN separately in the testing and production Elastic Beanstalk environments:

```sh
eb setenv SENTRY_DSN='https://<key>@<host>/<project>' SENTRY_ENVIRONMENT=testing -e playnyu-test
eb setenv SENTRY_DSN='https://<key>@<host>/<project>' SENTRY_ENVIRONMENT=production -e playnyu-prod
```

Run these commands from a configured Elastic Beanstalk CLI checkout. Keep the
real DSN out of the repository, issues, and pull requests. The DSN is a
write-only project key; keep it in the environment configuration and rotate it
if it is exposed.

Sentry captures Django exceptions only after it is configured. The SDK does
not enable tracing or profiling here. Before sending an event, PlayNYU removes
request headers, cookies, bodies, query strings, WSGI environment values, and
user identity. It also filters email addresses, common credential strings,
and email-verification URL tokens from event text and breadcrumbs.

## Verify the testing environment

After the change is deployed to `playnyu-test` and the Sentry DSN is configured,
run this one-off command on the testing instance using the Elastic Beanstalk
SSH/instance shell:

```sh
cd /var/app/current
set -a && . /opt/elasticbeanstalk/deployment/env && set +a
/var/app/venv/*/bin/python manage.py shell -c 'import sentry_sdk; sentry_sdk.capture_message("PlayNYU testing Sentry verification")'
```

Confirm the message appears in the Sentry project with environment `testing`,
then remove the verification event from the project if desired. This check
requires access to the Sentry project and the testing Elastic Beanstalk
instance; it cannot run from a local checkout.
