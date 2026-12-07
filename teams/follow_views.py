"""Follow and unfollow a team (#372)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from .follows import is_member, visible_team
from .models import TeamFollow


@login_required
@require_POST
def toggle_follow(request, pk):
    team = visible_team(request.user, pk)
    if is_member(request.user, team):
        messages.error(request, "You're on this team, so you already get its news.")
        return redirect("teams:detail", pk=team.pk)
    deleted, _ = TeamFollow.objects.filter(team=team, user=request.user).delete()
    if deleted:
        messages.success(request, f"You unfollowed {team.name}.")
    else:
        TeamFollow.objects.get_or_create(team=team, user=request.user)
        messages.success(request, f"You follow {team.name}. You'll get its results.")
    return redirect("teams:detail", pk=team.pk)
