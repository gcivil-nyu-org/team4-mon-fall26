"""Season awards: top teams, stat leaders, iron players and the page."""

import datetime

from django.urls import reverse

from profiles.models import PlayerProfile
from teams.models import Season
from teams.season_rules import SeasonState

from .season_awards import IRON_MIN_MATCHES, iron_players, season_awards
from .test_leaderboards import LeaderboardFixtures


class AwardsFixtures(LeaderboardFixtures):
    def url(self, season=None):
        return reverse("matches:season_awards", args=[(season or self.season).pk])

    def awards(self, user=None):
        return season_awards(user or self.player, self.season)


class TeamAwardTests(AwardsFixtures):
    def test_champion_and_runner_up_from_the_standings(self):
        self.play({self.alex: (self.home, {self.goal: 1})})  # Violets win 1-0.
        awards = self.awards()
        self.assertEqual(awards["champion"]["team"], self.home)
        self.assertEqual(awards["runner_up"]["team"], self.away)

    def test_teams_that_never_played_are_left_out(self):
        awards = self.awards()
        self.assertIsNone(awards["champion"])
        self.assertIsNone(awards["runner_up"])


class StatAwardTests(AwardsFixtures):
    def test_leader_of_each_stat(self):
        self.play(
            {
                self.alex: (self.home, {self.goal: 3}),
                self.jo: (self.away, {self.goal: 1, self.assist: 2}),
            }
        )
        awards = {a.event_type.name: a for a in self.awards()["stat_awards"]}
        self.assertEqual([r.player for r in awards["Goal"].rows], [self.alex])
        self.assertEqual([r.player for r in awards["Assist"].rows], [self.jo])

    def test_a_tie_lists_every_leader(self):
        self.play(
            {
                self.alex: (self.home, {self.goal: 2}),
                self.sam: (self.home, {self.goal: 2}),
            }
        )
        award = self.awards()["stat_awards"][0]
        self.assertEqual({r.player for r in award.rows}, {self.alex, self.sam})

    def test_stats_with_no_values_have_no_award(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        names = [a.event_type.name for a in self.awards()["stat_awards"]]
        self.assertEqual(names, ["Goal"])


class IronPlayerTests(AwardsFixtures):
    def test_every_match_and_enough_of_them(self):
        for _ in range(IRON_MIN_MATCHES):
            self.play({self.alex: (self.home, {}), self.sam: (self.home, {})})
        self.play({self.alex: (self.home, {})})
        result = iron_players(self.season)
        self.assertEqual(result, [(self.home, [self.alex])])

    def test_too_few_matches(self):
        for _ in range(IRON_MIN_MATCHES - 1):
            self.play({self.alex: (self.home, {})})
        self.assertEqual(iron_players(self.season), [])

    def test_opted_out_players_are_left_out(self):
        for _ in range(IRON_MIN_MATCHES):
            self.play({self.alex: (self.home, {})})
        PlayerProfile.objects.create(user=self.alex, show_on_leaderboards=False)
        self.assertEqual(iron_players(self.season), [])


class PageTests(AwardsFixtures):
    def get(self, user=None, season=None):
        self.client.force_login(user or self.player)
        return self.client.get(self.url(season))

    def test_anonymous_redirects_to_login(self):
        self.assertEqual(self.client.get(self.url()).status_code, 302)

    def test_page_so_far_and_final(self):
        self.play({self.alex: (self.home, {self.goal: 2})})
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "So far")
        self.assertContains(response, "Leading")
        self.assertContains(response, "Goal leader")
        self.assertContains(response, "Alex Lee")
        self.assertEqual(response.context["nav_section"], "schedule")
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.CLOSED)
        response = self.get()
        self.assertContains(response, "Final awards")
        self.assertContains(response, "Champion")
        self.assertContains(response, "Runner-up")

    def test_mixed_sport_season_names_the_sport(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        self.assertContains(self.get(), "Goal leader · Soccer")

    def test_empty_season(self):
        response = self.get()
        self.assertContains(response, "No stats yet")
        self.assertContains(response, "No iron players yet")
        self.assertContains(response, "Team awards appear after the first match")

    def test_draft_season_is_for_league_admins_only(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.assertEqual(self.get(season=draft).status_code, 404)
        self.assertEqual(self.get(user=self.admin, season=draft).status_code, 200)

    def test_standings_link_here(self):
        self.client.force_login(self.player)
        response = self.client.get(
            reverse("matches:season_standings", args=[self.season.pk])
        )
        self.assertContains(response, self.url())
