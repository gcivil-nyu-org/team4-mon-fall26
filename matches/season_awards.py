"""A season's awards: the top two teams, each stat's leader, iron players.

Computed from the results, so the page reads "so far" until the season
closes. Closed seasons can't change matches, so their awards stay put.
"""

from collections import defaultdict
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db.models import Count

from profiles.models import PlayerProfile
from teams.models import Sport, Team

from .leaderboards import player_leaderboards
from .models import MatchAppearance
from .mvp import season_mvps
from .standings import compute_standings, counted_matches

IRON_MIN_MATCHES = 5


@dataclass
class StatAward:
    sport: Sport
    event_type: object
    rows: list  # LeaderRows sharing the top total.


def season_awards(user, season):
    """Everything the season awards page shows."""
    standings = [row for row in compute_standings(season) if row["played"]]
    sport_ids = (
        [season.sport_id]
        if season.sport_id
        else list(
            Team.objects.filter(season=season)
            .order_by()
            .values_list("sport_id", flat=True)
            .distinct()
        )
    )
    stat_awards = []
    for sport in Sport.objects.filter(pk__in=sport_ids).order_by("name"):
        for board in player_leaderboards(user, sport, season):
            top = [row for row in board.rows if row.rank == 1]
            if top:
                stat_awards.append(StatAward(sport, board.event_type, top))
    return {
        "champion": standings[0] if standings else None,
        "runner_up": standings[1] if len(standings) > 1 else None,
        "stat_awards": stat_awards,
        "iron_players": iron_players(season),
        "season_mvps": season_mvps(season),
    }


def iron_players(season):
    """[(team, [players])] who played every counted match of their team.

    Only teams with at least IRON_MIN_MATCHES counted matches. Players who
    opted out of leaderboards are left out.
    """
    matches = counted_matches().filter(season=season)
    team_games = defaultdict(int)
    for home_id, away_id in matches.values_list("home_team_id", "away_team_id"):
        team_games[home_id] += 1
        team_games[away_id] += 1
    hidden = PlayerProfile.objects.filter(show_on_leaderboards=False).values("user_id")
    played = (
        MatchAppearance.objects.filter(match__in=matches)
        .exclude(player_id__in=hidden)
        .values_list("team_id", "player_id")
        .annotate(n=Count("match", distinct=True))
    )
    winners = defaultdict(list)
    for team_id, player_id, n in played:
        if team_games[team_id] >= IRON_MIN_MATCHES and n == team_games[team_id]:
            winners[team_id].append(player_id)
    if not winners:
        return []
    users = get_user_model().objects.in_bulk(
        {pid for ids in winners.values() for pid in ids}
    )
    teams = Team.objects.select_related("sport").in_bulk(list(winners))
    result = [
        (
            teams[team_id],
            sorted(
                (users[pid] for pid in ids),
                key=lambda u: (u.get_full_name().lower() or "~", u.pk),
            ),
        )
        for team_id, ids in winners.items()
    ]
    result.sort(key=lambda item: item[0].name.lower())
    return result
