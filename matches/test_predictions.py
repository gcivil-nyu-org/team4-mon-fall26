"""Match predictions from power rankings (#370)."""

import datetime

from django.urls import reverse
from django.utils import timezone

from .models import Match
from .power_rankings import PROVISIONAL_UNDER
from .predictions import predict
from .tests import MatchFixtures

DAY = datetime.timedelta(days=1)
HOUR = datetime.timedelta(hours=1)


class PredictionFixtures(MatchFixtures):
    def setUp(self):
        start = timezone.now() + DAY
        self.match = self.build(starts_at=start, ends_at=start + HOUR)
        self.match.save()
        self.played = 0

    def result(self, home, away, home_score, away_score):
        """A counted match some days ago, oldest first."""
        self.played += 1
        start = timezone.now() - (30 - self.played) * DAY
        Match.objects.create(
            season=self.season,
            home_team=home,
            away_team=away,
            facility=self.field,
            starts_at=start,
            ends_at=start + HOUR,
            home_score=home_score,
            away_score=away_score,
        )

    def wins(self, count):
        """Violets beat Bobcats `count` times."""
        for _ in range(count):
            self.result(self.home, self.away, 2, 0)


class PredictTests(PredictionFixtures):
    def test_the_winner_so_far_is_favoured(self):
        self.wins(PROVISIONAL_UNDER)
        prediction = predict(self.match)
        self.assertGreater(prediction.home_pct, 50)
        self.assertEqual(prediction.home_pct + prediction.away_pct, 100)
        self.assertEqual(prediction.favourite, self.home)
        self.assertFalse(prediction.provisional)

    def test_one_win_gives_the_elo_numbers(self):
        # After one win: 1516 v 1484, expected 0.546.
        self.wins(1)
        prediction = predict(self.match)
        self.assertEqual((prediction.home_pct, prediction.away_pct), (55, 45))
        self.assertTrue(prediction.provisional)

    def test_a_draw_is_an_even_call(self):
        self.result(self.home, self.away, 1, 1)
        prediction = predict(self.match)
        self.assertEqual((prediction.home_pct, prediction.away_pct), (50, 50))
        self.assertIsNone(prediction.favourite)

    def test_no_prediction_until_both_teams_played(self):
        self.assertIsNone(predict(self.match))
        hoops_rival = self.make_team("Dunkers", self.hoops, self.season)
        self.result(self.hoops_team, hoops_rival, 50, 40)
        self.assertIsNone(predict(self.match))

    def test_none_once_started_scored_or_cancelled(self):
        self.wins(1)
        started = timezone.now() - HOUR
        self.match.starts_at, self.match.ends_at = started, started + 2 * HOUR
        self.assertIsNone(predict(self.match))
        self.setUp()
        self.match.home_score = self.match.away_score = 0
        self.assertIsNone(predict(self.match))
        self.setUp()
        self.match.cancel()
        self.assertIsNone(predict(self.match))

    def test_two_queries(self):
        self.wins(2)
        with self.assertNumQueries(2):
            predict(self.match)


class MatchPageTests(PredictionFixtures):
    def page(self, match=None):
        self.client.force_login(self.player)
        return self.client.get(
            reverse("matches:detail", args=[(match or self.match).pk])
        )

    def test_upcoming_match_shows_the_prediction(self):
        self.wins(PROVISIONAL_UNDER)
        prediction = predict(self.match)
        response = self.page()
        self.assertContains(response, 'id="prediction"')
        self.assertContains(response, f"{prediction.home_pct}%")
        self.assertContains(response, "Violets are favoured.")
        self.assertContains(
            response, reverse("matches:power_rankings", args=[self.season.pk])
        )
        self.assertNotContains(response, "Provisional")

    def test_provisional_and_even_calls_say_so(self):
        self.result(self.home, self.away, 1, 1)
        response = self.page()
        self.assertContains(response, "An even call.")
        self.assertContains(response, "Provisional")

    def test_no_card_without_games(self):
        self.assertNotContains(self.page(), 'id="prediction"')

    def test_no_card_after_the_result(self):
        self.wins(1)
        Match.objects.filter(pk=self.match.pk).update(home_score=1, away_score=0)
        self.assertNotContains(self.page(), 'id="prediction"')

    def test_team_page_shows_no_prediction(self):
        self.wins(PROVISIONAL_UNDER)
        self.client.force_login(self.player)
        response = self.client.get(reverse("teams:detail", args=[self.home.pk]))
        self.assertNotContains(response, 'id="prediction"')
        self.assertNotContains(response, "favoured")
