from django.test import TestCase
from django.urls import reverse

from accounts.roles import LEAGUE_ADMIN_ROLE, assign_role

from .factories import make_direct, make_group, make_team, make_user, post_message
from .models import Message


class ModerationQueueTests(TestCase):
    def setUp(self):
        self.admin = make_user("leagueadmin")
        assign_role(self.admin, LEAGUE_ADMIN_ROLE)
        self.captain = make_user("cap")
        self.team = make_team(self.captain)
        self.flagged = post_message(
            self.team.conversation,
            self.captain,
            body="Flagged post",
            is_flagged=True,
            report_reason="Please review.",
        )
        self.clean = post_message(
            self.team.conversation, self.captain, body="Fine post"
        )

    def queue_url(self):
        return reverse("chat:moderation_queue")

    def moderate_url(self):
        return reverse("chat:moderate", args=[self.flagged.pk])

    def test_non_admin_denied(self):
        self.client.force_login(self.captain)
        response = self.client.get(self.queue_url())
        self.assertEqual(response.status_code, 403)

    def test_non_admin_cannot_moderate(self):
        self.client.force_login(self.captain)
        response = self.client.post(self.moderate_url(), {"action": "hide"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Message.objects.filter(pk=self.flagged.pk).exists())

    def test_admin_sees_only_flagged(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.queue_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Flagged post")
        self.assertNotContains(response, "Fine post")

    def test_chat_rejects_the_public_post_delete_action(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.moderate_url(), {"action": "delete"})
        self.assertRedirects(response, self.queue_url())
        self.flagged.refresh_from_db()
        self.assertTrue(self.flagged.is_flagged)
        self.assertFalse(self.flagged.is_hidden)

    def test_admin_dismiss_keeps_message(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.moderate_url(), {"action": "dismiss"})
        self.assertRedirects(response, self.queue_url())
        message = Message.objects.get(pk=self.flagged.pk)
        self.assertFalse(message.is_flagged)
        self.assertEqual(message.report_reason, "")

    def test_admin_hide_preserves_message_and_removes_it_from_queue(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.moderate_url(), {"action": "hide"})
        self.assertRedirects(response, self.queue_url())
        message = Message.objects.get(pk=self.flagged.pk)
        self.assertTrue(message.is_hidden)
        self.assertFalse(message.is_flagged)
        self.assertFalse(Message.objects.filter(is_flagged=True).exists())
        self.assertTrue(Message.objects.filter(pk=self.clean.pk).exists())

    def test_empty_queue_state(self):
        Message.objects.filter(is_flagged=True).delete()
        self.client.force_login(self.admin)
        response = self.client.get(self.queue_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No flagged messages")


class ModerationLabelTests(TestCase):
    def setUp(self):
        self.admin = make_user("leagueadmin")
        assign_role(self.admin, LEAGUE_ADMIN_ROLE)
        self.captain = make_user("cap", first_name="Cap")
        self.queue_url = reverse("chat:moderation_queue")

    def test_reported_direct_message_in_queue_with_label(self):
        friend = make_user("bea", first_name="Bea")
        direct = make_direct(self.captain, friend)
        post_message(
            direct,
            friend,
            body="Reported dm",
            is_flagged=True,
            report_reason="This message is threatening.",
        )
        post_message(direct, friend, body="Legacy report", is_flagged=True)
        self.client.force_login(self.admin)
        response = self.client.get(self.queue_url)
        self.assertContains(response, "Direct message")
        self.assertContains(response, "Reported dm")
        self.assertContains(response, "This message is threatening.")
        self.assertContains(response, "No reason provided.")

    def test_reported_group_message_label(self):
        group = make_group(self.captain, make_user("bea"), title="Pickup crew")
        post_message(group, self.captain, body="Reported group", is_flagged=True)
        self.client.force_login(self.admin)
        response = self.client.get(self.queue_url)
        self.assertContains(response, "Group: Pickup crew")

    def test_admin_hides_direct_message_without_deleting_it(self):
        friend = make_user("bea", first_name="Bea")
        direct = make_direct(self.captain, friend)
        flagged = post_message(
            direct,
            friend,
            body="Bad dm",
            is_flagged=True,
            report_reason="Threatening message",
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("chat:moderate", args=[flagged.pk]),
            {"action": "hide"},
            follow=True,
        )
        self.assertContains(response, "Message hidden from Direct message.")
        flagged.refresh_from_db()
        self.assertTrue(Message.objects.filter(pk=flagged.pk).exists())
        self.assertTrue(flagged.is_hidden)
        self.assertFalse(flagged.is_flagged)
        self.assertEqual(flagged.report_reason, "")

    def test_hidden_message_is_a_placeholder_in_thread_and_inbox(self):
        friend = make_user("bea", first_name="Bea")
        direct = make_direct(self.captain, friend)
        flagged = post_message(direct, friend, body="Secret body", is_flagged=True)
        self.client.force_login(self.admin)
        self.client.post(
            reverse("chat:moderate", args=[flagged.pk]), {"action": "hide"}
        )

        self.client.force_login(self.captain)
        thread = self.client.get(reverse("chat:conversation", args=[direct.pk]))
        self.assertContains(thread, "Removed by a League Admin")
        self.assertNotContains(thread, "Secret body")
        self.assertNotContains(thread, 'class="fw-medium">Bea</div>')
        self.assertNotContains(thread, "Report</a>")

        inbox = self.client.get(reverse("chat:inbox"))
        self.assertContains(inbox, "Removed by a League Admin")
        self.assertNotContains(inbox, "Secret body")
        self.assertNotContains(inbox, "Bea:")

    def test_hidden_message_cannot_be_reported_again(self):
        friend = make_user("bea", first_name="Bea")
        direct = make_direct(self.captain, friend)
        flagged = post_message(direct, friend, body="Secret body", is_flagged=True)
        self.client.force_login(self.admin)
        self.client.post(
            reverse("chat:moderate", args=[flagged.pk]), {"action": "hide"}
        )

        self.client.force_login(self.captain)
        response = self.client.get(reverse("chat:flag", args=[direct.pk, flagged.pk]))
        self.assertEqual(response.status_code, 404)

    def test_admin_cannot_open_unreported_direct_chat(self):
        friend = make_user("bea")
        direct = make_direct(self.captain, friend)
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("chat:conversation", args=[direct.pk])).status_code,
            404,
        )

    def test_queue_shows_no_email(self):
        friend = make_user("bea", first_name="Bea")
        direct = make_direct(self.captain, friend)
        post_message(direct, friend, body="Reported dm", is_flagged=True)
        self.client.force_login(self.admin)
        response = self.client.get(self.queue_url)
        self.assertNotContains(response, "bea@nyu.edu")
        self.assertContains(response, "Bea")


class ModerationOnlyReportedTests(TestCase):
    """Admins act only on reported messages, never on unreported chats."""

    def setUp(self):
        self.admin = make_user("leagueadmin")
        assign_role(self.admin, LEAGUE_ADMIN_ROLE)
        self.alex = make_user("alex", first_name="Alex")
        self.bea = make_user("bea", first_name="Bea")
        direct = make_direct(self.alex, self.bea)
        self.private = post_message(direct, self.bea, body="Private dm")
        self.client.force_login(self.admin)

    def moderate(self, action):
        return self.client.post(
            reverse("chat:moderate", args=[self.private.pk]), {"action": action}
        )

    def test_hide_unreported_direct_message_is_404(self):
        self.assertEqual(self.moderate("hide").status_code, 404)
        self.assertTrue(Message.objects.filter(pk=self.private.pk).exists())

    def test_dismiss_unreported_direct_message_is_404(self):
        self.assertEqual(self.moderate("dismiss").status_code, 404)
        message = Message.objects.get(pk=self.private.pk)
        self.assertFalse(message.is_flagged)
        self.assertEqual(message.body, "Private dm")
