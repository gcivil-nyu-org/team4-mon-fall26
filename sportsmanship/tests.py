"""Sportsmanship: who rates, saving and clearing, and the team average."""

from django.db import IntegrityError, transaction
from django.urls import reverse

from matches.models import Match
from matches.tests import MatchFixtures, make_user

from .models import SportsmanshipRating
from .rules import can_rate, team_average


class RatingFixtures(MatchFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.keeper = make_user("keeper", scorekeeper=True)

    def setUp(self):
        self.match = self.build(home_score=2, away_score=1, scorekeeper=self.keeper)
        self.match.save()
        self.url = reverse("sportsmanship:rate", args=[self.match.pk])

    def data(self, home="", away="", home_note="", away_note=""):
        return {
            f"team{self.home.pk}-rating": home,
            f"team{self.home.pk}-note": home_note,
            f"team{self.away.pk}-rating": away,
            f"team{self.away.pk}-note": away_note,
        }

    def post(self, user, **values):
        self.client.force_login(user)
        return self.client.post(self.url, self.data(**values))


class WhoRatesTests(RatingFixtures):
    def test_scorekeeper_and_league_admin(self):
        self.assertTrue(can_rate(self.keeper, self.match))
        self.assertTrue(can_rate(self.admin, self.match))
        self.assertFalse(can_rate(self.player, self.match))
        self.assertFalse(can_rate(make_user("other", scorekeeper=True), self.match))

    def test_only_after_a_result(self):
        Match.objects.filter(pk=self.match.pk).update(home_score=None)
        self.match.refresh_from_db()
        self.assertFalse(can_rate(self.admin, self.match))
        Match.objects.filter(pk=self.match.pk).update(home_score=2, status="cancelled")
        self.match.refresh_from_db()
        self.assertFalse(can_rate(self.admin, self.match))

    def test_players_get_403(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post(self.player, home="5").status_code, 403)
        self.assertFalse(SportsmanshipRating.objects.exists())

    def test_anonymous_redirects_to_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)


class SaveTests(RatingFixtures):
    def test_scorekeeper_rates_both_teams(self):
        response = self.post(self.keeper, home="5", away="2", away_note="Arguing")
        self.assertRedirects(
            response,
            reverse("matches:detail", args=[self.match.pk]),
            fetch_redirect_response=False,
        )
        ratings = {r.team: r for r in SportsmanshipRating.objects.all()}
        self.assertEqual(ratings[self.home].rating, 5)
        self.assertEqual(
            (ratings[self.away].rating, ratings[self.away].note), (2, "Arguing")
        )
        self.assertEqual(ratings[self.away].rated_by, self.keeper)

    def test_league_admin_edits_and_clears(self):
        self.post(self.keeper, home="5", away="2")
        self.post(self.admin, home="4", away="")
        self.assertEqual(
            list(SportsmanshipRating.objects.values_list("team_id", "rating")),
            [(self.home.pk, 4)],
        )

    def test_form_shows_the_stored_values(self):
        self.post(self.keeper, home="3", home_note="Late")
        response = self.client.get(self.url)
        self.assertContains(response, 'value="3" selected')
        self.assertContains(response, "Late")

    def test_bad_values_save_nothing(self):
        response = self.post(self.keeper, home="9")
        self.assertEqual(response.status_code, 200)
        response = self.post(self.keeper, away_note="No rating")
        self.assertContains(response, "Choose a rating to go with the note.")
        self.assertFalse(SportsmanshipRating.objects.exists())

    def test_database_limits(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SportsmanshipRating.objects.create(
                match=self.match, team=self.home, rating=6
            )
        SportsmanshipRating.objects.create(match=self.match, team=self.home, rating=3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SportsmanshipRating.objects.create(
                match=self.match, team=self.home, rating=4
            )


class DisplayTests(RatingFixtures):
    def test_team_average(self):
        self.assertEqual(team_average(self.home), (None, 0))
        SportsmanshipRating.objects.create(match=self.match, team=self.home, rating=5)
        other = self.build(
            starts_at=self.match.ends_at,
            ends_at=self.match.ends_at + (self.match.ends_at - self.match.starts_at),
            home_score=0,
            away_score=0,
        )
        other.save()
        SportsmanshipRating.objects.create(match=other, team=self.home, rating=4)
        self.assertEqual(team_average(self.home), (4.5, 2))

    def test_team_page_shows_the_average_not_single_ratings(self):
        SportsmanshipRating.objects.create(
            match=self.match, team=self.home, rating=2, note="Secret note"
        )
        self.client.force_login(self.player)
        response = self.client.get(reverse("teams:detail", args=[self.home.pk]))
        self.assertContains(response, "Sportsmanship")
        self.assertContains(response, "2.0 / 5")
        self.assertNotContains(response, "Secret note")

    def test_match_page_link_for_raters_only(self):
        detail = reverse("matches:detail", args=[self.match.pk])
        self.client.force_login(self.keeper)
        self.assertContains(self.client.get(detail), self.url)
        self.client.force_login(self.player)
        self.assertNotContains(self.client.get(detail), self.url)
