import json
import logging
import sys

from django.test import SimpleTestCase

from playnyu.logging import SensitiveJSONFormatter


class SensitiveJSONFormatterTests(SimpleTestCase):
    def setUp(self):
        self.formatter = SensitiveJSONFormatter()

    def make_record(self, message, exc_info=None):
        return logging.LogRecord(
            name="accounts.views",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg=message,
            args=(),
            exc_info=exc_info,
        )

    def test_format_outputs_json_and_redacts_sensitive_message_data(self):
        record = self.make_record(
            "Login for player@nyu.edu password=hunter2 token=signed-token "
            "Authorization: Bearer header-token "
            "/accounts/verify/encoded-user/email-token/"
        )

        event = json.loads(self.formatter.format(record))

        self.assertEqual(event["level"], "ERROR")
        self.assertEqual(event["logger"], "accounts.views")
        self.assertIn("[redacted-email]", event["message"])
        self.assertNotIn("player@nyu.edu", event["message"])
        for secret in ("hunter2", "signed-token", "header-token", "email-token"):
            self.assertNotIn(secret, event["message"])

    def test_redacts_json_credential_fields(self):
        event = json.loads(
            self.formatter.format(
                self.make_record(
                    '{"password":"hunter2", "token":"signed-token", '
                    '"authorization":"Bearer header-token"}'
                )
            )
        )

        for secret in ("hunter2", "signed-token", "header-token"):
            self.assertNotIn(secret, event["message"])

    def test_redacts_sensitive_data_in_exception_output(self):
        try:
            raise ValueError("Failed for player@nyu.edu token=signed-token")
        except ValueError:
            record = self.make_record("Request failed", sys.exc_info())

        event = json.loads(self.formatter.format(record))

        self.assertIn("exception", event)
        self.assertNotIn("player@nyu.edu", event["exception"])
        self.assertNotIn("signed-token", event["exception"])

    def test_redacts_email_at_the_end_of_a_sentence(self):
        event = json.loads(
            self.formatter.format(self.make_record("Invite sent to player@nyu.edu."))
        )

        self.assertEqual(event["message"], "Invite sent to [redacted-email].")
