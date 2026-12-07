"""Pick'em: pick the winners of this week's matches (#374)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from profiles.models import PlayerProfile
from teams.models import Season
from teams.season_rules import SeasonState

from .models import Match, Pick
from .pickem import (
    LEADERBOARD_LIMIT,
    PICK_WINDOW,
    allowed_choices,
    can_pick,
    leaderboard,
    open_matches,
)
from .tests import MatchFixtures, make_user

DAY = datetime.timedelta(days=1)
HOUR = datetime.timedelta(hours=1)


class PickFixtures(MatchFixtures):
    def setUp(self):
        self.fan = make_user("fan")
        self.match = self.upcoming(DAY)

    def upcoming(self, away_in, **overrides):
        start = timezone.now() + away_in
        values = dict(starts_at=start, ends_at=start + HOUR)
        values.update(overrides)
        match = self.build(**values)
        match.save()
        return match

    def played(self, home_score, away_score, days_ago=1, **overrides):
        start = timezone.now() - days_ago * DAY
        return Match.objects.create(
            **{
                "season": self.season,
                "home_team": self.home,
                "away_team": self.away,
                "facility": self.field,
                "starts_at": start,
                "ends_at": start + HOUR,
                "home_score": home_score,
                "away_score": away_score,
                **overrides,
            }
        )


class PickModelTests(PickFixtures):
    def test_one_pick_per_user_per_match(self):
        Pick.objects.create(match=self.match, user=self.fan, choice="home")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Pick.objects.create(match=self.match, user=self.fan, choice="away")

    def test_only_home_draw_or_away(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Pick.objects.create(match=self.match, user=self.fan, choice="win")

    def test_str(self):
        pick = Pick.objects.create(match=self.match, user=self.fan, choice="draw")
        self.assertIn("picked Draw", str(pick))


class OpenTests(PickFixtures):
    def test_open_within_the_week_until_kick_off(self):
        self.assertTrue(can_pick(self.match))
        self.assertFalse(can_pick(self.match, self.match.starts_at))
        later = self.upcoming(PICK_WINDOW + HOUR)
        self.assertFalse(can_pick(later))

    def test_closed_for_cancelled_scored_or_closed_seasons(self):
        self.match.cancel()
        self.assertFalse(can_pick(self.match))
        scored = self.upcoming(DAY, home_score=1, away_score=0)
        self.assertFalse(can_pick(scored))
        live = self.upcoming(2 * DAY)
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.CLOSED)
        live.refresh_from_db()
        self.assertFalse(
            can_pick(Match.objects.select_related("season").get(pk=live.pk))
        )

    def test_open_matches_lists_the_week_soonest_first(self):
        later = self.upcoming(3 * DAY)
        self.upcoming(PICK_WINDOW + DAY)
        self.played(1, 0)
        cancelled = self.upcoming(2 * DAY)
        cancelled.cancel()
        self.assertEqual(list(open_matches(self.fan)), [self.match, later])

    def test_draft_seasons_are_hidden(self):
        Season.objects.filter(pk=self.season.pk).update(state=SeasonState.DRAFT)
        self.assertEqual(list(open_matches(self.fan)), [])

    def test_draw_only_where_the_sport_allows_it(self):
        self.assertEqual(allowed_choices(self.match), ["home", "draw", "away"])
        self.soccer.allows_draws = False
        self.soccer.save()
        self.match.refresh_from_db()
        self.assertEqual(
            allowed_choices(Match.objects.get(pk=self.match.pk)), ["home", "away"]
        )


class LeaderboardTests(PickFixtures):
    def pick(self, user, match, choice):
        Pick.objects.create(match=match, user=user, choice=choice)

    def test_ranks_by_correct_then_accuracy_then_name(self):
        win, draw, loss = self.played(2, 0), self.played(1, 1), self.played(0, 3)
        ann, bob, cy = make_user("ann"), make_user("bob"), make_user("cy")
        for user, first in ((ann, "Ann"), (bob, "Bob"), (cy, "Cy")):
            user.first_name = first
            user.save()
        # ann 2 of 3, bob 2 of 2, cy 1 of 1.
        self.pick(ann, win, "home")
        self.pick(ann, draw, "draw")
        self.pick(ann, loss, "home")
        self.pick(bob, win, "home")
        self.pick(bob, loss, "away")
        self.pick(cy, draw, "draw")
        rows, mine = leaderboard(self.season, ann)
        self.assertEqual([r.user for r in rows], [bob, ann, cy])
        self.assertEqual(
            [(r.rank, r.correct, r.settled) for r in rows],
            [(1, 2, 2), (2, 2, 3), (3, 1, 1)],
        )
        self.assertEqual((mine.correct, mine.settled, mine.accuracy), (2, 3, 67))

    def test_ties_share_a_rank(self):
        win = self.played(2, 0)
        ann, bob = make_user("ann"), make_user("bob")
        self.pick(ann, win, "home")
        self.pick(bob, win, "home")
        rows, _ = leaderboard(self.season, self.fan)
        self.assertEqual([r.rank for r in rows], [1, 1])

    def test_open_and_other_season_picks_do_not_count(self):
        self.pick(self.fan, self.match, "home")
        other = self.played(
            1,
            0,
            season=self.other_season,
            home_team=self.outsider,
            away_team=self.make_team("Rivals", self.soccer, self.other_season),
        )
        self.pick(self.fan, other, "home")
        rows, mine = leaderboard(self.season, self.fan)
        self.assertEqual((rows, mine), ([], None))

    def test_opted_out_users_see_only_their_own_record(self):
        win = self.played(2, 0)
        self.pick(self.fan, win, "home")
        PlayerProfile.objects.update_or_create(
            user=self.fan, defaults={"show_on_leaderboards": False}
        )
        rows, mine = leaderboard(self.season, self.fan)
        self.assertEqual(rows, [])
        self.assertEqual(mine.correct, 1)

    def test_top_limit_and_two_queries(self):
        win = self.played(2, 0)
        for i in range(LEADERBOARD_LIMIT + 2):
            self.pick(make_user(f"p{i}"), win, "home")
        with self.assertNumQueries(2):
            rows, _ = leaderboard(self.season, self.fan)
        self.assertEqual(len(rows), LEADERBOARD_LIMIT)
