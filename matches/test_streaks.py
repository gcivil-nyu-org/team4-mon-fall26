"""Streaks: team runs, player runs, and where they show."""

import datetime

from django.urls import reverse

from teams.models import Roster, Season
from teams.season_rules import SeasonState

from .streaks import player_streaks, team_streaks
from .test_leaderboards import LeaderboardFixtures


class StreakFixtures(LeaderboardFixtures):
    def result(self, home_score, away_score, stats=None, **fields):
        return self.play(
            stats or {}, home_score=home_score, away_score=away_score, **fields
        )

    def texts(self, streaks):
        return [streak.text for streak in streaks]


class TeamStreakTests(StreakFixtures):
    def test_win_run(self):
        self.result(0, 1)
        self.result(2, 0)
        self.result(1, 0)
        self.assertEqual(
            self.texts(team_streaks(self.home, self.player)), ["Won 2 in a row"]
        )
        self.assertEqual(team_streaks(self.away, self.player), [])

    def test_away_wins_count(self):
        self.result(0, 1)
        self.result(0, 3)
        self.assertEqual(
            self.texts(team_streaks(self.away, self.player)), ["Won 2 in a row"]
        )

    def test_unbeaten_run_when_no_win_run(self):
        self.result(1, 0)
        self.result(1, 1)
        self.result(2, 2)
        self.assertEqual(
            self.texts(team_streaks(self.home, self.player)), ["Unbeaten in 3"]
        )

    def test_short_runs_show_nothing(self):
        self.result(1, 0)
        self.assertEqual(team_streaks(self.home, self.player), [])

    def test_only_counted_matches_in_visible_seasons(self):
        self.result(1, 0)
        self.result(5, 0, status="cancelled")
        self.result(None, None)
        self.assertEqual(team_streaks(self.home, self.player), [])
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.result(1, 0, season=draft)
        self.assertEqual(team_streaks(self.home, self.player), [])
        self.assertEqual(
            self.texts(team_streaks(self.home, self.admin)), ["Won 2 in a row"]
        )


class PlayerStreakTests(StreakFixtures):
    def test_scoring_run(self):
        self.play({self.alex: (self.home, {self.goal: 0})})
        self.play({self.alex: (self.home, {self.goal: 1})})
        self.play({self.alex: (self.home, {self.goal: 2, self.assist: 1})})
        self.assertIn(
            "Scored in 2 straight games",
            self.texts(player_streaks(self.alex, self.player)),
        )

    def test_appearance_run_for_the_latest_team(self):
        self.play({self.sam: (self.home, {})})
        for _ in range(3):
            self.play({self.alex: (self.home, {})})
        self.assertEqual(
            self.texts(player_streaks(self.alex, self.player)),
            ["Played 3 straight for Violets"],
        )

    def test_a_missed_team_match_ends_the_run(self):
        for _ in range(3):
            self.play({self.alex: (self.home, {})})
        self.play({self.sam: (self.home, {})})
        self.assertEqual(player_streaks(self.alex, self.player), [])

    def test_no_matches_no_streaks(self):
        self.assertEqual(player_streaks(self.alex, self.player), [])


class DisplayTests(StreakFixtures):
    def test_team_page_shows_the_run(self):
        self.result(1, 0)
        self.result(1, 0)
        self.client.force_login(self.player)
        response = self.client.get(reverse("teams:detail", args=[self.home.pk]))
        self.assertContains(response, 'id="streaks"')
        self.assertContains(response, "Won 2 in a row")

    def test_team_page_without_a_run_has_no_card(self):
        self.client.force_login(self.player)
        response = self.client.get(reverse("teams:detail", args=[self.away.pk]))
        self.assertNotContains(response, 'id="streaks"')

    def test_profile_shows_the_run(self):
        Roster.objects.create(team=self.home, player=self.alex)
        for _ in range(3):
            self.play({self.alex: (self.home, {self.goal: 1})})
        self.client.force_login(self.player)
        response = self.client.get(reverse("profiles:detail", args=[self.alex.pk]))
        self.assertContains(response, "Scored in 3 straight games")
        self.assertContains(response, "Played 3 straight for Violets")
