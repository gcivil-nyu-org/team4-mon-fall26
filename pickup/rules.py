"""Who is going, who waits, joining, leaving and cancelling (#381).

Join order decides everything: the first `capacity` RSVPs are going, the
rest wait, first come first served. Writes lock the game row, so two players
can't take the last spot at once.
"""

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from accounts.roles import LEAGUE_ADMIN_ROLE, has_role

from . import signals
from .models import PickupGame, PickupRSVP


@dataclass
class Lineup:
    going: list  # Users, in join order.
    waitlist: list
    capacity: int

    @property
    def spots_left(self):
        return max(0, self.capacity - len(self.going))


def can_host(user):
    return user.is_superuser or has_role(user, LEAGUE_ADMIN_ROLE)


def is_open(game, now=None):
    """Players can still join or leave: not cancelled and not started."""
    return not game.is_cancelled and game.starts_at > (now or timezone.now())


def lineup(game, rsvps=None):
    """The Lineup from the game's RSVPs (one query unless given)."""
    if rsvps is None:
        rsvps = list(game.rsvps.select_related("user"))
    users = [rsvp.user for rsvp in rsvps]
    cut = game.capacity
    return Lineup(users[:cut], users[cut:], cut)


def status_of(game, user, rsvps):
    """ "going", "waitlist" or None for this user."""
    ids = [rsvp.user_id for rsvp in rsvps]
    if user.pk not in ids:
        return None
    return "going" if ids.index(user.pk) < game.capacity else "waitlist"


def _locked(game):
    return PickupGame.objects.select_for_update().get(pk=game.pk)


def join(game, user):
    """Add the user, returning "going" or "waitlist". Idempotent."""
    with transaction.atomic():
        game = _locked(game)
        PickupRSVP.objects.get_or_create(game=game, user=user)
        return status_of(game, user, list(game.rsvps.all()))


def leave(game, user):
    """Remove the user. A going player's spot goes to the first on the waitlist."""
    with transaction.atomic():
        game = _locked(game)
        rsvps = list(game.rsvps.select_related("user"))
        ids = [rsvp.user_id for rsvp in rsvps]
        if user.pk not in ids:
            return None
        position = ids.index(user.pk)
        game.rsvps.filter(user=user).delete()
        if position < game.capacity and len(rsvps) > game.capacity:
            promoted = rsvps[game.capacity].user
            transaction.on_commit(
                lambda: signals.promoted.send(
                    sender=PickupGame, game=game, user=promoted
                )
            )
            return promoted
    return None


def cancel(game, by):
    """Cancel the game and tell everyone who joined, except whoever cancelled."""
    with transaction.atomic():
        game = _locked(game)
        if game.is_cancelled:
            return
        game.is_cancelled = True
        game.save(update_fields=["is_cancelled"])
        user_ids = set(game.rsvps.values_list("user_id", flat=True)) - {by.pk}
        transaction.on_commit(
            lambda: signals.cancelled.send(
                sender=PickupGame, game=game, user_ids=user_ids, by=by
            )
        )
