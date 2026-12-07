"""Kudos: who can give them, to whom, when, and where they show."""

import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from matches.models import Match, MatchAppearance
from matches.tests import MatchFixtures, make_user
from notifications.models import Notification

from .kudos import KUDOS_WINDOW, kudos_state, kudos_totals
from .models import Kudos

HOUR = datetime.timedelta(hours=1)


class KudosFixtures(MatchFixtures):
    def setUp(self):
        self.match = self.played(timezone.now() - 2 * HOUR)
        self.alex = self.named("alex", "Alex", "Lee")
        self.sam = self.named("sam", "Sam", "Kim")
        self.jo = self.named("jo", "Jo", "Park")
        for player, team in (
            (self.alex, self.home),
            (self.sam, self.home),
            (self.jo, self.away),
        ):
            MatchAppearance.objects.create(match=self.match, team=team, player=player)
        Notification.objects.all().delete()

    def named(self, username, first, last):
        user = make_user(username)
        user.first_name, user.last_name = first, last
        user.save()
        return user

    def played(self, start, **fields):
        values = dict(starts_at=start, ends_at=start + HOUR, home_score=2, away_score=1)
        values.update(fields)
        match = self.build(**values)
        match.save()
        return match

    def url(self, match=None):
        return reverse("profiles:give_kudos", args=[(match or self.match).pk])

    def give(self, giver, receiver, tag="", match=None):
        self.client.force_login(giver)
        return self.client.post(
            self.url(match), {"receiver": receiver.pk if receiver else "", "tag": tag}
        )


class GiveTests(KudosFixtures):
    def test_player_thanks_a_teammate(self):
        response = self.give(self.alex, self.sam, "hustle")
        self.assertRedirects(
            response,
            reverse("matches:detail", args=[self.match.pk]) + "#kudos",
            fetch_redirect_response=False,
        )
        kudos = Kudos.objects.get()
        self.assertEqual(
            (kudos.giver, kudos.receiver, kudos.team, kudos.tag),
            (self.alex, self.sam, self.home, "hustle"),
        )

    def test_the_receiver_is_notified(self):
        self.give(self.alex, self.sam, "defence")
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.sam)
        self.assertEqual(
            notification.verb,
            "Alex Lee gave you kudos for great defence in Violets vs Bobcats.",
        )

    def test_tag_is_optional(self):
        self.give(self.alex, self.sam)
        self.assertEqual(Kudos.objects.get().tag, "")
        self.assertEqual(
            Notification.objects.get().verb,
            "Alex Lee gave you kudos in Violets vs Bobcats.",
        )

    def test_one_per_match(self):
        self.give(self.alex, self.sam)
        self.give(self.alex, self.sam, "hustle")
        self.assertEqual(Kudos.objects.count(), 1)

    def test_not_to_an_opponent(self):
        self.give(self.alex, self.jo)
        self.assertFalse(Kudos.objects.exists())

    def test_not_to_yourself(self):
        self.give(self.alex, self.alex)
        self.assertFalse(Kudos.objects.exists())

    def test_not_to_a_teammate_who_did_not_play(self):
        bench = make_user("bench")
        self.give(self.alex, bench)
        self.assertFalse(Kudos.objects.exists())

    def test_not_from_someone_who_did_not_play(self):
        self.give(make_user("fan"), self.sam)
        self.assertFalse(Kudos.objects.exists())

    def test_bad_values_are_rejected(self):
        self.give(self.alex, self.sam, "best-ever")
        self.give(self.alex, None)
        self.client.post(self.url(), {"receiver": "x"})
        self.assertFalse(Kudos.objects.exists())

    def test_only_after_a_final_score(self):
        Match.objects.filter(pk=self.match.pk).update(home_score=None)
        self.give(self.alex, self.sam)
        Match.objects.filter(pk=self.match.pk).update(home_score=2, status="cancelled")
        self.give(self.alex, self.sam)
        self.assertFalse(Kudos.objects.exists())

    def test_window_closes_a_week_after_the_match(self):
        old = self.played(timezone.now() - KUDOS_WINDOW - 2 * HOUR)
        MatchAppearance.objects.create(match=old, team=self.home, player=self.alex)
        MatchAppearance.objects.create(match=old, team=self.home, player=self.sam)
        self.give(self.alex, self.sam, match=old)
        self.assertFalse(Kudos.objects.exists())

    def test_needs_post_and_login(self):
        self.assertEqual(self.client.post(self.url()).status_code, 302)
        self.client.force_login(self.alex)
        self.assertEqual(self.client.get(self.url()).status_code, 405)

    def test_database_blocks_self_kudos(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Kudos.objects.create(
                match=self.match, team=self.home, giver=self.alex, receiver=self.alex
            )


class DisplayTests(KudosFixtures):
    def detail(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("matches:detail", args=[self.match.pk]))

    def test_match_page_offers_teammates_only(self):
        response = self.detail(self.alex)
        self.assertContains(response, 'id="kudos"')
        state = kudos_state(self.match, self.alex)
        self.assertEqual(state["teammates"], [self.sam])
        # Only the Kudos card: the Match MVP card lists the opponents.
        html = response.content.decode()
        start = html.index('id="kudos"')
        end = html.index("</form>", start)
        card = html[start:end]
        self.assertIn(f'<option value="{self.sam.pk}">Sam Kim</option>', card)
        self.assertNotIn(f'<option value="{self.jo.pk}">', card)

    def test_match_page_shows_the_kudos_given(self):
        self.give(self.alex, self.sam, "teamwork")
        response = self.detail(self.alex)
        self.assertContains(response, "You gave kudos to")
        self.assertContains(response, "for teamwork")
        self.assertNotContains(response, self.url())

    def test_no_card_for_people_who_did_not_play(self):
        self.assertNotContains(self.detail(make_user("fan")), 'id="kudos"')
        self.assertIsNone(kudos_state(self.match, self.player))

    def test_no_card_before_the_result(self):
        Match.objects.filter(pk=self.match.pk).update(home_score=None)
        self.match.refresh_from_db()
        self.assertIsNone(kudos_state(self.match, self.alex))

    def test_closed_window_says_so(self):
        Match.objects.filter(pk=self.match.pk).update(
            starts_at=timezone.now() - KUDOS_WINDOW - 3 * HOUR,
            ends_at=timezone.now() - KUDOS_WINDOW - 2 * HOUR,
        )
        self.assertContains(self.detail(self.alex), "Kudos for this match have closed.")

    def test_profile_shows_totals_by_tag_but_not_givers(self):
        self.give(self.alex, self.sam, "hustle")
        other = self.played(timezone.now() - 30 * HOUR)
        for player in (self.alex, self.sam, self.player):
            MatchAppearance.objects.create(match=other, team=self.home, player=player)
        self.give(self.alex, self.sam, "hustle", match=other)
        self.give(self.player, self.sam, match=other)
        self.assertEqual(kudos_totals(self.sam), {"total": 3, "tags": [("Hustle", 2)]})
        self.client.force_login(self.jo)
        response = self.client.get(reverse("profiles:detail", args=[self.sam.pk]))
        self.assertContains(response, "Kudos")
        self.assertContains(response, "Hustle")
        self.assertNotContains(response, "Alex Lee")

    def test_profile_with_no_kudos(self):
        self.client.force_login(self.jo)
        response = self.client.get(reverse("profiles:detail", args=[self.sam.pk]))
        self.assertContains(response, "No kudos yet.")
