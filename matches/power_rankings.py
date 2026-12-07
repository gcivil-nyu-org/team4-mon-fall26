"""Power rankings: an Elo rating per team, from the season's results.

Each team starts at START_RATING. After each counted match, in the order
they were played, both teams move by K * (result - expected), where a win is
1, a draw 0.5 and a loss 0, and the expected result comes from the rating
gap. A team with fewer than PROVISIONAL_UNDER games is marked provisional.

Teams belong to one season, so a rating starts again each season. Computed
on the fly: two queries, whatever the number of teams or matches.
"""

from dataclasses import dataclass

from django.db.models import Q

from teams.models import Team

from .standings import counted_matches

START_RATING = 1500
K_FACTOR = 32
PROVISIONAL_UNDER = 5


@dataclass
class TeamRating:
    team: Team
    rating: float = START_RATING
    games: int = 0
    last_change: float = None  # The change from the latest match, or None.
    rank: int = 0

    @property
    def provisional(self):
        return self.games < PROVISIONAL_UNDER

    @property
    def display_rating(self):
        return round(self.rating)

    @property
    def display_change(self):
        return None if self.last_change is None else round(self.last_change)


def expected_score(rating, opponent_rating):
    """The chance-weighted result a team with `rating` should get, 0 to 1."""
    return 1 / (1 + 10 ** ((opponent_rating - rating) / 400))


def apply_result(home, away, home_score, away_score):
    """Update two TeamRatings for one result. Returns the home team's change."""
    if home_score > away_score:
        result = 1.0
    elif home_score < away_score:
        result = 0.0
    else:
        result = 0.5
    change = K_FACTOR * (result - expected_score(home.rating, away.rating))
    home.rating += change
    away.rating -= change
    home.games += 1
    away.games += 1
    home.last_change, away.last_change = change, -change
    return change


def power_rankings(season):
    """Every team of the season as a TeamRating, highest rating first.

    Equal ratings share a rank (1, 1, 3) and list by team name. Only matches
    between two teams of this season count, the same rule as the standings.
    """
    ratings = {
        team.pk: TeamRating(team=team)
        for team in Team.objects.filter(season=season).select_related(
            "division", "sport"
        )
    }
    results = (
        counted_matches()
        .filter(season=season)
        .filter(Q(home_team__season=season) & Q(away_team__season=season))
        .order_by("starts_at", "pk")
        .values_list("home_team_id", "away_team_id", "home_score", "away_score")
    )
    for home_id, away_id, home_score, away_score in results:
        apply_result(ratings[home_id], ratings[away_id], home_score, away_score)

    rows = sorted(ratings.values(), key=lambda row: row.team.name.lower())
    rows.sort(key=lambda row: -row.display_rating)
    previous, rank = None, 0
    for position, row in enumerate(rows, start=1):
        if row.display_rating != previous:
            rank, previous = position, row.display_rating
        row.rank = rank
    return rows
