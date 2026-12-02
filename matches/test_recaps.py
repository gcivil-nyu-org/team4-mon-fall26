"""Match recaps: the headline, top scorers, the page and the Home panel."""

import datetime

from django.urls import reverse

from teams.models import Season
from teams.season_rules import SeasonState

from .recaps import PAGE_SIZE, recaps_for, recent_results
from .test_leaderboards import LeaderboardFixtures

URL = reverse("matches:recaps")


class RecapTests(LeaderboardFixtures):
    def recap(self, match):
        return recaps_for([match])[0]

    def test_headlines(self):
        win = self.play({}, home_score=3, away_score=1)
        loss = self.play({}, home_score=0, away_score=2)
        draw = self.play({}, home_score=2, away_score=2)
        self.assertEqual(self.recap(win).headline, "Violets beat Bobcats 3–1")
        self.assertEqual(self.recap(loss).headline, "Bobcats beat Violets 2–0")
        self.assertEqual(self.recap(draw).headline, "Violets drew with Bobcats 2–2")

    def test_top_scorers_on_the_scoring_stat(self):
        match = self.play(
            {
                self.alex: (self.home, {self.goal: 2, self.assist: 5}),
                self.sam: (self.home, {self.goal: 2}),
                self.jo: (self.away, {self.goal: 1}),
            }
        )
        recap = self.recap(match)
        self.assertEqual(recap.stat_name, "Goal")
        self.assertEqual(
            [(p.username, v) for p, v in recap.top_scorers], [("sam", 2), ("alex", 2)]
        )

    def test_no_stats_no_top_scorer(self):
        self.assertEqual(self.recap(self.play({})).top_scorers, [])

    def test_one_query_for_a_page_of_scorers(self):
        matches = [
            self.play({self.alex: (self.home, {self.goal: i + 1})}) for i in range(4)
        ]
        with self.assertNumQueries(1):
            recaps = recaps_for(matches)
            [p.username for r in recaps for p, _ in r.top_scorers]

    def test_recent_results_counted_visible_newest_first(self):
        first = self.play({})
        second = self.play({})
        self.play({}, status="cancelled")
        self.play({}, home_score=None)
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        self.play({}, season=draft)
        self.assertEqual(list(recent_results(self.player)), [second, first])
        self.assertEqual(len(recent_results(self.admin)), 3)


class PageTests(LeaderboardFixtures):
    def test_anonymous_redirects_to_login(self):
        self.assertEqual(self.client.get(URL).status_code, 302)

    def test_page_lists_recaps(self):
        match = self.play({self.alex: (self.home, {self.goal: 3})})
        self.client.force_login(self.player)
        response = self.client.get(URL)
        self.assertContains(response, "Violets beat Bobcats 1–0")
        self.assertContains(response, "Top scorer Alex Lee")
        self.assertContains(response, reverse("matches:detail", args=[match.pk]))
        self.assertEqual(response.context["nav_section"], "schedule")

    def test_page_is_paged(self):
        for _ in range(PAGE_SIZE + 1):
            self.play({})
        self.client.force_login(self.player)
        response = self.client.get(URL)
        self.assertEqual(len(response.context["recaps"]), PAGE_SIZE)
        self.assertContains(response, "Page 1 of 2")
        self.assertEqual(len(self.client.get(URL, {"page": 2}).context["recaps"]), 1)

    def test_empty_page(self):
        self.client.force_login(self.player)
        self.assertContains(self.client.get(URL), "No results yet")

    def test_home_panel(self):
        self.play({self.alex: (self.home, {self.goal: 1})})
        self.client.force_login(self.player)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Around the league")
        self.assertContains(response, "Violets beat Bobcats 1–0")
        self.assertContains(response, URL)
