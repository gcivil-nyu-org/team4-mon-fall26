"""Player comparison: two players' stats in one sport, side by side.

The leaderboard rules apply: counted matches in seasons the viewer can see,
and players who opted out of leaderboards can't be picked.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db.models import Count, Sum

from profiles.models import PlayerProfile
from teams.event_types import scoring_event_type
from teams.models import EventType

from .models import MatchAppearance, PlayerStat
from .stats import _name_key, ordered_event_types, per_game, visible_counted_matches


@dataclass
class CompareRow:
    event_type: EventType
    totals: list  # One per player.
    per_game: list  # One per player, None with no games.

    @property
    def cells(self):
        """(total, per game, is the higher per game) for each player."""
        return [
            (total, average, self.leader == index)
            for index, (total, average) in enumerate(zip(self.totals, self.per_game))
        ]

    @property
    def leader(self):
        """0 or 1 for the higher per-game value, None on a tie or no games."""
        a, b = self.per_game
        if a is None or b is None or a == b:
            return None
        return 0 if a > b else 1


def _matches(user, sport, season):
    matches = visible_counted_matches(user).filter(home_team__sport=sport)
    if season is not None:
        matches = matches.filter(season=season)
    return matches


def comparable_players(user, sport, season=None):
    """Players who appeared in the sport's matches and allow leaderboards."""
    hidden = PlayerProfile.objects.filter(show_on_leaderboards=False).values("user_id")
    ids = (
        MatchAppearance.objects.filter(match__in=_matches(user, sport, season))
        .exclude(player_id__in=hidden)
        .values("player_id")
    )
    players = list(get_user_model().objects.filter(pk__in=ids))
    players.sort(key=_name_key)
    return players


def compare_players(user, sport, players, season=None):
    """(games per player, one CompareRow per event type, scoring stat first)."""
    matches = _matches(user, sport, season)
    ids = [player.pk for player in players]
    games = dict(
        MatchAppearance.objects.filter(match__in=matches, player_id__in=ids)
        .values_list("player_id")
        .annotate(n=Count("match", distinct=True))
    )
    sums = {
        (player_id, event_type_id): total
        for player_id, event_type_id, total in PlayerStat.objects.filter(
            match__in=matches, player_id__in=ids
        )
        .values_list("player_id", "event_type_id")
        .annotate(total=Sum("value"))
    }
    event_types = list(EventType.objects.filter(sport=sport).order_by("name", "pk"))
    event_types = ordered_event_types(
        event_types, scoring_event_type(sport, event_types)
    )
    game_counts = [games.get(pk, 0) for pk in ids]
    rows = []
    for event_type in event_types:
        totals = [sums.get((pk, event_type.pk), 0) for pk in ids]
        rows.append(
            CompareRow(
                event_type=event_type,
                totals=totals,
                per_game=[per_game(t, g) for t, g in zip(totals, game_counts)],
            )
        )
    return game_counts, rows
