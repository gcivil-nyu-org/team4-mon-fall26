"""Save a player's Match MVP vote (#368)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.names import display_name

from .models import Match, MatchAppearance, MVPVote
from .mvp import can_vote_on, valid_nominee
from .schedule import seasons_visible_to


@login_required
@require_POST
def vote_mvp(request, pk):
    match = get_object_or_404(
        Match.objects.filter(season__in=seasons_visible_to(request.user)), pk=pk
    )
    back = reverse("matches:detail", args=[match.pk]) + "#mvp"
    if not MatchAppearance.objects.filter(match=match, player=request.user).exists():
        raise PermissionDenied("Only players who played in this match can vote.")
    if not can_vote_on(match):
        messages.error(request, "MVP voting is closed for this match.")
        return redirect(back)
    try:
        nominee_id = int(request.POST.get("nominee", ""))
    except ValueError:
        nominee_id = None
    nominee = (
        valid_nominee(match, request.user, nominee_id)
        if nominee_id is not None
        else None
    )
    if nominee is None:
        messages.error(request, "Choose a player from the other team.")
        return redirect(back)
    MVPVote.objects.update_or_create(
        match=match, voter=request.user, defaults={"nominee": nominee}
    )
    messages.success(request, f"Your MVP vote: {display_name(nominee)}.")
    return redirect(back)
