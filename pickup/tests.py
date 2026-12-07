"""Pickup games (#381)."""

import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from matches.tests import MatchFixtures, make_user
from notifications.models import Notification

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


class PageTests(PickupFixtures):
    def setUp(self):
        super().setUp()
        self.ann, self.bo, self.cy = (make_user(n) for n in ("ann", "bo", "cy"))

    def post(self, user, name, game=None):
        self.client.force_login(user)
        return self.client.post(reverse(name, args=[(game or self.game).pk]))

    def test_list_shows_spots_and_the_viewers_place(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        self.make_game(away_in=-DAY)  # Past: not listed.
        cancelled = self.make_game(away_in=2 * DAY)
        cancel(cancelled, self.admin)
        self.client.force_login(self.cy)
        response = self.client.get(reverse("pickup:list"))
        self.assertEqual([r["game"] for r in response.context["rows"]], [self.game])
        self.assertContains(response, "2 of 2 going")
        self.assertContains(response, "1 waiting")
        self.assertContains(response, "Waitlist</span>")
        self.assertNotContains(response, reverse("pickup:create"))

    def test_list_empty_state_and_host_button(self):
        PickupGame.objects.all().delete()
        self.client.force_login(self.admin)
        response = self.client.get(reverse("pickup:list"))
        self.assertContains(response, "No pickup games coming up")
        self.assertContains(response, reverse("pickup:create"))

    def test_join_then_leave_from_the_page(self):
        response = self.post(self.ann, "pickup:join")
        self.assertRedirects(response, reverse("pickup:detail", args=[self.game.pk]))
        self.assertEqual(lineup(self.game).going, [self.ann])
        self.post(self.ann, "pickup:leave")
        self.assertEqual(lineup(self.game).going, [])

    def test_detail_shows_going_and_the_numbered_waitlist(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        self.client.force_login(self.cy)
        response = self.client.get(reverse("pickup:detail", args=[self.game.pk]))
        self.assertContains(response, "You're on the waitlist")
        self.assertEqual(response.context["lineup"].waitlist, [self.cy])
        self.assertContains(response, ">Leave</button>", html=False)

    def test_full_game_offers_the_waitlist(self):
        join(self.game, self.ann)
        join(self.game, self.bo)
        self.client.force_login(self.cy)
        response = self.client.get(reverse("pickup:detail", args=[self.game.pk]))
        self.assertContains(response, "Join the waitlist")

    def test_promotion_notifies_the_waiter(self):
        for user in (self.ann, self.bo, self.cy):
            join(self.game, user)
        with self.captureOnCommitCallbacks(execute=True):
            self.post(self.ann, "pickup:leave")
        notice = Notification.objects.get(recipient=self.cy)
        self.assertIn("A spot opened", notice.verb)
        self.assertEqual(notice.link, reverse("pickup:detail", args=[self.game.pk]))

    def test_cancel_notifies_and_closes_the_game(self):
        join(self.game, self.ann)
        with self.captureOnCommitCallbacks(execute=True):
            self.post(self.admin, "pickup:cancel")
        self.assertIn("Cancelled:", Notification.objects.get(recipient=self.ann).verb)
        response = self.post(self.bo, "pickup:join")
        self.assertRedirects(response, reverse("pickup:detail", args=[self.game.pk]))
        self.assertEqual(lineup(self.game).going, [self.ann])

    def test_players_cannot_cancel_or_create(self):
        self.assertEqual(self.post(self.ann, "pickup:cancel").status_code, 403)
        self.client.force_login(self.ann)
        self.assertEqual(self.client.get(reverse("pickup:create")).status_code, 403)

    def test_joining_a_full_game_puts_you_on_the_waitlist(self):
        join(self.game, self.ann)
        join(self.game, self.bo)
        self.post(self.cy, "pickup:join")
        self.assertEqual(lineup(self.game).waitlist, [self.cy])

    def test_no_leaving_a_cancelled_game(self):
        join(self.game, self.ann)
        cancel(self.game, self.admin)
        self.post(self.ann, "pickup:leave")
        self.assertTrue(self.game.rsvps.filter(user=self.ann).exists())

    def test_no_joining_after_kick_off(self):
        started = self.make_game(away_in=-HOUR)
        self.post(self.ann, "pickup:join", started)
        self.assertFalse(started.rsvps.exists())


class CreateTests(PickupFixtures):
    def data(self, **overrides):
        start = timezone.localtime(timezone.now() + 3 * DAY).replace(
            hour=18, minute=0, second=0, microsecond=0
        )
        values = {
            "sport": self.soccer.pk,
            "facility": self.field.pk,
            "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": (start + 2 * HOUR).strftime("%Y-%m-%dT%H:%M"),
            "capacity": "10",
            "note": "Bring a light and a dark shirt",
        }
        values.update(overrides)
        return values

    def create(self, **overrides):
        self.client.force_login(self.admin)
        return self.client.post(reverse("pickup:create"), self.data(**overrides))

    def test_admin_creates_a_game(self):
        response = self.create()
        game = PickupGame.objects.latest("pk")
        self.assertRedirects(response, reverse("pickup:detail", args=[game.pk]))
        self.assertEqual((game.host, game.capacity), (self.admin, 10))

    def test_open_gym_has_no_sport(self):
        self.create(sport="")
        self.assertIsNone(PickupGame.objects.latest("pk").sport)

    def test_refuses_bad_times_and_capacity(self):
        before = PickupGame.objects.count()
        data = self.data()
        for overrides in (
            {"ends_at": data["starts_at"]},
            {"starts_at": "2020-01-01T10:00", "ends_at": "2020-01-01T12:00"},
            {"capacity": "1"},
            {"capacity": "51"},
        ):
            with self.subTest(**overrides):
                self.assertEqual(self.create(**overrides).status_code, 200)
        self.assertEqual(PickupGame.objects.count(), before)

    def test_refuses_a_facility_clash_with_a_league_match(self):
        data = self.data()
        start = timezone.make_aware(
            datetime.datetime.strptime(data["starts_at"], "%Y-%m-%dT%H:%M")
        )
        self.build(starts_at=start + HOUR, ends_at=start + 3 * HOUR).save()
        response = self.create()
        self.assertContains(response, "A league match uses Pier 40 at this time.")


class LinkTests(PickupFixtures):
    def test_schedule_and_facilities_link_to_pickup_games(self):
        self.client.force_login(make_user("ann"))
        for name in ("matches:schedule", "facilities:map"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, reverse("pickup:list"))
