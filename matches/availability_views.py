"""Save a roster player's availability for an upcoming match."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from .availability import Status, is_open, roster_team
from .models import Match, MatchAvailability
from .schedule import seasons_visible_to


@login_required
@require_POST
def set_availability(request, pk):
    match = get_object_or_404(
        Match.objects.filter(
            season__in=seasons_visible_to(request.user)
        ).select_related("season"),
        pk=pk,
    )
    back = reverse("matches:detail", args=[match.pk]) + "#availability"
    team = roster_team(match, request.user)
    if team is None:
        raise PermissionDenied("Only players on either roster can answer.")
    if not is_open(match):
        messages.error(request, "Answers close when the match starts.")
        return redirect(back)
    status = request.POST.get("status")
    if status not in Status.values:
        messages.error(request, "Choose Going, Maybe or Can't go.")
        return redirect(back)
    MatchAvailability.objects.update_or_create(
        match=match,
        player=request.user,
        defaults={"team": team, "status": status},
    )
    messages.success(request, f"Saved: {Status(status).label}.")
    return redirect(back)
