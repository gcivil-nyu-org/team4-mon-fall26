"""The Player leaders (#311) and Records pages. The queries live in
leaderboards.py and records.py."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .compare import comparable_players, compare_players
from .leaderboards import (
    LEADERBOARD_LIMIT,
    MIN_GAMES_FOR_PER_GAME,
    default_sport,
    leaderboard_seasons,
    leaderboard_sports,
    player_leaderboards,
    season_for,
    sport_of_season,
)
from .records import RECORDS_LIMIT, stat_records

ALL_SEASONS = "all"


def stat_filters(request, *, comparing=False):
    """Comparison defaults to all seasons. Leaderboards use the newest season."""
    user = request.user
    sports = list(leaderboard_sports())
    sport_id = request.GET.get("sport", "")
    season_id = request.GET.get("season", "")
    if not comparing and not sport_id.isdecimal():
        # A link from a season's standings passes only the season.
        sport_id = str(sport_of_season(user, season_id, sports) or "")
    sport = next((s for s in sports if str(s.pk) == sport_id), None)
    sport = sport or default_sport(user, sports)

    seasons, season = [], None
    if sport is not None:
        seasons = list(leaderboard_seasons(user, sport))
        season = season_for(seasons, season_id)
        if not comparing and season_id != ALL_SEASONS and season is None and seasons:
            season = seasons[0]
    return {
        "sports": sports,
        "sport": sport,
        "seasons": seasons,
        "season": season,
        "all_seasons": ALL_SEASONS,
    }


def _board_page(request, template, build_boards, limit, **extra):
    context = stat_filters(request)
    sport, season = context["sport"], context["season"]
    boards, query = [], ""
    if sport is not None:
        boards = build_boards(request.user, sport, season)
        query = f"?sport={sport.pk}&season={season.pk if season else ALL_SEASONS}"
    return render(
        request,
        template,
        {
            **context,
            **extra,
            "boards": boards,
            "limit": limit,
            "other_page_query": query,
            "nav_section": "schedule",
        },
    )


@login_required
def player_leaders(request):
    return _board_page(
        request,
        "matches/player_leaders.html",
        player_leaderboards,
        LEADERBOARD_LIMIT,
        min_games=MIN_GAMES_FOR_PER_GAME,
    )


@login_required
def records(request):
    return _board_page(request, "matches/records.html", stat_records, RECORDS_LIMIT)


@login_required
def compare(request):
    """Two players of one sport side by side. GET: sport, season, a, b."""
    user = request.user
    filters = stat_filters(request, comparing=True)
    sport, season = filters["sport"], filters["season"]
    players, chosen, games, rows = [], [], [], []
    if sport is not None:
        players = comparable_players(user, sport, season)
        by_id = {str(player.pk): player for player in players}
        chosen = [by_id.get(request.GET.get(key, "")) for key in ("a", "b")]
        if all(chosen) and chosen[0] != chosen[1]:
            games, rows = compare_players(user, sport, chosen, season)
    return render(
        request,
        "matches/compare.html",
        {
            **filters,
            "players": players,
            "chosen": chosen,
            "games": games,
            "rows": rows,
            "nav_section": "schedule",
        },
    )
