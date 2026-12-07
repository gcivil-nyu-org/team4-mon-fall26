"""Which badges each player has earned, computed from stored results.

Only counted matches (scheduled, both scores set) in seasons players can see
count. Season badges need the season to be closed, except the captain's
armband. Everything loads in a fixed number of queries plus one standings
query set per closed season.
"""

from collections import defaultdict
from dataclasses import dataclass

from matches.models import MatchAppearance, MatchPeriodScore, PlayerStat
from matches.standings import compute_standings, counted_matches
from teams.models import Roster, Season
from teams.season_rules import SeasonState

from .catalog import BY_CODE, CAREER, MATCH

HAT_TRICK = 3
STREAK = 10
SPORTS_FOR_MULTI = 3
TERMS_FOR_VETERAN = 3
MIN_SEASON_MATCHES = 5


@dataclass(frozen=True)
class Grant:
    code: str
    player_id: int
    match_id: object  # Set for match badges.
    season_id: object  # Set for season badges.
    team_id: object
    earned_on: object  # A date.

    @property
    def key(self):
        return (self.code, self.player_id, self.match_id, self.season_id)


@dataclass
class _Match:
    pk: int
    season_id: int
    home_id: int
    away_id: int
    home_score: int
    away_score: int
    starts_at: object
    sport_id: int
    period_count: int

    @property
    def day(self):
        return self.starts_at.date()

    def score_for(self, team_id):
        """(for, against) from this team's side."""
        if team_id == self.home_id:
            return self.home_score, self.away_score
        return self.away_score, self.home_score

    def won(self, team_id):
        scored, conceded = self.score_for(team_id)
        return scored > conceded


def _grant(code, player_id, match=None, season_id=None, team_id=None, day=None):
    scope = BY_CODE[code].scope
    return Grant(
        code=code,
        player_id=player_id,
        match_id=match.pk if scope == MATCH else None,
        season_id=season_id if scope not in (MATCH, CAREER) else None,
        team_id=team_id,
        earned_on=day or match.day,
    )


def _load():
    seasons = {
        s.pk: s for s in Season.objects.visible_to_players().only("pk", "state", "term")
    }
    matches = {
        row[0]: _Match(*row)
        for row in counted_matches()
        .filter(season_id__in=seasons)
        .order_by("starts_at", "pk")
        .values_list(
            "pk",
            "season_id",
            "home_team_id",
            "away_team_id",
            "home_score",
            "away_score",
            "starts_at",
            "home_team__sport_id",
            "home_team__sport__period_count",
        )
    }
    appearances = list(
        MatchAppearance.objects.filter(match_id__in=matches).values_list(
            "match_id", "player_id", "team_id"
        )
    )
    goals = list(
        PlayerStat.objects.filter(
            match_id__in=matches, event_type__is_scoring=True, value__gt=0
        ).values_list("match_id", "player_id", "team_id", "value", "event_type__name")
    )
    periods = defaultdict(list)
    for match_id, period, home, away in MatchPeriodScore.objects.filter(
        match_id__in=matches
    ).values_list("match_id", "period", "home_points", "away_points"):
        periods[match_id].append((period, home, away))
    captains = list(
        Roster.objects.filter(
            role=Roster.Role.CAPTAIN, team__season_id__in=seasons
        ).values_list("player_id", "team_id", "team__season_id")
    )
    return seasons, matches, appearances, goals, periods, captains


def _trailed_before_last_period(match, team_id, rows):
    """Whether the team was behind after the second-to-last regular period."""
    last = match.period_count
    if not last or last < 2:
        return False
    regular = {period: (h, a) for period, h, a in rows if period <= last}
    if any(period not in regular for period in range(1, last)):
        return False
    home = sum(regular[p][0] for p in range(1, last))
    away = sum(regular[p][1] for p in range(1, last))
    mine, theirs = (home, away) if team_id == match.home_id else (away, home)
    return mine < theirs


