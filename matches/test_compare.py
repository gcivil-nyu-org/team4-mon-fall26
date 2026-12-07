"""Player comparison: the numbers, who can be picked, and the page."""

import datetime

from django.urls import reverse

from profiles.models import PlayerProfile
from teams.models import Season
from teams.season_rules import SeasonState

from .compare import comparable_players, compare_players
from .models import PlayerStat
from .test_leaderboards import LeaderboardFixtures

URL = reverse("matches:compare")


class CompareTests(LeaderboardFixtures):
    def setUp(self):
        for _ in range(2):
            self.play(
                {
                    self.alex: (self.home, {self.goal: 2, self.assist: 1}),
                    self.jo: (self.away, {self.goal: 1, self.assist: 3}),
                }
            )
        self.play({self.alex: (self.home, {self.goal: 1})})

    def test_totals_games_and_per_game(self):
        games, rows = compare_players(self.player, self.soccer, [self.alex, self.jo])
        self.assertEqual(games, [3, 2])
        goal, assist = rows
        self.assertEqual(goal.event_type, self.goal)  # Scoring stat first.
        self.assertEqual(goal.totals, [5, 2])
        self.assertEqual(goal.per_game, [1.7, 1.0])
        self.assertEqual(goal.leader, 0)
        self.assertEqual(assist.per_game, [0.7, 3.0])
        self.assertEqual(assist.leader, 1)
        self.assertEqual(goal.cells, [(5, 1.7, True), (2, 1.0, False)])

    def test_equal_or_missing_per_game_has_no_leader(self):
        games, rows = compare_players(self.player, self.soccer, [self.alex, self.sam])
        self.assertEqual(games, [3, 0])
        self.assertIsNone(rows[0].leader)

    def test_season_filter(self):
        self.play({self.jo: (self.away, {self.goal: 9})}, season=self.other_season)
        _, rows = compare_players(
            self.player, self.soccer, [self.alex, self.jo], self.season
        )
        self.assertEqual(rows[0].totals, [5, 2])
        _, rows = compare_players(self.player, self.soccer, [self.alex, self.jo])
        self.assertEqual(rows[0].totals, [5, 11])

    def test_draft_seasons_are_hidden_from_players(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.play({self.sam: (self.home, {self.goal: 4})}, season=draft)
        self.assertNotIn(self.sam, comparable_players(self.player, self.soccer))
        self.assertIn(self.sam, comparable_players(self.admin, self.soccer))

    def test_opted_out_players_cannot_be_picked(self):
        PlayerProfile.objects.create(user=self.jo, show_on_leaderboards=False)
        self.assertEqual(comparable_players(self.player, self.soccer), [self.alex])


class ComparePageTests(CompareTests):
    def get(self, user=None, **params):
        self.client.force_login(user or self.player)
        return self.client.get(URL, params)

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_page_compares_two_players(self):
        response = self.get(sport=self.soccer.pk, a=self.alex.pk, b=self.jo.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["chosen"], [self.alex, self.jo])
        self.assertContains(response, "1.7 per game")
        self.assertContains(response, "(higher)", count=2)
        self.assertContains(response, reverse("profiles:detail", args=[self.alex.pk]))
        self.assertEqual(response.context["nav_section"], "schedule")

    def test_asks_for_two_different_players(self):
        response = self.get(sport=self.soccer.pk, a=self.alex.pk)
        self.assertContains(response, "Choose two players")
        response = self.get(sport=self.soccer.pk, a=self.alex.pk, b=self.alex.pk)
        self.assertEqual(response.context["rows"], [])

    def test_a_player_who_cannot_be_picked_is_ignored(self):
        PlayerProfile.objects.create(user=self.jo, show_on_leaderboards=False)
        response = self.get(sport=self.soccer.pk, a=self.alex.pk, b=self.jo.pk)
        self.assertEqual(response.context["chosen"], [self.alex, None])
        self.assertEqual(response.context["rows"], [])

    def test_season_filter_on_the_page(self):
        response = self.get(sport=self.soccer.pk, season=self.season.pk)
        self.assertEqual(response.context["season"], self.season)
        response = self.get(sport=self.soccer.pk, season="nope")
        self.assertIsNone(response.context["season"])
        self.assertContains(response, "All seasons")

    def test_sport_with_no_players(self):
        response = self.get(sport=self.hoops.pk)
        self.assertContains(response, "No players to compare")

    def test_no_sports(self):
        PlayerStat.objects.all().delete()
        type(self.goal).objects.all().delete()
        self.assertContains(self.get(), "No stats yet")

    def test_standings_page_links_here(self):
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("matches:standings")), URL)
