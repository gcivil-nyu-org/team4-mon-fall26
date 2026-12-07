"""Captain announcements: pin a team chat message, show it, notify the team."""

from django.test import TestCase
from django.urls import reverse

from notifications.models import Notification

from .factories import add_player, make_direct, make_team, make_user
from .models import Conversation, Message


class AnnouncementFixtures(TestCase):
    def setUp(self):
        self.captain = make_user("cap", "Casey", "Cho")
        self.player = make_user("player", "Pat", "Lee")
        self.outsider = make_user("out")
        self.team = make_team(self.captain)
        add_player(self.team, self.player)
        self.chat = Conversation.for_team(self.team)
        self.message = Message.objects.create(
            conversation=self.chat, author=self.player, body="Practice moved to 6pm"
        )
        Notification.objects.all().delete()

    def pin_url(self, message=None, chat=None):
        return reverse(
            "chat:pin", args=[(chat or self.chat).pk, (message or self.message).pk]
        )

    def unpin_url(self, chat=None):
        return reverse("chat:unpin", args=[(chat or self.chat).pk])

    def thread_url(self, chat=None):
        return reverse("chat:conversation", args=[(chat or self.chat).pk])

    def pin(self, user=None):
        self.client.force_login(user or self.captain)
        return self.client.post(self.pin_url())


class PinTests(AnnouncementFixtures):
    def test_captain_pins_a_message(self):
        response = self.pin()
        self.assertRedirects(response, self.thread_url(), fetch_redirect_response=False)
        self.chat.refresh_from_db()
        self.assertEqual(self.chat.pinned_message, self.message)

    def test_pinning_notifies_the_team_but_not_the_captain(self):
        self.pin()
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.player)
        self.assertEqual(
            notification.verb, "Casey Cho pinned an announcement in Violets chat."
        )
        self.assertEqual(notification.link, self.thread_url())

    def test_pinning_the_same_message_again_sends_nothing(self):
        self.pin()
        self.pin()
        self.assertEqual(Notification.objects.count(), 1)

    def test_a_new_pin_replaces_the_old_one(self):
        self.pin()
        newer = Message.objects.create(
            conversation=self.chat, author=self.captain, body="Bring both kits"
        )
        self.client.post(self.pin_url(newer))
        self.chat.refresh_from_db()
        self.assertEqual(self.chat.pinned_message, newer)

    def test_players_cannot_pin(self):
        self.assertEqual(self.pin(self.player).status_code, 403)
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.pinned_message)

    def test_outsiders_get_404(self):
        self.assertEqual(self.pin(self.outsider).status_code, 404)

    def test_only_messages_of_this_chat(self):
        other = Conversation.for_team(make_team(self.captain, name="Bobcats"))
        stray = Message.objects.create(
            conversation=other, author=self.captain, body="Elsewhere"
        )
        self.client.force_login(self.captain)
        self.assertEqual(self.client.post(self.pin_url(stray)).status_code, 404)

    def test_direct_chats_have_no_pins(self):
        direct = make_direct(self.captain, self.player)
        message = Message.objects.create(
            conversation=direct, author=self.player, body="hi"
        )
        self.client.force_login(self.captain)
        response = self.client.post(self.pin_url(message, direct))
        self.assertEqual(response.status_code, 403)

    def test_pin_needs_post(self):
        self.client.force_login(self.captain)
        self.assertEqual(self.client.get(self.pin_url()).status_code, 405)

    def test_captain_unpins(self):
        self.pin()
        self.client.post(self.unpin_url())
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.pinned_message)

    def test_players_cannot_unpin(self):
        self.pin()
        self.client.force_login(self.player)
        self.assertEqual(self.client.post(self.unpin_url()).status_code, 403)

    def test_hidden_messages_cannot_be_pinned(self):
        Message.objects.filter(pk=self.message.pk).update(is_hidden=True)
        self.assertEqual(self.pin().status_code, 404)
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.pinned_message)

    def test_deleting_the_message_clears_the_pin(self):
        self.pin()
        self.message.delete()
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.pinned_message)


class DisplayTests(AnnouncementFixtures):
    def test_thread_shows_the_announcement(self):
        self.pin()
        self.client.force_login(self.player)
        response = self.client.get(self.thread_url())
        self.assertContains(response, 'id="announcement"')
        self.assertContains(response, "Practice moved to 6pm")
        self.assertNotContains(response, self.unpin_url())
        self.assertNotContains(response, self.pin_url())

    def test_captain_sees_pin_and_unpin_buttons(self):
        other = Message.objects.create(
            conversation=self.chat, author=self.player, body="See you there"
        )
        self.pin()
        response = self.client.get(self.thread_url())
        self.assertContains(response, self.unpin_url())
        self.assertContains(response, self.pin_url(other))
        # The pinned message has no Pin button.
        self.assertNotContains(response, self.pin_url())

    def test_team_page_shows_it_to_members_only(self):
        self.pin()
        url = reverse("teams:detail", args=[self.team.pk])
        self.client.force_login(self.player)
        response = self.client.get(url)
        self.assertContains(response, "Captain's announcement")
        self.assertContains(response, "Practice moved to 6pm")
        self.client.force_login(self.outsider)
        response = self.client.get(url)
        self.assertNotContains(response, "Captain's announcement")
        self.assertNotContains(response, "Practice moved to 6pm")

    def test_hidden_announcement_is_not_shown(self):
        self.pin()
        Message.objects.filter(pk=self.message.pk).update(is_hidden=True)
        self.client.force_login(self.player)
        response = self.client.get(self.thread_url())
        self.assertNotContains(response, 'id="announcement"')
        self.assertNotContains(response, "Practice moved to 6pm")
        response = self.client.get(reverse("teams:detail", args=[self.team.pk]))
        self.assertNotContains(response, "Captain's announcement")
        self.assertNotContains(response, "Practice moved to 6pm")

    def test_hidden_message_has_no_pin_button(self):
        Message.objects.filter(pk=self.message.pk).update(is_hidden=True)
        self.client.force_login(self.captain)
        response = self.client.get(self.thread_url())
        self.assertContains(response, "Removed by a League Admin")
        self.assertNotContains(response, self.pin_url())

    def test_no_announcement_no_card(self):
        self.client.force_login(self.player)
        response = self.client.get(reverse("teams:detail", args=[self.team.pk]))
        self.assertNotContains(response, "Captain's announcement")