def compute_grants():
    """Every badge every player has earned, as a set of Grants."""
    seasons, matches, appearances, goals, periods, captains = _load()
    grants = set()
    by_player = defaultdict(list)  # player -> [(match, team)] in match order
    by_team = defaultdict(list)  # team -> [match] in match order
    played = defaultdict(set)  # match -> {(player, team)}
    for match_id, player_id, team_id in appearances:
        played[match_id].add((player_id, team_id))
    for match in matches.values():
        for player_id, team_id in sorted(played[match.pk]):
            by_player[player_id].append((match, team_id))
        by_team[match.home_id].append(match)
        by_team[match.away_id].append(match)

    # Match badges.
    first_score = {}
    for match_id, player_id, team_id, value, name in goals:
        match = matches[match_id]
        if "goal" in name.lower() and value >= HAT_TRICK:
            grants.add(_grant("hat-trick", player_id, match, team_id=team_id))
        best = first_score.get(player_id)
        if best is None or (match.starts_at, match.pk) < (
            best[0].starts_at,
            best[0].pk,
        ):
            first_score[player_id] = (match, team_id)
    for player_id, (match, team_id) in first_score.items():
        grants.add(_grant("first-score", player_id, match, team_id=team_id))
    for match in matches.values():
        rows = periods.get(match.pk, [])
        overtime = bool(match.period_count) and any(
            period > match.period_count for period, _, _ in rows
        )
        for player_id, team_id in played[match.pk]:
            if not match.won(team_id):
                continue
            if match.score_for(team_id)[1] == 0:
                grants.add(_grant("clean-sheet", player_id, match, team_id=team_id))
            if overtime:
                grants.add(_grant("overtime-hero", player_id, match, team_id=team_id))
            if _trailed_before_last_period(match, team_id, rows):
                grants.add(_grant("comeback", player_id, match, team_id=team_id))

    # Career badges: earned on the match that reached the mark.
    for player_id, games in by_player.items():
        sports, terms = set(), set()
        for match, team_id in games:
            sports.add(match.sport_id)
            if len(sports) == SPORTS_FOR_MULTI:
                grants.add(_grant("multi-sport", player_id, match, team_id=team_id))
            term = seasons[match.season_id].term
            if term:
                terms.add(term)
                if len(terms) == TERMS_FOR_VETERAN:
                    grants.add(_grant("veteran", player_id, match, team_id=team_id))
    for team_id, team_matches in by_team.items():
        streaks = defaultdict(int)
        for match in team_matches:
            present = {p for p, t in played[match.pk] if t == team_id}
            for player_id in list(streaks):
                if player_id not in present:
                    streaks[player_id] = 0
            for player_id in present:
                streaks[player_id] += 1
                if streaks[player_id] == STREAK:
                    grants.add(
                        _grant("ever-present", player_id, match, team_id=team_id)
                    )

    # Season badges.
    for player_id, team_id, season_id in captains:
        team_matches = by_team.get(team_id, [])
        if len(team_matches) >= MIN_SEASON_MATCHES:
            grants.add(
                _grant(
                    "captains-armband",
                    player_id,
                    season_id=season_id,
                    team_id=team_id,
                    day=team_matches[MIN_SEASON_MATCHES - 1].day,
                )
            )
    for season in seasons.values():
        if season.state != SeasonState.CLOSED:
            continue
        rows = compute_standings(season)
        for position, row in enumerate(rows):
            team_id = row["team"].pk
            team_matches = [
                m for m in by_team.get(team_id, []) if m.season_id == season.pk
            ]
            if not team_matches:
                continue
            last_day = team_matches[-1].day
            players = {p for m in team_matches for p, t in played[m.pk] if t == team_id}
            enough = len(team_matches) >= MIN_SEASON_MATCHES
            awards = []
            if position == 0:
                awards.append("champion")
            if enough and row["lost"] == 0:
                awards.append("unbeaten")
            for code in awards:
                for player_id in players:
                    grants.add(
                        _grant(
                            code,
                            player_id,
                            season_id=season.pk,
                            team_id=team_id,
                            day=last_day,
                        )
                    )
            if enough:
                for player_id in players:
                    if all((player_id, team_id) in played[m.pk] for m in team_matches):
                        grants.add(
                            _grant(
                                "iron-player",
                                player_id,
                                season_id=season.pk,
                                team_id=team_id,
                                day=last_day,
                            )
                        )
    return grants
