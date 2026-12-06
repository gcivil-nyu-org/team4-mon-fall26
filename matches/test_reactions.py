from django.db import IntegrityError, transaction
from django.urls import reverse

from .models import Match, MatchReaction
from .tests import MatchFixtures, make_user


class MatchReactionTests(MatchFixtures):
    def setUp(self):
        self.match = self.build(home_score=2, away_score=1)
        self.match.save()
        self.url = reverse("matches:toggle_reaction", args=[self.match.pk])

    def test_completed_match_shows_reaction_counts_and_selection(self):
        MatchReaction.objects.create(
            match=self.match, user=self.player, kind=MatchReaction.Kind.CHEER
        )
        viewer = make_user("reaction-viewer")
        self.client.force_login(viewer)

        response = self.client.get(reverse("matches:detail", args=[self.match.pk]))

        self.assertContains(response, "Reactions")
        self.assertContains(response, "Cheer")
        self.assertContains(response, 'aria-pressed="false"')
        self.assertEqual(
            [
                (row["kind"], row["count"], row["selected"])
                for row in response.context["reaction_summary"]
            ],
            [("cheer", 1, False), ("great_play", 0, False), ("hustle", 0, False)],
        )

    def test_viewer_can_add_and_remove_each_kind(self):
        self.client.force_login(self.player)

        response = self.client.post(self.url, {"kind": MatchReaction.Kind.CHEER})
        self.assertRedirects(
            response, reverse("matches:detail", args=[self.match.pk]) + "#reactions"
        )
        self.client.post(self.url, {"kind": MatchReaction.Kind.HUSTLE})
        self.assertEqual(
            MatchReaction.objects.filter(match=self.match, user=self.player).count(), 2
        )
        self.client.post(self.url, {"kind": MatchReaction.Kind.CHEER})
        self.assertFalse(
            MatchReaction.objects.filter(
                match=self.match, user=self.player, kind=MatchReaction.Kind.CHEER
            ).exists()
        )
        self.assertTrue(
            MatchReaction.objects.filter(
                match=self.match, user=self.player, kind=MatchReaction.Kind.HUSTLE
            ).exists()
        )

    def test_unscored_and_cancelled_matches_cannot_be_reacted_to(self):
        self.client.force_login(self.player)
        unscored = self.build()
        unscored.save()
        cancelled = self.build(status=Match.Status.CANCELLED)
        cancelled.save()

        for match in (unscored, cancelled):
            response = self.client.post(
                reverse("matches:toggle_reaction", args=[match.pk]),
                {"kind": MatchReaction.Kind.CHEER},
            )
            self.assertEqual(response.status_code, 404)

    def test_invalid_kind_and_get_are_rejected(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.post(self.url, {"kind": "wow"}).status_code, 400)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(MatchReaction.objects.filter(match=self.match).exists())

    def test_database_enforces_one_reaction_per_user_and_kind(self):
        MatchReaction.objects.create(
            match=self.match, user=self.player, kind=MatchReaction.Kind.CHEER
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            MatchReaction.objects.create(
                match=self.match, user=self.player, kind=MatchReaction.Kind.CHEER
            )

    def test_database_rejects_unknown_kind(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            MatchReaction.objects.create(match=self.match, user=self.player, kind="wow")

    def test_detail_hides_reactions_before_a_result(self):
        unscored = self.build()
        unscored.save()
        self.client.force_login(self.player)

        response = self.client.get(reverse("matches:detail", args=[unscored.pk]))

        self.assertNotContains(response, "Reactions")
        self.assertEqual(response.context["reaction_summary"], [])

    def test_detail_hides_reactions_for_cancelled_match(self):
        cancelled = self.build(status=Match.Status.CANCELLED)
        cancelled.save()
        self.client.force_login(self.player)

        response = self.client.get(reverse("matches:detail", args=[cancelled.pk]))

        self.assertNotContains(response, "Reactions")
