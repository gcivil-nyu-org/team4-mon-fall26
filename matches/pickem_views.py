"""Pick'em page and saving a pick (#374)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from teams.season_rules import SeasonState

from .models import Match, Pick
from .pickem import (
    LEADERBOARD_LIMIT,
    PICK_WINDOW,
    allowed_choices,
    can_pick,
    leaderboard,
    open_matches,
)
from .schedule import seasons_visible_to


@login_required
@require_POST
def make_pick(request, pk):
    match = get_object_or_404(
        Match.objects.filter(
            season__in=seasons_visible_to(request.user)
        ).select_related("season", "home_team__sport", "away_team"),
        pk=pk,
    )
    back = reverse("matches:pickem") + f"#pick-{match.pk}"
    if not can_pick(match):
        messages.error(request, "Picks for this match are closed.")
        return redirect(back)
    choice = request.POST.get("choice")
    if choice not in allowed_choices(match):
        messages.error(request, "Choose a valid pick for this match.")
        return redirect(back)
    Pick.objects.update_or_create(
        match=match, user=request.user, defaults={"choice": choice}
    )
    picked = {
        Pick.Choice.HOME: match.home_team.name,
        Pick.Choice.AWAY: match.away_team.name,
        Pick.Choice.DRAW: "a draw",
    }[choice]
    messages.success(request, f"Your pick: {picked}.")
    return redirect(back)


@login_required
def pickem(request):
    """This week's open matches to pick, and a season's leaderboard."""
    user = request.user
    matches = list(open_matches(user))
    mine = dict(
        Pick.objects.filter(match__in=matches, user=user).values_list(
            "match_id", "choice"
        )
    )
    labels = {Pick.Choice.DRAW: "Draw"}
    rows = [
        {
            "match": match,
            "choices": [
                (
                    choice,
                    labels.get(choice)
                    or (
                        match.home_team.name
                        if choice == Pick.Choice.HOME
                        else match.away_team.name
                    ),
                )
                for choice in allowed_choices(match)
            ],
            "mine": mine.get(match.pk),
        }
        for match in matches
    ]
    seasons = list(
        seasons_visible_to(user)
        .exclude(state=SeasonState.DRAFT)
        .order_by(F("start_date").desc(nulls_last=True), "name")
    )
    wanted = request.GET.get("season", "")
    season = next((s for s in seasons if str(s.pk) == wanted), None)
    if season is None and matches:
        season = matches[0].season
    if season is None and seasons:
        season = seasons[0]
    board, my_record = leaderboard(season, user) if season else ([], None)
    return render(
        request,
        "matches/pickem.html",
        {
            "rows": rows,
            "window_days": PICK_WINDOW.days,
            "seasons": seasons,
            "season": season,
            "board": board,
            "my_record": my_record,
            "limit": LEADERBOARD_LIMIT,
            "nav_section": "schedule",
        },
    )
