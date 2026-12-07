"""Pickup game pages (#381)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import PickupGameForm
from .models import PickupGame, PickupRSVP
from .rules import can_host, cancel, is_open, join, leave, lineup, status_of


def _games():
    return PickupGame.objects.select_related("sport", "facility")


@login_required
def game_list(request):
    """Upcoming games with spots left and the viewer's place. Three queries."""
    games = list(_games().filter(is_cancelled=False, starts_at__gt=timezone.now()))
    order = {}  # game pk -> user ids in join order
    for game_id, user_id in PickupRSVP.objects.filter(game__in=games).values_list(
        "game_id", "user_id"
    ):
        order.setdefault(game_id, []).append(user_id)
    rows = []
    for game in games:
        ids = order.get(game.pk, [])
        going = min(len(ids), game.capacity)
        status = None
        if request.user.pk in ids:
            status = (
                "going" if ids.index(request.user.pk) < game.capacity else "waitlist"
            )
        rows.append(
            {
                "game": game,
                "going": going,
                "waiting": len(ids) - going,
                "status": status,
            }
        )
    return render(
        request,
        "pickup/game_list.html",
        {"rows": rows, "can_host": can_host(request.user), "nav_section": "schedule"},
    )


@login_required
def game_detail(request, pk):
    game = get_object_or_404(_games().select_related("host"), pk=pk)
    rsvps = list(game.rsvps.select_related("user"))
    return render(
        request,
        "pickup/game_detail.html",
        {
            "game": game,
            "lineup": lineup(game, rsvps),
            "status": status_of(game, request.user, rsvps),
            "is_open": is_open(game),
            "can_host": can_host(request.user),
            "nav_section": "schedule",
        },
    )


def _open_game_or_back(request, pk):
    game = get_object_or_404(PickupGame, pk=pk)
    if not is_open(game):
        messages.error(request, "This game has started or was cancelled.")
        return game, redirect("pickup:detail", pk=game.pk)
    return game, None


@login_required
@require_POST
def join_game(request, pk):
    game, back = _open_game_or_back(request, pk)
    if back:
        return back
    if join(game, request.user) == "going":
        messages.success(request, "You're going.")
    else:
        messages.success(
            request,
            "The game is full, so you're on the waitlist. We'll tell you if a spot opens.",
        )
    return redirect("pickup:detail", pk=game.pk)


@login_required
@require_POST
def leave_game(request, pk):
    game, back = _open_game_or_back(request, pk)
    if back:
        return back
    leave(game, request.user)
    messages.success(request, "You left the game.")
    return redirect("pickup:detail", pk=game.pk)


@login_required
@require_POST
def cancel_game(request, pk):
    if not can_host(request.user):
        raise PermissionDenied("Only League Admins cancel pickup games.")
    game = get_object_or_404(PickupGame, pk=pk)
    cancel(game, request.user)
    messages.success(request, "Game cancelled. Everyone who joined was told.")
    return redirect("pickup:detail", pk=game.pk)


@login_required
def create_game(request):
    if not can_host(request.user):
        raise PermissionDenied("Only League Admins create pickup games.")
    form = PickupGameForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        game = form.save(commit=False)
        game.host = request.user
        game.save()
        messages.success(request, "Pickup game created.")
        return redirect("pickup:detail", pk=game.pk)
    return render(
        request, "pickup/game_form.html", {"form": form, "nav_section": "schedule"}
    )
