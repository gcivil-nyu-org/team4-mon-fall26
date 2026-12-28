"""Follow a team to get its results (#372). Teams only, never people."""

from django.http import Http404
from django.shortcuts import get_object_or_404

from matches.schedule import seasons_visible_to

from .models import Roster, Team


def visible_team(user, pk, *, queryset=None):
    """The team if the user may see it, else 404. Draft seasons stay hidden."""
    team = get_object_or_404(Team if queryset is None else queryset, pk=pk)
    if (
        team.season_id is not None
        and not seasons_visible_to(user).filter(pk=team.season_id).exists()
    ):
        raise Http404
    return team


def is_member(user, team):
    """Members already get the team's notices, so they don't follow it."""
    return (
        team.captain_id == user.pk
        or Roster.objects.filter(team=team, player=user).exists()
    )
