"""Single-game records: ranking, what counts, the page and its filters."""

import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from profiles.models import PlayerProfile
from teams.models import Season
from teams.season_rules import SeasonState

from .records import stat_records
from .test_leaderboards import LeaderboardFixtures, named

URL = reverse("matches:records")


class RecordsFixtures(LeaderboardFixtures):
    def records(self, user=None, sport=None, season=None, **kwargs):
        return {
            board.event_type.name: board.rows
            for board in stat_records(
                user or self.player, sport or self.soccer, season, **kwargs
            )
        }

    def rows(self, rows):
        return [(r.rank, r.stat.player.username, r.stat.value) for r in rows]


class RankingTests(RecordsFixtures):
    def test_scoring_stat_comes_first(self):
        boards = stat_records(self.player, self.soccer)
        self.assertEqual([b.event_type for b in boards], [self.goal, self.assist])

    def test_best_single_games_first_with_shared_ranks(self):
        first = self.play({self.sam: (self.home, {self.goal: 3})})
        self.play(
            {
                self.alex: (self.home, {self.goal: 4}),
                self.jo: (self.away, {self.goal: 3}),
            }
        )
        rows = self.records()["Goal"]
        # Sam and Jo share 2nd; Sam's earlier game comes first.
        self.assertEqual(self.rows(rows), [(1, "alex", 4), (2, "sam", 3), (2, "jo", 3)])
        self.assertEqual(rows[1].stat.match, first)

    def test_each_game_is_its_own_row(self):
        self.play({self.alex: (self.home, {self.goal: 2})})
        self.play({self.alex: (self.home, {self.goal: 1})})
        self.assertEqual(
            self.rows(self.records()["Goal"]), [(1, "alex", 2), (2, "alex", 1)]
        )

    def test_a_tie_at_the_cut_off_shows_every_tied_row(self):
        self.play({self.alex: (self.home, {self.goal: 5})})
        self.play({self.sam: (self.home, {self.goal: 2})})
        self.play({self.jo: (self.away, {self.goal: 2})})
        self.play({self.alex: (self.home, {self.goal: 1})})
        rows = self.records(limit=2)["Goal"]
        self.assertEqual(self.rows(rows), [(1, "alex", 5), (2, "sam", 2), (2, "jo", 2)])

    def test_zero_values_are_left_out(self):
        self.play({self.alex: (self.home, {self.goal: 0, self.assist: 1})})
        records = self.records()
        self.assertEqual(records["Goal"], [])
        self.assertEqual(self.rows(records["Assist"]), [(1, "alex", 1)])

    def test_opponent_is_the_other_team(self):
        self.play(
            {
                self.alex: (self.home, {self.goal: 2}),
                self.jo: (self.away, {self.goal: 1}),
            }
        )
        rows = self.records()["Goal"]
        self.assertEqual(rows[0].opponent, self.away)
        self.assertEqual(rows[1].opponent, self.home)

    def test_sport_without_event_types_has_no_boards(self):
        volleyball = type(self.soccer).objects.create(name="Volleyball")
        self.assertEqual(stat_records(self.player, volleyball), [])


class WhatCountsTests(RecordsFixtures):
    def test_only_counted_matches(self):
        self.play({self.alex: (self.home, {self.goal: 9})}, status="cancelled")
        self.play({self.sam: (self.home, {self.goal: 8})}, home_score=None)
        self.play({self.jo: (self.away, {self.goal: 1})})
        self.assertEqual(self.rows(self.records()["Goal"]), [(1, "jo", 1)])

    def test_draft_seasons_count_only_for_league_admins(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.play({self.alex: (self.home, {self.goal: 2})}, season=draft)
        self.assertEqual(self.records()["Goal"], [])
        self.assertEqual(len(self.records(user=self.admin)["Goal"]), 1)

    def test_season_filter(self):
        self.play({self.alex: (self.home, {self.goal: 2})})
        self.play({self.sam: (self.home, {self.goal: 3})}, season=self.other_season)
        self.assertEqual(
            self.rows(self.records(season=self.season)["Goal"]), [(1, "alex", 2)]
        )
        self.assertEqual(len(self.records()["Goal"]), 2)

    def test_opted_out_players_are_left_out(self):
        self.play(
            {
                self.alex: (self.home, {self.goal: 3}),
                self.sam: (self.home, {self.goal: 1}),
            }
        )
        PlayerProfile.objects.create(user=self.alex, show_on_leaderboards=False)
        self.assertEqual(self.rows(self.records()["Goal"]), [(1, "sam", 1)])

    def test_query_count_is_fixed(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        with CaptureQueriesContext(connection) as captured:
            stat_records(self.player, self.soccer)
        for i in range(6):
            fan = named(f"fan{i}", "Fan", str(i))
            self.play({fan: (self.away, {self.goal: i + 1, self.assist: 2})})
        with self.assertNumQueries(len(captured)):
            boards = stat_records(self.player, self.soccer)
            for board in boards:
                for row in board.rows:
                    (row.stat.player.username, row.stat.team.name, row.opponent.name)


class PageTests(RecordsFixtures):
    def get_records(self, user=None, **params):
        self.client.force_login(user or self.player)
        return self.client.get(URL, params)

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_page_shows_the_records(self):
        match = self.play({self.alex: (self.home, {self.goal: 3})})
        response = self.get_records()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["sport"], self.soccer)
        self.assertEqual(response.context["season"], self.season)
        self.assertEqual(response.context["nav_section"], "schedule")
        self.assertContains(response, "Single-game records")
        self.assertContains(response, 'id="records-tab-%d"' % self.goal.pk)
        self.assertContains(response, "Alex Lee")
        self.assertContains(response, reverse("matches:detail", args=[match.pk]))
        self.assertContains(response, "vs Bobcats")
        self.assertContains(response, "No Assist recorded yet")

    def test_viewer_row_is_highlighted(self):
        self.play({self.player: (self.home, {self.goal: 1})})
        response = self.get_records()
        self.assertContains(response, 'class="pn-row-me"')

    def test_inactive_player_has_no_profile_link(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        self.alex.is_active = False
        self.alex.save()
        response = self.get_records()
        self.assertContains(response, "Alex Lee")
        self.assertNotContains(
            response, reverse("profiles:detail", args=[self.alex.pk])
        )

    def test_filters_work_like_player_leaders(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        response = self.get_records(sport=self.soccer.pk, season="all")
        self.assertIsNone(response.context["season"])
        self.assertContains(response, "All seasons")
        response = self.get_records(sport=self.soccer.pk, season="999")
        self.assertEqual(response.context["season"], self.season)

    def test_no_sports_shows_the_empty_state(self):
        type(self.goal).objects.all().delete()
        response = self.get_records()
        self.assertIsNone(response.context["sport"])
        self.assertContains(response, "No stats yet")

    def test_pages_link_to_each_other_and_keep_the_filters(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        query = f"?sport={self.soccer.pk}&amp;season={self.season.pk}"
        self.assertContains(
            self.get_records(), reverse("matches:player_leaders") + query
        )
        self.client.force_login(self.player)
        response = self.client.get(reverse("matches:player_leaders"))
        self.assertContains(response, URL + query)
        response = self.client.get(
            reverse("matches:player_leaders"),
            {"sport": self.soccer.pk, "season": "all"},
        )
        self.assertContains(response, f"{URL}?sport={self.soccer.pk}&amp;season=all")
