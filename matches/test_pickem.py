"""Pick'em: pick the winners of this week's matches (#374)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Match, Pick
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
