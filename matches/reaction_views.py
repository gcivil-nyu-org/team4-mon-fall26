from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import Match, MatchReaction
from .schedule import seasons_visible_to


@login_required
@require_POST
def toggle_reaction(request, pk):
    """Add or remove the signed-in viewer's reaction to a visible final match."""
    match = get_object_or_404(
        Match.objects.filter(season__in=seasons_visible_to(request.user)), pk=pk
    )
    if not match.has_result or match.is_cancelled:
        raise Http404
    kind = request.POST.get("kind", "")
    if kind not in MatchReaction.Kind.values:
        return HttpResponseBadRequest("Choose a valid reaction.")
    reaction, created = MatchReaction.objects.get_or_create(
        match=match, user=request.user, kind=kind
    )
    if not created:
        reaction.delete()
    return redirect(reverse("matches:detail", args=[match.pk]) + "#reactions")
