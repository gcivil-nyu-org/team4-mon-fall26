"""Tests for Sentry configuration and event privacy filtering."""

from unittest.mock import patch

from django.test import SimpleTestCase

from playnyu.error_tracking import (
    initialize_sentry,
    scrub_sentry_breadcrumb,
    scrub_sentry_event,
)


class SentryInitializationTests(SimpleTestCase):
    def test_missing_dsn_leaves_error_tracking_disabled(self):
        with patch("sentry_sdk.init") as sentry_init:
            self.assertFalse(initialize_sentry("", "testing"))

        sentry_init.assert_not_called()

    def test_dsn_configures_django_integration_and_privacy_filters(self):
        with patch("sentry_sdk.init") as sentry_init:
            self.assertTrue(initialize_sentry("https://example@sentry/1", "testing"))

        options = sentry_init.call_args.kwargs
        self.assertEqual(options["environment"], "testing")
        self.assertFalse(options["send_default_pii"])
        self.assertEqual(options["before_send"], scrub_sentry_event)
        self.assertEqual(options["before_breadcrumb"], scrub_sentry_breadcrumb)
        self.assertEqual(
            options["integrations"][0].__class__.__name__, "DjangoIntegration"
        )


class SentryPrivacyTests(SimpleTestCase):
    def test_event_removes_request_data_and_user_identity(self):
        event = {
            "message": "Failed for student@nyu.edu",
            "user": {"id": "123", "email": "student@nyu.edu"},
            "request": {
                "method": "POST",
                "url": "https://playnyu.example/verify/uid/abc-token/?email=x%40nyu.edu",
                "headers": {"Authorization": "Bearer secret"},
                "cookies": {"sessionid": "secret"},
                "data": {"password": "secret", "email": "student@nyu.edu"},
                "env": {"API_TOKEN": "secret"},
                "query_string": "email=student%40nyu.edu",
            },
        }

        result = scrub_sentry_event(event, {})

        self.assertNotIn("user", result)
        self.assertEqual(result["message"], "Failed for [Filtered email]")
        self.assertEqual(
            result["request"],
            {
                "method": "POST",
                "url": "https://playnyu.example/verify/[Filtered]/[Filtered]/",
            },
        )
        self.assertIn("data", event["request"])

    def test_event_redacts_credentials_and_breadcrumb_payloads(self):
        event = {
            "exception": {"values": [{"value": "token=abc Bearer secret"}]},
            "breadcrumbs": {
                "values": [
                    {
                        "message": "Contact student@nyu.edu",
                        "data": {"password": "secret", "email": "student@nyu.edu"},
                    }
                ]
            },
            "extra": {
                "api_key": "secret",
                "username": "muskan",
                "note": "secret=abc",
            },
        }

        result = scrub_sentry_event(event, {})

        self.assertEqual(
            result["exception"]["values"][0]["value"],
            "token=[Filtered] Bearer [Filtered]",
        )
        self.assertEqual(result["extra"]["api_key"], "[Filtered]")
        self.assertEqual(result["extra"]["username"], "[Filtered]")
        self.assertEqual(result["extra"]["note"], "secret=[Filtered]")
        self.assertEqual(
            result["breadcrumbs"]["values"][0]["message"],
            "Contact [Filtered email]",
        )
        self.assertNotIn("data", result["breadcrumbs"]["values"][0])

    def test_breadcrumb_drops_data_and_redacts_message(self):
        breadcrumb = {
            "message": "Request for student@nyu.edu",
            "data": {"password": "secret"},
        }

        result = scrub_sentry_breadcrumb(breadcrumb, {})

        self.assertEqual(result, {"message": "Request for [Filtered email]"})
