"""Badges: each rule, the sync, notifications, the command and the profile."""

import datetime
from io import StringIO

from django.core.management import CommandError, call_command
from django.urls import reverse

from matches.models import Match, MatchAppearance, MatchPeriodScore, PlayerStat
from matches.tests import MatchFixtures, at, make_user
from notifications.models import Notification
from notifications.signals import muted
from teams.models import EventType, Roster, Season, Sport, Team
from teams.season_rules import SeasonState

from .grant import sync_awards
from .models import PlayerAward
from .rules import compute_grants

TODAY = datetime.date(2026, 11, 30)


class AwardFixtures(MatchFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.goals = EventType.objects.create(
            sport=cls.soccer, name="Goals", is_scoring=True
        )
        cls.points = EventType.objects.create(
            sport=cls.hoops, name="Points", is_scoring=True
        )
        cls.alex = make_user("alex")
        cls.sam = make_user("sam")
        cls.jo = make_user("jo")

    def setUp(self):
        self.day = 0

    def play(
        self,
        home_score,
        away_score,
        players=None,
        *,
        season=None,
        home=None,
        away=None,
        goals=None,
        periods=None,
        **fields,
    ):
        """A scored match. players: {user: team}; goals: {user: n}."""
        self.day += 1
        home, away = home or self.home, away or self.away
        match = Match.objects.create(
            season=season or home.season,
            home_team=home,
            away_team=away,
            facility=self.field,
            starts_at=at(1, 9) + datetime.timedelta(days=self.day),
            ends_at=at(1, 10) + datetime.timedelta(days=self.day),
            home_score=home_score,
            away_score=away_score,
            **fields,
        )
        for player, team in (players or {}).items():
            MatchAppearance.objects.create(match=match, player=player, team=team)
        for player, value in (goals or {}).items():
            team = (players or {})[player]
            event_type = self.goals if team.sport_id == self.soccer.pk else self.points
            PlayerStat.objects.create(
                match=match,
                player=player,
                team=team,
                event_type=event_type,
                value=value,
            )
        for period, (h, a) in enumerate(periods or [], start=1):
            MatchPeriodScore.objects.create(
                match=match, period=period, home_points=h, away_points=a
            )
        return match

    def codes(self, player):
        return sorted(g.code for g in compute_grants() if g.player_id == player.pk)


class MatchBadgeTests(AwardFixtures):
    def test_hat_trick_and_first_score(self):
        match = self.play(3, 0, {self.alex: self.home}, goals={self.alex: 3})
        grants = {g.code: g for g in compute_grants() if g.player_id == self.alex.pk}
        self.assertIn("hat-trick", grants)
        self.assertEqual(grants["hat-trick"].match_id, match.pk)
        self.assertEqual(grants["first-score"].earned_on, match.starts_at.date())

    def test_two_goals_is_no_hat_trick(self):
        self.play(2, 0, {self.alex: self.home}, goals={self.alex: 2})
        self.assertNotIn("hat-trick", self.codes(self.alex))

    def test_hat_trick_needs_a_goals_stat(self):
        dunkers = Team.objects.create(
            name="Dunkers", sport=self.hoops, season=self.season, captain=self.player
        )
        self.play(
            30,
            10,
            {self.alex: self.hoops_team},
            home=self.hoops_team,
            away=dunkers,
            goals={self.alex: 30},
        )
        self.assertEqual(self.codes(self.alex), ["first-score"])

    def test_first_score_is_the_earliest_match(self):
        first = self.play(1, 0, {self.alex: self.home}, goals={self.alex: 1})
        self.play(1, 0, {self.alex: self.home}, goals={self.alex: 1})
        grant = next(g for g in compute_grants() if g.code == "first-score")
        self.assertEqual(grant.match_id, None)  # A career badge keeps no match.
        self.assertEqual(grant.earned_on, first.starts_at.date())

    def test_clean_sheet_for_the_winners_who_played(self):
        self.play(2, 0, {self.alex: self.home, self.jo: self.away})
        self.assertEqual(self.codes(self.alex), ["clean-sheet"])
        self.assertEqual(self.codes(self.jo), [])

    def test_no_clean_sheet_in_a_draw(self):
        self.play(0, 0, {self.alex: self.home})
        self.assertEqual(self.codes(self.alex), [])

    def test_overtime_hero(self):
        # Soccer has 4 periods here, so period 5 is overtime.
        self.play(
            3,
            2,
            {self.alex: self.home, self.jo: self.away},
            periods=[(1, 0), (0, 1), (1, 0), (0, 1), (1, 0)],
        )
        self.assertIn("overtime-hero", self.codes(self.alex))
        self.assertNotIn("overtime-hero", self.codes(self.jo))

    def test_comeback(self):
        self.play(
            3,
            2,
            {self.alex: self.home, self.jo: self.away},
            periods=[(0, 1), (0, 1), (1, 0), (2, 0)],
        )
        self.assertIn("comeback", self.codes(self.alex))
        self.assertNotIn("comeback", self.codes(self.jo))

    def test_no_comeback_when_level_or_periods_missing(self):
        self.play(
            2, 1, {self.alex: self.home}, periods=[(0, 1), (1, 0), (0, 0), (1, 0)]
        )
        self.play(2, 1, {self.sam: self.home}, periods=[(0, 1)])
        self.assertNotIn("comeback", self.codes(self.alex))
        self.assertNotIn("comeback", self.codes(self.sam))

    def test_no_comeback_in_a_sport_without_periods(self):
        Sport.objects.filter(pk=self.soccer.pk).update(period_count=0)
        self.play(2, 1, {self.alex: self.home}, periods=[(0, 1), (2, 0)])
        self.assertNotIn("comeback", self.codes(self.alex))

    def test_only_counted_matches_in_visible_seasons(self):
        self.play(
            3, 0, {self.alex: self.home}, goals={self.alex: 3}, status="cancelled"
        )
        self.play(None, None, {self.alex: self.home}, goals={self.alex: 3})
        draft = Season.objects.create(
            name="Draft", start_date=datetime.date(2027, 3, 1), state=SeasonState.DRAFT
        )
        home = Team.objects.create(
            name="D1", sport=self.soccer, season=draft, captain=self.player
        )
        away = Team.objects.create(
            name="D2", sport=self.soccer, season=draft, captain=self.player
        )
        self.play(3, 0, {self.sam: home}, home=home, away=away, goals={self.sam: 3})
        self.assertEqual(self.codes(self.alex), [])
        self.assertEqual(self.codes(self.sam), [])


class CareerBadgeTests(AwardFixtures):
    def test_ever_present_after_ten_in_a_row(self):
        for _ in range(9):
            self.play(1, 1, {self.alex: self.home})
        self.assertNotIn("ever-present", self.codes(self.alex))
        last = self.play(1, 1, {self.alex: self.home})
        grant = next(g for g in compute_grants() if g.code == "ever-present")
        self.assertEqual(grant.earned_on, last.starts_at.date())

    def test_a_missed_match_resets_the_streak(self):
        for _ in range(5):
            self.play(1, 1, {self.alex: self.home})
        self.play(1, 1, {self.sam: self.home})
        for _ in range(9):
            self.play(1, 1, {self.alex: self.home})
        self.assertNotIn("ever-present", self.codes(self.alex))

    def test_multi_sport(self):
        volleyball = Sport.objects.create(name="Volleyball")
        teams = []
        for sport in (self.soccer, self.hoops, volleyball):
            pair = [
                Team.objects.create(
                    name=f"{sport.name} {i}",
                    sport=sport,
                    season=self.season,
                    captain=self.player,
                )
                for i in (1, 2)
            ]
            teams.append(pair)
        for home, away in teams[:2]:
            self.play(1, 1, {self.alex: home}, home=home, away=away)
        self.assertNotIn("multi-sport", self.codes(self.alex))
        home, away = teams[2]
        self.play(1, 1, {self.alex: home}, home=home, away=away)
        self.assertIn("multi-sport", self.codes(self.alex))

    def test_veteran_needs_three_semesters(self):
        for i, term in enumerate(("2026-spring", "2026-fall", "2027-spring")):
            season = Season.objects.create(
                name=term,
                start_date=datetime.date(2026 + i, 1, 1),
                state=SeasonState.OPEN,
                term=term,
            )
            home = Team.objects.create(
                name=f"H{i}", sport=self.soccer, season=season, captain=self.player
            )
            away = Team.objects.create(
                name=f"A{i}", sport=self.soccer, season=season, captain=self.player
            )
            self.play(1, 1, {self.alex: home}, home=home, away=away)
            if i < 2:
                self.assertNotIn("veteran", self.codes(self.alex))
        self.assertIn("veteran", self.codes(self.alex))


class SeasonBadgeTests(AwardFixtures):
    def test_captains_armband_after_five_matches(self):
        Roster.objects.create(
            team=self.home, player=self.alex, role=Roster.Role.CAPTAIN
        )
        for _ in range(4):
            self.play(1, 0)
        self.assertNotIn("captains-armband", self.codes(self.alex))
        self.play(1, 0)
        grant = next(g for g in compute_grants() if g.code == "captains-armband")
        self.assertEqual(
            (grant.season_id, grant.team_id), (self.season.pk, self.home.pk)
        )

    def close(self):
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.CLOSED)

    def season_codes(self, player):
        return [
            code
            for code in self.codes(player)
            if code in ("champion", "iron-player", "unbeaten")
        ]

    def test_season_badges_wait_for_the_season_to_close(self):
        for _ in range(5):
            self.play(1, 0, {self.alex: self.home})
        self.assertEqual(self.season_codes(self.alex), [])
        self.close()
        self.assertEqual(
            self.season_codes(self.alex), ["champion", "iron-player", "unbeaten"]
        )

    def test_iron_player_needs_every_match(self):
        for _ in range(5):
            self.play(1, 0, {self.alex: self.home, self.sam: self.home})
        self.play(1, 0, {self.alex: self.home})
        self.close()
        self.assertIn("iron-player", self.codes(self.alex))
        self.assertNotIn("iron-player", self.codes(self.sam))

    def test_a_loss_means_not_unbeaten(self):
        for _ in range(5):
            self.play(1, 0, {self.alex: self.home})
        self.play(0, 1, {self.alex: self.home})
        self.close()
        self.assertNotIn("unbeaten", self.codes(self.alex))
        self.assertIn("champion", self.codes(self.alex))

    def test_champion_only_for_the_top_team(self):
        self.play(1, 0, {self.alex: self.home, self.jo: self.away})
        self.close()
        self.assertIn("champion", self.codes(self.alex))
        self.assertNotIn("champion", self.codes(self.jo))


