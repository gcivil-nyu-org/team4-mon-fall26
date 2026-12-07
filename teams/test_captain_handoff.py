"""Captain handoff keeps the team and roster roles in sync (#298)."""

from django.test import TestCase
from django.urls import reverse

from notifications.models import Notification

from .models import Roster, Sport
from .tests import make_season, make_team, make_user, message_texts


class CaptainHandoffTests(TestCase):
    def setUp(self):
        Sport.objects.get_or_create(name="Soccer")
        self.season = make_season()
        self.captain = make_user("cap")
        self.player = make_user("player")
        self.team = make_team(self.captain, season=self.season)
        Roster.objects.create(team=self.team, player=self.player)
        Notification.objects.all().delete()
        self.url = reverse("teams:handoff_captain", args=[self.team.pk])
        self.detail = reverse("teams:detail", args=[self.team.pk])

    def test_captain_hands_off_and_can_then_leave(self):
        self.client.force_login(self.captain)
        response = self.client.post(
            self.url, {"new_captain": self.team.roster.get(player=self.player).pk}
        )

        self.assertRedirects(response, self.detail)
        self.team.refresh_from_db()
        self.assertEqual(self.team.captain_id, self.player.pk)
        self.assertEqual(
            self.team.roster.get(player=self.captain).role, Roster.Role.PLAYER
        )
        self.assertEqual(
            self.team.roster.get(player=self.player).role, Roster.Role.CAPTAIN
        )
        note = Notification.objects.get(recipient=self.player)
        self.assertIn("made you captain", note.verb)
        self.assertEqual(note.link, self.detail)
        self.assertFalse(Notification.objects.filter(recipient=self.captain).exists())
        self.assertTrue(
            any("You are now a player." in text for text in message_texts(response))
        )

        response = self.client.post(reverse("teams:leave", args=[self.team.pk]))
        self.assertRedirects(response, reverse("teams:list"))
        self.assertFalse(self.team.roster.filter(player=self.captain).exists())
        self.assertTrue(self.team.roster.filter(player=self.player).exists())

    def test_only_current_captain_can_handoff(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.post(self.url, {}).status_code, 403)
        self.team.refresh_from_db()
        self.assertEqual(self.team.captain_id, self.captain.pk)

    def test_cannot_choose_non_roster_player(self):
        outsider = make_user("outsider")
        self.client.force_login(self.captain)
        self.client.post(self.url, {"new_captain": outsider.pk})
        self.team.refresh_from_db()
        self.assertEqual(self.team.captain_id, self.captain.pk)
        self.assertEqual(
            self.team.roster.get(player=self.captain).role, Roster.Role.CAPTAIN
        )
        self.assertFalse(Notification.objects.exists())

    def test_handoff_page_lists_only_active_roster_players(self):
        placeholder = make_user("placeholder")
        placeholder.is_active = False
        placeholder.save(update_fields=["is_active"])
        Roster.objects.create(team=self.team, player=placeholder)
        self.client.force_login(self.captain)
        response = self.client.get(self.url)
        self.assertContains(response, "player")
        self.assertNotContains(response, "placeholder")

    def test_non_member_cannot_open_handoff_page(self):
        self.client.force_login(make_user("outsider"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
