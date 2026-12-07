"""Pickup games (#381)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from matches.tests import MatchFixtures, make_user

from .models import PickupGame, PickupRSVP

HOUR = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)


class PickupFixtures(MatchFixtures):
    def setUp(self):
        self.game = self.make_game()

    def make_game(self, capacity=2, away_in=DAY, **overrides):
        start = timezone.now() + away_in
        values = dict(
            sport=self.soccer,
            facility=self.field,
            starts_at=start,
            ends_at=start + 2 * HOUR,
            capacity=capacity,
            host=self.admin,
        )
        values.update(overrides)
        return PickupGame.objects.create(**values)


class ModelTests(PickupFixtures):
    def test_one_rsvp_per_user(self):
        user = make_user("ann")
        PickupRSVP.objects.create(game=self.game, user=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PickupRSVP.objects.create(game=self.game, user=user)

    def test_capacity_range(self):
        for capacity in (1, 51):
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.make_game(capacity=capacity)

    def test_ends_after_start(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_game(ends_at=timezone.now())

    def test_titles(self):
        self.assertEqual(str(self.game), "Soccer pickup at Pier 40")
        self.assertEqual(self.make_game(sport=None).title, "Open gym pickup")
        rsvp = PickupRSVP.objects.create(game=self.game, user=make_user("ann"))
        self.assertIn("for Soccer pickup", str(rsvp))
