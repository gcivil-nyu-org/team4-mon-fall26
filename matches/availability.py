"""Match availability (RSVP): roster players answer for upcoming matches.

Who answers: a player on the current roster of either team, before the match
starts, while the match is not cancelled and its season is live.

Who sees the answers: the team's own roster and League Admins. Opponents
never see them. "Can't go" shows as a count only, so nobody is singled out.
"""

from dataclasses import dataclass, field

from accounts.roles import LEAGUE_ADMIN_ROLE, has_role
from core.names import display_name
from teams.models import Roster

from .models import MatchAvailability

Status = MatchAvailability.Status


@dataclass
class TeamAvailability:
    team: object
    going: list = field(default_factory=list)
    maybe: list = field(default_factory=list)
    not_going: int = 0
    no_answer: list = field(default_factory=list)

    @property
    def roster_size(self):
        return len(self.going) + len(self.maybe) + self.not_going + len(self.no_answer)


def is_open(match):
    """Players can still answer: upcoming, not cancelled, season live."""
    return match.can_change and not match.has_started


def roster_team(match, user, rosters=None):
    """The match team the user is on now, or None."""
    team_ids = (match.home_team_id, match.away_team_id)
    if rosters is not None:
        return next((r.team for r in rosters if r.player_id == user.pk), None)
    entry = (
        Roster.objects.filter(player=user, team_id__in=team_ids)
        .select_related("team")
        .first()
    )
    return entry.team if entry else None


def availability_context(match, user):
    """What the match page shows about availability, or {} when nothing.

    Three queries: both rosters, the answers, and the League Admin check.
    """
    if not is_open(match):
        return {}
    rosters = list(
        Roster.objects.filter(
            team_id__in=(match.home_team_id, match.away_team_id)
        ).select_related("player", "team__sport")
    )
    my_team = roster_team(match, user, rosters)
    is_admin = user.is_superuser or has_role(user, LEAGUE_ADMIN_ROLE)
    if my_team is None and not is_admin:
        return {}
    answers = {
        a.player_id: a.status for a in MatchAvailability.objects.filter(match=match)
    }
    summaries = []
    for team in (match.home_team, match.away_team):
        if not is_admin and (my_team is None or team.pk != my_team.pk):
            continue
        summary = TeamAvailability(team=team)
        members = sorted(
            (r.player for r in rosters if r.team_id == team.pk),
            key=lambda player: display_name(player).lower(),
        )
        for player in members:
            status = answers.get(player.pk)
            if status == Status.GOING:
                summary.going.append(player)
            elif status == Status.MAYBE:
                summary.maybe.append(player)
            elif status == Status.NOT_GOING:
                summary.not_going += 1
            else:
                summary.no_answer.append(player)
        summaries.append(summary)
    return {
        "availability_team": my_team,
        "my_availability": answers.get(user.pk) if my_team else None,
        "availability_choices": Status.choices,
        "availability_summaries": summaries,
    }
