"""Pickup games (#381)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from matches.tests import MatchFixtures, make_user

from . import signals
from .models import PickupGame, PickupRSVP
from .rules import cancel, can_host, is_open, join, leave, lineup, status_of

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


class Captured:
    """Collect a signal's sends."""

    def __init__(self, signal):
        self.sends = []
        self.signal = signal

    def __enter__(self):
        self.signal.connect(self.receive)
        return self

    def __exit__(self, *exc):
        self.signal.disconnect(self.receive)

    def receive(self, sender, **kwargs):
        self.sends.append(kwargs)


class RulesTests(PickupFixtures):
    def setUp(self):
        super().setUp()
        self.ann, self.bo, self.cy = (make_user(n) for n in ("ann", "bo", "cy"))

    def test_first_come_first_served(self):
        self.assertEqual(join(self.game, self.ann), "going")
        self.assertEqual(join(self.game, self.bo), "going")
        self.assertEqual(join(self.game, self.cy), "waitlist")
        result = lineup(self.game)
        self.assertEqual(
            (result.going, result.waitlist, result.spots_left),
            ([self.ann, self.bo], [self.cy], 0),
        )

    def test_join_twice_keeps_the_place(self):
        join(self.game, self.ann)
        join(self.game, self.bo)
        join(self.game, self.ann)
        self.assertEqual(lineup(self.game).going, [self.ann, self.bo])

    def test_a_going_player_leaving_promotes_the_first_waiter(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        with Captured(signals.promoted) as captured, self.captureOnCommitCallbacks(
            execute=True
        ):
            self.assertEqual(leave(self.game, self.ann), self.cy)
        self.assertEqual(lineup(self.game).going, [self.bo, self.cy])
        self.assertEqual(captured.sends[0]["user"], self.cy)

    def test_a_waiter_leaving_promotes_nobody(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        with Captured(signals.promoted) as captured, self.captureOnCommitCallbacks(
            execute=True
        ):
            self.assertIsNone(leave(self.game, self.cy))
            self.assertIsNone(leave(self.game, make_user("stranger")))
        self.assertEqual(captured.sends, [])

    def test_cancel_tells_everyone_but_the_canceller(self):
        join(self.game, self.ann)
        join(self.game, self.admin)
        with Captured(signals.cancelled) as captured, self.captureOnCommitCallbacks(
            execute=True
        ):
            cancel(self.game, self.admin)
            cancel(self.game, self.admin)
        self.game.refresh_from_db()
        self.assertTrue(self.game.is_cancelled)
        self.assertEqual(len(captured.sends), 1)
        self.assertEqual(captured.sends[0]["user_ids"], {self.ann.pk})

    def test_open_until_kick_off_and_not_cancelled(self):
        self.assertTrue(is_open(self.game))
        self.assertFalse(is_open(self.game, self.game.starts_at))
        self.game.is_cancelled = True
        self.assertFalse(is_open(self.game))

    def test_status_of(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        rsvps = list(self.game.rsvps.all())
        self.assertEqual(
            [status_of(self.game, u, rsvps) for u in (self.ann, self.cy, self.admin)],
            ["going", "waitlist", None],
        )

    def test_only_league_admins_host(self):
        self.assertTrue(can_host(self.admin))
        self.assertFalse(can_host(self.ann))
