"""Player leaderboards: players ranked by one stat of one sport (#311).

Only counted matches (the standings rule) in seasons the viewer can see count.
Players who untick "Show me on leaderboards" on their profile are left out.
Building the boards takes a fixed number of queries, whatever the number of
players, matches or event types.
"""

from dataclasses import dataclass, field

from django.contrib.auth import get_user_model
from django.db.models import Max, Q

from profiles.models import PlayerProfile
from teams.event_types import scoring_event_type
from teams.models import EventType, Sport, Team

from .models import MatchAppearance
from .schedule import seasons_visible_to
from .standings import counted_matches, ranked
from .stats import (
    _name_key,
    ordered_event_types,
    per_game,
    stat_totals_by,
    visible_counted_matches,
)

LEADERBOARD_LIMIT = 25
# Fewer games than this and one big game would top the per-game column.
MIN_GAMES_FOR_PER_GAME = 3


@dataclass
class LeaderRow:
    rank: int
    player: object
    team: object  # The team of the player's latest counted match, or None.
    games: int
    total: int
    per_game: object  # A float, or None under MIN_GAMES_FOR_PER_GAME games.


@dataclass
class StatBoard:
    event_type: EventType
    rows: list = field(default_factory=list)


def leaderboard_sports():
    """Sports that have at least one event type, by name."""
    return Sport.objects.filter(event_types__isnull=False).distinct().order_by("name")


def leaderboard_seasons(user, sport):
    """Visible seasons with a counted match of the sport, newest first."""
    played = counted_matches().filter(home_team__sport=sport).values("season")
    return (
        seasons_visible_to(user)
        .filter(pk__in=played)
        .order_by("-start_date", "name", "pk")
    )


def leaderboard_event_types(sport):
    types = list(EventType.objects.filter(sport=sport).order_by("name", "pk"))
    return ordered_event_types(types, scoring_event_type(sport, types))


def leaderboard_matches(user, sport, season):
    matches = visible_counted_matches(user).filter(home_team__sport=sport)
    return matches.filter(season=season) if season is not None else matches


def public_players():
    """Only explicit opt-outs are hidden. Players without profiles are visible."""
    hidden = PlayerProfile.objects.filter(show_on_leaderboards=False).values("user_id")
    return ~Q(player_id__in=hidden)


def _latest_teams(appearances):
    latest = {}
    for player_id, team_id, _ in (
        appearances.values_list("player_id", "team_id")
        .annotate(last=Max("match__starts_at"))
        .order_by("player_id", "last", "team_id")
    ):
        latest[player_id] = team_id
    teams = Team.objects.select_related("sport", "division").in_bulk(
        set(latest.values())
    )
    return {player: teams.get(team) for player, team in latest.items()}


def player_leaderboards(user, sport, season=None, limit=LEADERBOARD_LIMIT):
    """Rank by total, per-game average and name for each stat, scoring stat first."""
    event_types = leaderboard_event_types(sport)
    if not event_types:
        return []
    matches = leaderboard_matches(user, sport, season)
    eligible = public_players() & Q(match__in=matches)
    games, totals = stat_totals_by("player_id", eligible)
    boards = {event.pk: StatBoard(event) for event in event_types}
    ids = {pk for (pk, event), total in totals.items() if total and event in boards}
    players = get_user_model().objects.in_bulk(ids)
    teams = _latest_teams(MatchAppearance.objects.filter(eligible, player_id__in=ids))
    for (pk, event), total in totals.items():
        if not total or event not in boards or pk not in players:
            continue
        count = games.get(pk, 0)
        boards[event].rows.append(
            LeaderRow(
                rank=0,
                player=players[pk],
                team=teams.get(pk),
                games=count,
                total=total,
                per_game=(
                    per_game(total, count) if count >= MIN_GAMES_FOR_PER_GAME else None
                ),
            )
        )
    for board in boards.values():
        board.rows = ranked(
            board.rows,
            score=lambda row: (row.total, row.per_game or 0),
            name=lambda row: _name_key(row.player),
        )[:limit]
    return list(boards.values())


def default_sport(user, sports):
    """The sport to show first.

    The sport of the viewer's newest team, else the sport of the latest
    counted match the viewer can see, else the first sport listed.
    """
    sport_ids = [sport.pk for sport in sports]
    pick = (
        Team.objects.filter(roster__player=user, sport_id__in=sport_ids)
        .order_by("-pk")
        .values_list("sport_id", flat=True)
        .first()
    ) or (
        visible_counted_matches(user)
        .filter(home_team__sport_id__in=sport_ids)
        .order_by("-starts_at", "-pk")
        .values_list("home_team__sport_id", flat=True)
        .first()
    )
    for sport in sports:
        if sport.pk == pick:
            return sport
    return sports[0] if sports else None


def season_for(seasons, season_id):
    """The season with this id among `seasons`, or None."""
    if not str(season_id).isdecimal():
        return None
    return next((s for s in seasons if s.pk == int(season_id)), None)


def sport_of_season(user, season_id, sports):
    """The sport a season-only link should open, or None to use the default.

    A season that names a sport opens on it when the viewer can see the
    season. A season for any sport opens on the viewer's sport when it has a
    counted match of that sport, otherwise on the sport of its latest counted
    match.
    """
    if not str(season_id).isdecimal():
        return None
    season = seasons_visible_to(user).filter(pk=season_id).first()
    if season is None:
        return None
    if season.sport_id is not None:
        return season.sport_id
    sport_ids = [sport.pk for sport in sports]
    matches = visible_counted_matches(user).filter(
        season=season, home_team__sport_id__in=sport_ids
    )
    preferred = default_sport(user, sports)
    if preferred is not None and matches.filter(home_team__sport=preferred).exists():
        return preferred.pk
    return (
        matches.order_by("-starts_at", "-pk")
        .values_list("home_team__sport_id", flat=True)
        .first()
    )
