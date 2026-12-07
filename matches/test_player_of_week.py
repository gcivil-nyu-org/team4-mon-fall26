"""Player of the week (#379)."""

import datetime

from django.urls import reverse

from profiles.models import PlayerProfile
from teams.models import EventType, Roster, Season
from teams.season_rules import SeasonState

from .models import Match, MatchAppearance, PlayerStat
from .player_of_week import NEW_YORK, last_full_week, player_of_the_week
from .tests import MatchFixtures, make_user

HOUR = datetime.timedelta(hours=1)
# A Wednesday: the last full week is Mon Nov 16 to Sun Nov 22, 2026.
NOW = datetime.datetime(2026, 11, 25, 12, 0, tzinfo=NEW_YORK)


def day(d, hour=18):
    return datetime.datetime(2026, 11, d, hour, 0, tzinfo=NEW_YORK)


class PlayerOfWeekTests(MatchFixtures):
    def setUp(self):
        self.goals = EventType.objects.create(
            sport=self.soccer, name="Goals", is_scoring=True
        )
        self.points = EventType.objects.create(
            sport=self.hoops, name="Points", is_scoring=True
        )
        self.dunkers = self.make_team("Dunkers", self.hoops, self.season)
        self.viewer = make_user("viewer")

    def person(self, name, team):
        user = make_user(name)
        user.first_name = name.title()
        user.save()
        Roster.objects.create(team=team, player=user)
        return user

    def game(self, when, home, away, lines, season=None):
        """A counted match; lines: [(player, team, value)] of the scoring stat."""
        match = Match.objects.create(
            season=season or self.season,
            home_team=home,
            away_team=away,
            facility=self.field,
            starts_at=when,
            ends_at=when + HOUR,
            home_score=1,
            away_score=0,
        )
        event_type = self.goals if home.sport_id == self.soccer.pk else self.points
        for player, team, value in lines:
            MatchAppearance.objects.create(match=match, player=player, team=team)
            if value:
                PlayerStat.objects.create(
                    match=match,
                    player=player,
                    team=team,
                    event_type=event_type,
                    value=value,
                )
        return match

    def pick(self, user=None):
        return player_of_the_week(user or self.viewer, NOW)

    def test_week_bounds_are_monday_to_monday_in_new_york(self):
        start, end = last_full_week(NOW)
        self.assertEqual((start, end), (day(16, 0), day(23, 0)))
        self.assertEqual(last_full_week(day(23, 0)), (day(16, 0), day(23, 0)))

    def test_the_best_game_by_z_score_across_sports(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        bo, cy = self.person("bo", self.hoops_team), self.person("cy", self.dunkers)
        # Soccer: most games have 0 or 1 goal, so 3 stands out.
        self.game(
            day(4), self.home, self.away, [(alex, self.home, 0), (sam, self.away, 1)]
        )
        self.game(
            day(11), self.home, self.away, [(alex, self.home, 1), (sam, self.away, 0)]
        )
        week = self.game(
            day(18), self.home, self.away, [(alex, self.home, 3), (sam, self.away, 0)]
        )
        # Basketball: 20 points is a little over a 17-point average.
        self.game(
            day(4),
            self.hoops_team,
            self.dunkers,
            [(bo, self.hoops_team, 14), (cy, self.dunkers, 16)],
        )
        self.game(
            day(19),
            self.hoops_team,
            self.dunkers,
            [(bo, self.hoops_team, 20), (cy, self.dunkers, 18)],
        )
        pick = self.pick()
        self.assertEqual(
            (pick.player, pick.team, pick.match, pick.value, pick.event_type),
            (alex, self.home, week, 3, self.goals),
        )
        self.assertEqual(pick.opponent, self.away)
        self.assertEqual(pick.week_start, datetime.date(2026, 11, 16))

    def test_games_outside_the_week_do_not_win(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.game(
            day(9), self.home, self.away, [(alex, self.home, 5), (sam, self.away, 0)]
        )
        self.game(
            day(23, 9),
            self.home,
            self.away,
            [(alex, self.home, 6), (sam, self.away, 0)],
        )
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 0), (sam, self.away, 1)]
        )
        self.assertEqual(self.pick().player, sam)

    def test_a_tie_goes_to_the_higher_value_then_name(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 2), (sam, self.away, 2)]
        )
        self.game(
            day(18), self.home, self.away, [(alex, self.home, 0), (sam, self.away, 0)]
        )
        self.assertEqual(self.pick().player, alex)

    def test_opted_out_players_are_left_out(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 3), (sam, self.away, 1)]
        )
        PlayerProfile.objects.update_or_create(
            user=alex, defaults={"show_on_leaderboards": False}
        )
        self.assertEqual(self.pick().player, sam)

    def test_draft_seasons_are_hidden_from_players(self):
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2026, 9, 1), state=SeasonState.DRAFT
        )
        a = self.make_team("A", self.soccer, draft)
        b = self.make_team("B", self.soccer, draft)
        alex, sam = self.person("alex", a), self.person("sam", b)
        self.game(day(17), a, b, [(alex, a, 3), (sam, b, 0)], season=draft)
        self.assertIsNone(self.pick())

    def test_none_without_a_scoring_stat_or_games(self):
        self.assertIsNone(self.pick())
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.goals.delete()
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 0), (sam, self.away, 0)]
        )
        self.assertIsNone(self.pick())

    def test_no_pick_when_every_game_is_the_same(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 2), (sam, self.away, 2)]
        )
        self.assertIsNone(self.pick())

    def test_stats_without_appearances_are_ignored(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        match = self.game(
            day(17), self.home, self.away, [(alex, self.home, 2), (sam, self.away, 1)]
        )
        MatchAppearance.objects.filter(match=match).delete()
        self.assertIsNone(self.pick())

    def test_query_count_is_fixed(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        self.game(
            day(17), self.home, self.away, [(alex, self.home, 2), (sam, self.away, 0)]
        )
        with self.assertNumQueries(5):
            self.pick()
        for d in (2, 3, 9, 10, 18, 19):
            self.game(
                day(d),
                self.home,
                self.away,
                [(alex, self.home, 1), (sam, self.away, 1)],
            )
        with self.assertNumQueries(5):
            self.pick()


class HomePanelTests(PlayerOfWeekTests):
    def dashboard(self):
        self.client.force_login(self.viewer)
        return self.client.get(reverse("core:home"))

    def test_shows_last_weeks_pick(self):
        alex, sam = self.person("alex", self.home), self.person("sam", self.away)
        start, _ = last_full_week()
        match = self.game(
            start + datetime.timedelta(days=2, hours=18),
            self.home,
            self.away,
            [(alex, self.home, 3), (sam, self.away, 0)],
        )
        response = self.dashboard()
        self.assertContains(response, 'id="player-of-week"')
        self.assertContains(response, "Alex")
        self.assertContains(response, "Goals vs Bobcats")
        self.assertContains(response, reverse("matches:detail", args=[match.pk]))

    def test_no_panel_without_a_pick(self):
        self.assertNotContains(self.dashboard(), 'id="player-of-week"')
