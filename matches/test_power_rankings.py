"""Power rankings: Elo maths, the season table and the page."""

import datetime

from django.urls import reverse

from teams.models import Roster, Season
from teams.season_rules import SeasonState

from .models import Match
from .power_rankings import (
    K_FACTOR,
    PROVISIONAL_UNDER,
    START_RATING,
    TeamRating,
    apply_result,
    expected_score,
    power_rankings,
)
from .tests import MatchFixtures, at


class EloMathsTests(MatchFixtures):
    def test_equal_ratings_expect_half(self):
        self.assertEqual(expected_score(1500, 1500), 0.5)

    def test_expected_scores_add_up_to_one(self):
        self.assertAlmostEqual(
            expected_score(1600, 1400) + expected_score(1400, 1600), 1
        )
        self.assertGreater(expected_score(1600, 1400), 0.75)

    def test_win_between_equals_moves_half_k(self):
        home, away = TeamRating(team=self.home), TeamRating(team=self.away)
        change = apply_result(home, away, 2, 1)
        self.assertEqual(change, K_FACTOR / 2)
        self.assertEqual((home.rating, away.rating), (1516, 1484))
        self.assertEqual((home.last_change, away.last_change), (16, -16))
        self.assertEqual((home.games, away.games), (1, 1))

    def test_draw_between_equals_changes_nothing(self):
        home, away = TeamRating(team=self.home), TeamRating(team=self.away)
        self.assertEqual(apply_result(home, away, 1, 1), 0)
        self.assertEqual(home.rating, START_RATING)

    def test_upset_moves_more_than_expected_win(self):
        favourite = TeamRating(team=self.home, rating=1700)
        underdog = TeamRating(team=self.away, rating=1500)
        upset = -apply_result(favourite, underdog, 0, 1)
        favourite2 = TeamRating(team=self.home, rating=1700)
        underdog2 = TeamRating(team=self.away, rating=1500)
        expected_win = apply_result(favourite2, underdog2, 1, 0)
        self.assertGreater(upset, expected_win)
        self.assertAlmostEqual(upset + expected_win, K_FACTOR)


class SeasonTableTests(MatchFixtures):
    def result(self, home, away, home_score, away_score, day=1, **extra):
        values = dict(
            season=self.season,
            home_team=home,
            away_team=away,
            facility=self.field,
            starts_at=at(day, 18),
            ends_at=at(day, 19),
            home_score=home_score,
            away_score=away_score,
        )
        values.update(extra)
        return Match.objects.create(**values)

    def table(self):
        return {row.team.name: row for row in power_rankings(self.season)}

    def test_every_team_starts_at_the_start_rating(self):
        rows = power_rankings(self.season)
        self.assertEqual(
            [row.team.name for row in rows], ["Bobcats", "Hoopers", "Violets"]
        )
        self.assertTrue(all(row.display_rating == START_RATING for row in rows))
        self.assertEqual([row.rank for row in rows], [1, 1, 1])
        self.assertTrue(all(row.provisional for row in rows))
        self.assertIsNone(rows[0].display_change)

    def test_results_rank_the_teams(self):
        self.result(self.home, self.away, 3, 0)
        rows = power_rankings(self.season)
        self.assertEqual(
            [(r.rank, r.team.name, r.display_rating) for r in rows],
            [(1, "Violets", 1516), (2, "Hoopers", 1500), (3, "Bobcats", 1484)],
        )
        self.assertEqual(rows[0].display_change, 16)
        self.assertEqual(rows[2].display_change, -16)
        self.assertIsNone(rows[1].display_change)

    def test_matches_apply_in_the_order_played(self):
        # Bobcats win the later game, so the earlier result moves first.
        self.result(self.away, self.home, 1, 0, day=5)
        self.result(self.home, self.away, 1, 0, day=2)
        table = self.table()
        self.assertEqual(table["Violets"].games, 2)
        # Violets won first at equal ratings, then lost as the favourite.
        self.assertLess(table["Violets"].display_rating, START_RATING)
        self.assertLess(table["Violets"].last_change, 0)

    def test_provisional_until_enough_games(self):
        for day in range(1, PROVISIONAL_UNDER + 1):
            self.result(self.home, self.away, 1, 1, day=day)
        table = self.table()
        self.assertFalse(table["Violets"].provisional)
        self.assertTrue(table["Hoopers"].provisional)

    def test_only_counted_matches_of_this_seasons_teams(self):
        self.result(self.home, self.away, 5, 0, day=1, status="cancelled")
        self.result(self.home, self.away, None, None, day=2)
        self.result(self.home, self.outsider, 5, 0, day=3)
        self.assertEqual(self.table()["Violets"].games, 0)

    def test_two_queries_whatever_the_size(self):
        for day in range(1, 8):
            self.result(self.home, self.away, day % 3, 1, day=day)
        with self.assertNumQueries(2):
            rows = power_rankings(self.season)
            [(row.team.division, row.team.sport.name) for row in rows]


class PageTests(MatchFixtures):
    def url(self, season=None):
        return reverse("matches:power_rankings", args=[(season or self.season).pk])

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_page_lists_the_teams(self):
        Match.objects.create(
            season=self.season,
            home_team=self.home,
            away_team=self.away,
            facility=self.field,
            starts_at=at(2, 18),
            ends_at=at(2, 19),
            home_score=2,
            away_score=0,
        )
        self.client.force_login(self.player)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["nav_section"], "schedule")
        self.assertContains(response, "Power rankings")
        self.assertContains(response, "1516")
        self.assertContains(response, "▲16")
        self.assertContains(response, "▼16")
        self.assertContains(response, "Provisional")
        self.assertContains(
            response, reverse("matches:season_standings", args=[self.season.pk])
        )

    def test_viewer_team_is_highlighted(self):
        Roster.objects.create(team=self.home, player=self.player)
        self.client.force_login(self.player)
        response = self.client.get(self.url())
        self.assertContains(response, 'class="pn-row-me"', count=1)
        self.assertEqual(response.context["my_team_ids"], {self.home.pk})

    def test_draft_season_is_for_league_admins_only(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(self.url(draft)).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url(draft)).status_code, 200)

    def test_empty_season(self):
        empty = Season.objects.create(
            name="Empty", start_date=datetime.date(2027, 1, 5), state=SeasonState.OPEN
        )
        self.client.force_login(self.player)
        self.assertContains(self.client.get(self.url(empty)), "No teams yet")

    def test_mixed_sport_season_shows_each_teams_sport(self):
        self.client.force_login(self.player)
        response = self.client.get(self.url())
        self.assertContains(response, "Basketball")

    def test_standings_link_here(self):
        self.client.force_login(self.player)
        response = self.client.get(
            reverse("matches:season_standings", args=[self.season.pk])
        )
        self.assertContains(response, self.url())
