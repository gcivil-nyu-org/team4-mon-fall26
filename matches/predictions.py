"""Match predictions: each team's chance from its power-ranking rating (#370).

The number is the Elo expected result (see power_rankings.expected_score), so
a draw counts as half a win, the same rule the ratings use.

Shown only before an upcoming match, never on team pages, so a low team isn't
reminded of its odds everywhere. With no counted game for either team the
ratings are both the start value and a 50-50 call says nothing, so there is
no prediction. Under PROVISIONAL_UNDER games it is marked provisional.
"""

from dataclasses import dataclass

from .power_rankings import TeamRating, expected_score, power_rankings


@dataclass
class Prediction:
    home: TeamRating
    away: TeamRating
    home_pct: int
    away_pct: int

    @property
    def favourite(self):
        """The favoured team, or None for an even call."""
        if self.home_pct == self.away_pct:
            return None
        return self.home.team if self.home_pct > self.away_pct else self.away.team

    @property
    def provisional(self):
        return self.home.provisional or self.away.provisional


def is_upcoming(match):
    return not match.has_result and not match.is_cancelled and not match.has_started


def predict(match):
    """The Prediction for an upcoming match, or None. Two queries."""
    if not is_upcoming(match):
        return None
    ratings = {row.team.pk: row for row in power_rankings(match.season)}
    home = ratings.get(match.home_team_id)
    away = ratings.get(match.away_team_id)
    if home is None or away is None or not home.games or not away.games:
        return None
    home_pct = round(100 * expected_score(home.rating, away.rating))
    return Prediction(home, away, home_pct, 100 - home_pct)
