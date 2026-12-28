"""Player comparison: two players' stats in one sport, side by side.

The leaderboard rules apply: counted matches in seasons the viewer can see,
and players who opted out of leaderboards can't be picked.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model

from teams.models import EventType

from .leaderboards import leaderboard_event_types, leaderboard_matches, public_players
from .models import MatchAppearance
from .stats import _name_key, per_game, stat_totals_by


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


def comparable_players(user, sport, season=None):
    """Players who appeared in the sport's matches and allow leaderboards."""
    matches = leaderboard_matches(user, sport, season)
    ids = MatchAppearance.objects.filter(public_players(), match__in=matches).values(
        "player_id"
    )
    return sorted(get_user_model().objects.filter(pk__in=ids), key=_name_key)


def compare_players(user, sport, players, season=None):
    """(games per player, one CompareRow per event type, scoring stat first)."""
    matches = leaderboard_matches(user, sport, season)
    ids = [player.pk for player in players]
    games, sums = stat_totals_by("player_id", match__in=matches, player_id__in=ids)
    game_counts = [games.get(pk, 0) for pk in ids]
    rows = []
    for event_type in leaderboard_event_types(sport):
        totals = [sums.get((pk, event_type.pk), 0) for pk in ids]
        rows.append(
            CompareRow(
                event_type=event_type,
                totals=totals,
                per_game=[per_game(t, g) for t, g in zip(totals, game_counts)],
            )
        )
    return game_counts, rows