class SyncTests(AwardFixtures):
    def test_adds_then_changes_nothing(self):
        self.play(2, 0, {self.alex: self.home})
        added, removed = sync_awards(TODAY)
        self.assertEqual(([a.code for a in added], removed), (["clean-sheet"], []))
        self.assertEqual(sync_awards(TODAY), ([], []))
        self.assertEqual(PlayerAward.objects.count(), 1)

    def test_a_score_correction_removes_the_award(self):
        match = self.play(2, 0, {self.alex: self.home})
        sync_awards(TODAY)
        Match.objects.filter(pk=match.pk).update(away_score=1)
        added, removed = sync_awards(TODAY)
        self.assertEqual([a.code for a in removed], ["clean-sheet"])
        self.assertFalse(PlayerAward.objects.exists())

    def test_dry_run_saves_nothing(self):
        self.play(2, 0, {self.alex: self.home})
        added, _ = sync_awards(TODAY, dry_run=True)
        self.assertEqual(len(added), 1)
        self.assertFalse(PlayerAward.objects.exists())


class NotificationTests(AwardFixtures):
    def setUp(self):
        super().setUp()
        self.play(2, 0, {self.alex: self.home})  # Nov 2
        Notification.objects.all().delete()

    def test_recent_awards_notify(self):
        sync_awards(datetime.date(2026, 11, 5))
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.alex)
        self.assertEqual(notification.verb, "You earned the Clean sheet badge.")
        self.assertEqual(
            notification.link,
            reverse("profiles:detail", args=[self.alex.pk]) + "#badges",
        )

    def test_old_awards_are_saved_quietly(self):
        sync_awards(datetime.date(2026, 12, 20))
        self.assertTrue(PlayerAward.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_no_notify_and_muted(self):
        sync_awards(datetime.date(2026, 11, 5), notify=False)
        PlayerAward.objects.all().delete()
        with muted():
            sync_awards(datetime.date(2026, 11, 5))
        self.assertFalse(Notification.objects.exists())

    def test_removing_sends_nothing(self):
        sync_awards(datetime.date(2026, 11, 5))
        Notification.objects.all().delete()
        Match.objects.update(away_score=1)
        sync_awards(datetime.date(2026, 11, 5))
        self.assertFalse(Notification.objects.exists())


class CommandTests(AwardFixtures):
    def run_command(self, *args):
        out = StringIO()
        call_command("grant_awards", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_lists_and_saves_nothing(self):
        self.play(2, 0, {self.alex: self.home})
        out = self.run_command("--dry-run", "--today", "2026-11-05")
        self.assertIn("Would add 1 award(s).", out)
        self.assertIn(f"+ clean-sheet for user {self.alex.pk}", out)
        self.assertFalse(PlayerAward.objects.exists())

    def test_saves_and_reports(self):
        self.play(2, 0, {self.alex: self.home})
        out = self.run_command("--no-notify")
        self.assertIn("Added 1 award(s).", out)
        self.assertIn("Removed 0 award(s).", out)
        self.assertEqual(PlayerAward.objects.count(), 1)

    def test_reports_removals(self):
        match = self.play(2, 0, {self.alex: self.home})
        self.run_command("--no-notify")
        Match.objects.filter(pk=match.pk).update(away_score=1)
        out = self.run_command("--no-notify")
        self.assertIn("Removed 1 award(s).", out)
        self.assertIn(f"- clean-sheet for user {self.alex.pk}", out)

    def test_award_str(self):
        self.play(2, 0, {self.alex: self.home})
        self.run_command("--no-notify")
        self.alex.first_name, self.alex.last_name = "Alex", "Lee"
        self.alex.save()
        self.assertEqual(str(PlayerAward.objects.get()), "Alex Lee: Clean sheet")

    def test_bad_date(self):
        with self.assertRaises(CommandError):
            self.run_command("--today", "yesterday")


class ProfileTests(AwardFixtures):
    def profile(self, player):
        self.client.force_login(self.sam)
        return self.client.get(reverse("profiles:detail", args=[player.pk]))

    def test_profile_lists_badges_with_counts(self):
        self.play(2, 0, {self.alex: self.home})
        self.play(3, 0, {self.alex: self.home}, goals={self.alex: 3})
        sync_awards(TODAY, notify=False)
        response = self.profile(self.alex)
        self.assertContains(response, 'id="badges"')
        self.assertContains(response, "Clean sheet")
        self.assertContains(response, "×2")
        self.assertContains(response, "Hat trick")
        self.assertContains(response, "3 earned")

    def test_profile_with_no_badges(self):
        self.assertContains(self.profile(self.alex), "No badges yet")
