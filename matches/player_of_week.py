"""Player of the week: the best single game of last week, fair across sports (#379).

The week is the last full Monday-to-Sunday week in New York time. Each game is
a player's scoring stat in one counted match. It is scored as a z-score
against the sport's average and spread per appearance, over counted matches up
to the end of that week, so 3 futsal goals and 30 basketball points compare
fairly. The highest z-score wins; a tie goes to the higher value, then name.

Sports with no scoring stat, and players who opted out of leaderboards, are
left out. Only seasons the viewer can see count.
"""

import datetime
import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import Count, F, Sum
from django.utils import timezone

from profiles.models import PlayerProfile

from .models import MatchAppearance, PlayerStat
from .schedule import scoring_event_types, seasons_visible_to
from .standings import counted_matches
from .stats import _name_key

NEW_YORK = ZoneInfo("America/New_York")
WEEK = datetime.timedelta(days=7)


@dataclass
class PlayerOfWeek:
    player: object
    team: object
    match: object
    event_type: object
    value: int
    z: float
    week_start: datetime.date

    @property
    def opponent(self):
        match = self.match
        return (
            match.away_team if self.team.pk == match.home_team_id else match.home_team
        )


def last_full_week(now=None):
    """(start, end): Monday 00:00 to the next Monday 00:00, New York time."""
    today = timezone.localtime(now or timezone.now(), NEW_YORK).date()
    this_monday = today - datetime.timedelta(days=today.weekday())
    start_day = this_monday - WEEK
    return (
        datetime.datetime.combine(start_day, datetime.time.min, tzinfo=NEW_YORK),
        datetime.datetime.combine(this_monday, datetime.time.min, tzinfo=NEW_YORK),
    )


def sport_spread(matches, scoring):
    """{sport id: (mean, standard deviation)} of the scoring stat per appearance.

    Two queries. A sport with no appearances or no spread is left out.
    """
    appearances = dict(
        MatchAppearance.objects.filter(match__in=matches)
        .values_list("match__home_team__sport_id")
        .annotate(n=Count("pk"))
        .order_by()
    )
    sport_of_type = {event_type.pk: sport for sport, event_type in scoring.items()}
    spread = {}
    for event_type_id, total, squares in (
        PlayerStat.objects.filter(match__in=matches, event_type_id__in=sport_of_type)
        .values_list("event_type_id")
        .annotate(total=Sum("value"), squares=Sum(F("value") * F("value")))
        .order_by()
    ):
        sport = sport_of_type[event_type_id]
        n = appearances.get(sport, 0)
        if not n:
            continue
        mean = total / n
        variance = squares / n - mean * mean
        if variance > 0:
            spread[sport] = (mean, math.sqrt(variance))
    return spread


def player_of_the_week(user, now=None):
    """The PlayerOfWeek for the last full week, or None. Six queries."""
    start, end = last_full_week(now)
    visible = counted_matches().filter(season__in=seasons_visible_to(user))
    week = visible.filter(starts_at__gte=start, starts_at__lt=end)
    sport_ids = set(
        week.values_list("home_team__sport_id", flat=True).distinct().order_by()
    )
    scoring = scoring_event_types(sport_ids)
    if not scoring:
        return None
    spread = sport_spread(
        visible.filter(starts_at__lt=end, home_team__sport_id__in=scoring), scoring
    )
    hidden = PlayerProfile.objects.filter(show_on_leaderboards=False).values("user_id")
    best, best_key = None, None
    for stat in (
        PlayerStat.objects.filter(
            match__in=week,
            event_type_id__in=[event_type.pk for event_type in scoring.values()],
            value__gt=0,
        )
        .exclude(player_id__in=hidden)
        .select_related(
            "player",
            "team__sport",
            "event_type",
            "match__home_team",
            "match__away_team",
        )
    ):
        sport = stat.event_type.sport_id
        if sport not in spread or scoring[sport].pk != stat.event_type_id:
            continue
        mean, deviation = spread[sport]
        z = (stat.value - mean) / deviation
        key = (-z, -stat.value, *_name_key(stat.player))
        if best_key is None or key < best_key:
            best_key = key
            best = PlayerOfWeek(
                stat.player,
                stat.team,
                stat.match,
                stat.event_type,
                stat.value,
                z,
                start.date(),
            )
    return best
