from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from matches.models import Match
from matches.schedule import seasons_visible_to

from .forms import TeamRatingForm
from .models import SportsmanshipRating
from .rules import can_rate


@login_required
def rate_match(request, match_pk):
    """Rate both teams' sportsmanship. A blank rating removes it."""
    match = get_object_or_404(
        Match.objects.filter(
            season__in=seasons_visible_to(request.user)
        ).select_related("season", "home_team__sport", "away_team__sport"),
        pk=match_pk,
    )
    if not can_rate(request.user, match):
        raise PermissionDenied("Only the match's scorekeeper or a League Admin rates.")
    teams = [match.home_team, match.away_team]
    stored = {r.team_id: r for r in SportsmanshipRating.objects.filter(match=match)}
    forms = [
        TeamRatingForm(
            request.POST or None,
            prefix=f"team{team.pk}",
            team=team,
            initial={
                "rating": stored[team.pk].rating if team.pk in stored else None,
                "note": stored[team.pk].note if team.pk in stored else "",
            },
        )
        for team in teams
    ]
    if request.method == "POST" and all(form.is_valid() for form in forms):
        for form in forms:
            rating = form.cleaned_data["rating"]
            if rating is None:
                SportsmanshipRating.objects.filter(match=match, team=form.team).delete()
                continue
            SportsmanshipRating.objects.update_or_create(
                match=match,
                team=form.team,
                defaults={
                    "rating": rating,
                    "note": form.cleaned_data["note"],
                    "rated_by": request.user,
                },
            )
        messages.success(request, "Sportsmanship saved.")
        return redirect("matches:detail", pk=match.pk)
    return render(
        request,
        "sportsmanship/rate_match.html",
        {"match": match, "forms": forms, "nav_section": "schedule"},
    )
