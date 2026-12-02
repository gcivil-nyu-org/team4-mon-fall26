"""Match recaps: one line per result, written from the stored score.

"Violets beat Bobcats 3–1 · Top scorer Alex Lee (2 goals)". Only counted
matches in seasons the viewer can see. The top scorers of a whole page of
matches load in one query.
"""

from dataclasses import dataclass, field

from .models import PlayerStat
from .stats import visible_counted_matches

PANEL_LIMIT = 5
PAGE_SIZE = 20


@dataclass
class Recap:
    match: object
    top_scorers: list = field(default_factory=list)  # [(player, value)]
    stat_name: str = ""

    @property
    def headline(self):
        m = self.match
        if m.home_score == m.away_score:
            return f"{m.home_team.name} drew with {m.away_team.name} {m.home_score}–{m.away_score}"
        if m.home_score > m.away_score:
            winner, loser, high, low = (
                m.home_team,
                m.away_team,
                m.home_score,
                m.away_score,
            )
        else:
            winner, loser, high, low = (
                m.away_team,
                m.home_team,
                m.away_score,
                m.home_score,
            )
        return f"{winner.name} beat {loser.name} {high}–{low}"


def recent_results(user):
    """Counted matches the user can see, newest first."""
    return (
        visible_counted_matches(user)
        .select_related("season", "home_team__sport", "away_team__sport")
        .order_by("-starts_at", "-pk")
    )


def recaps_for(matches):
    """A Recap per match, with each match's top scorers on its scoring stat."""
    matches = list(matches)
    best = {}
    for stat in (
        PlayerStat.objects.filter(
            match__in=[m.pk for m in matches],
            event_type__is_scoring=True,
            value__gt=0,
        )
        .select_related("player", "event_type")
        .order_by("match_id", "-value", "player__last_name", "player__first_name", "pk")
    ):
        top = best.setdefault(stat.match_id, [stat.value, stat.event_type.name, []])
        if stat.value == top[0]:
            top[2].append((stat.player, stat.value))
    return [
        Recap(
            match=m,
            top_scorers=best.get(m.pk, [0, "", []])[2],
            stat_name=best.get(m.pk, [0, "", []])[1],
        )
        for m in matches
    ]
