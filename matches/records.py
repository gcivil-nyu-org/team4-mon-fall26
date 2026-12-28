"""Single-game records: the best values of each stat in one match.

The same rules as the player leaderboards: counted matches in seasons the
viewer can see, without players who opted out on their profile. One query
for all event types, whatever the number of matches.
"""

from dataclasses import dataclass, field

from django.db.models import F, Window
from django.db.models.functions import Rank

from teams.models import EventType

from .leaderboards import leaderboard_event_types, leaderboard_matches, public_players
from .models import PlayerStat

RECORDS_LIMIT = 5


@dataclass
class RecordRow:
    rank: int
    stat: PlayerStat  # Its player, team and match are loaded.

    @property
    def opponent(self):
        match = self.stat.match
        if self.stat.team_id == match.home_team_id:
            return match.away_team
        return match.home_team


@dataclass
class RecordBoard:
    event_type: EventType
    rows: list = field(default_factory=list)


def stat_records(user, sport, season=None, limit=RECORDS_LIMIT):
    """One RecordBoard per event type of the sport, scoring stat first.

    Each board holds the `limit` highest single-match values above 0, ranked
    1, 1, 3 on the value, so a tie at the cut-off shows every tied row. Equal
    values list the earliest match first: the first to set the record.
    """
    event_types = leaderboard_event_types(sport)
    if not event_types:
        return []
    matches = leaderboard_matches(user, sport, season)
    rows = (
        PlayerStat.objects.filter(
            public_players(), match__in=matches, event_type__in=event_types, value__gt=0
        )
        .annotate(
            rank=Window(
                Rank(), partition_by=F("event_type_id"), order_by=F("value").desc()
            )
        )
        .filter(rank__lte=limit)
        .select_related(
            "player",
            "team__sport",
            "team__division",
            "match__home_team__sport",
            "match__away_team__sport",
        )
        .order_by("event_type_id", "rank", "match__starts_at", "pk")
    )
    by_type = {}
    for stat in rows:
        by_type.setdefault(stat.event_type_id, []).append(
            RecordRow(rank=stat.rank, stat=stat)
        )
    return [
        RecordBoard(event_type=event_type, rows=by_type.get(event_type.pk, []))
        for event_type in event_types
    ]
