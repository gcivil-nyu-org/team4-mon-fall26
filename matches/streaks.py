"""Current streaks: team win runs, and player scoring and appearance runs.

Only counted matches in seasons the viewer can see count, newest first. A
streak is the run that is still going, so one result ends it.
"""

from dataclasses import dataclass

from django.db.models import Q

from .models import MatchAppearance, PlayerStat
from .stats import visible_counted_matches

TEAM_WIN_MIN = 2
TEAM_UNBEATEN_MIN = 3
PLAYER_SCORING_MIN = 2
PLAYER_PLAYED_MIN = 3


@dataclass
class Streak:
    icon: str
    text: str


def _run(values, keep):
    """How many values from the start pass keep()."""
    count = 0
    for value in values:
        if not keep(value):
            break
        count += 1
    return count


def team_streaks(team, user):
    """[Streak] for the team page: a win run, else an unbeaten run."""
    results = []
    for home_id, home_score, away_score in (
        visible_counted_matches(user)
        .filter(Q(home_team=team) | Q(away_team=team))
        .order_by("-starts_at", "-pk")
        .values_list("home_team_id", "home_score", "away_score")
    ):
        scored, conceded = (
            (home_score, away_score) if home_id == team.pk else (away_score, home_score)
        )
        results.append("W" if scored > conceded else "D" if scored == conceded else "L")
    wins = _run(results, lambda r: r == "W")
    if wins >= TEAM_WIN_MIN:
        return [Streak("ti-flame", f"Won {wins} in a row")]
    unbeaten = _run(results, lambda r: r != "L")
    if unbeaten >= TEAM_UNBEATEN_MIN:
        return [Streak("ti-shield-check", f"Unbeaten in {unbeaten}")]
    return []


def player_streaks(player, user):
    """[Streak] for the profile: scoring and appearance runs still going."""
    matches = visible_counted_matches(user)
    appearances = list(
        MatchAppearance.objects.filter(player=player, match__in=matches)
        .order_by("-match__starts_at", "-match_id")
        .values_list("match_id", "team_id", "team__name")
    )
    streaks = []
    scored = set(
        PlayerStat.objects.filter(
            player=player, match__in=matches, event_type__is_scoring=True, value__gt=0
        ).values_list("match_id", flat=True)
    )
    scoring = _run(appearances, lambda a: a[0] in scored)
    if scoring >= PLAYER_SCORING_MIN:
        streaks.append(
            Streak("ti-ball-football", f"Scored in {scoring} straight games")
        )
    if appearances:
        _, team_id, team_name = appearances[0]
        team_matches = list(
            matches.filter(Q(home_team_id=team_id) | Q(away_team_id=team_id))
            .order_by("-starts_at", "-pk")
            .values_list("pk", flat=True)
        )
        mine = {a[0] for a in appearances if a[1] == team_id}
        played = _run(team_matches, lambda pk: pk in mine)
        if played >= PLAYER_PLAYED_MIN:
            streaks.append(
                Streak("ti-calendar-check", f"Played {played} straight for {team_name}")
            )
    return streaks
