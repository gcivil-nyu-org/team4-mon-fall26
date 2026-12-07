"""Pick'em: pick the winners of this week's matches (#374).

Open: a scheduled match with no result in a live season the user can see,
starting within PICK_WINDOW. A pick can change until kick-off. Draw is a
choice only when the sport allows draws.

The leaderboard counts picks on matches with a result: correct picks first,
then accuracy, then name. Users who opted out of leaderboards on their profile
are left off it, but still see their own record.
"""

import datetime
from dataclasses import dataclass

from django.db.models import Q
from django.utils import timezone

from profiles.models import PlayerProfile

from .models import Match, Pick, _live_season_states
from .schedule import seasons_visible_to
from .standings import counted_matches
from .stats import _name_key

PICK_WINDOW = datetime.timedelta(days=7)
LEADERBOARD_LIMIT = 25

Choice = Pick.Choice


def allowed_choices(match):
    """The choices for this match, in the order the page shows them."""
    if match.home_team.sport.allows_draws:
        return [Choice.HOME, Choice.DRAW, Choice.AWAY]
    return [Choice.HOME, Choice.AWAY]


def can_pick(match, now=None):
    now = now or timezone.now()
    return (
        match.can_change
        and not match.has_result
        and now < match.starts_at <= now + PICK_WINDOW
    )


def open_matches(user, now=None):
    """Matches the user can pick now, soonest first."""
    now = now or timezone.now()
    return (
        Match.objects.scheduled()
        .filter(
            Q(home_score__isnull=True) | Q(away_score__isnull=True),
            season__in=seasons_visible_to(user),
            season__state__in=_live_season_states(),
            starts_at__gt=now,
            starts_at__lte=now + PICK_WINDOW,
        )
        .select_related("season", "facility", "home_team__sport", "away_team__sport")
        .order_by("starts_at", "pk")
    )


def outcome(home_score, away_score):
    if home_score > away_score:
        return Choice.HOME
    if home_score < away_score:
        return Choice.AWAY
    return Choice.DRAW


@dataclass
class PickRecord:
    user: object
    correct: int = 0
    settled: int = 0
    rank: int = 0

    @property
    def accuracy(self):
        """Whole percent of settled picks that were right."""
        return round(100 * self.correct / self.settled) if self.settled else 0


def leaderboard(season, viewer):
    """(the top LEADERBOARD_LIMIT records, the viewer's record or None).

    Two queries: the settled picks with their users, and the opt-outs.
    """
    records = {}
    for pick in Pick.objects.filter(
        match__in=counted_matches().filter(season=season)
    ).select_related("user", "match"):
        record = records.setdefault(pick.user_id, PickRecord(pick.user))
        record.settled += 1
        if pick.choice == outcome(pick.match.home_score, pick.match.away_score):
            record.correct += 1
    mine = records.get(viewer.pk)
    hidden = set(
        PlayerProfile.objects.filter(
            show_on_leaderboards=False, user_id__in=records
        ).values_list("user_id", flat=True)
    )
    rows = sorted(
        (record for pk, record in records.items() if pk not in hidden),
        key=lambda r: (-r.correct, -r.correct / r.settled, *_name_key(r.user)),
    )
    previous, rank = None, 0
    for position, record in enumerate(rows, start=1):
        key = (record.correct, record.correct / record.settled)
        if key != previous:
            rank, previous = position, key
        record.rank = rank
    return rows[:LEADERBOARD_LIMIT], mine
