"""League Admin pages for sports, seasons, divisions and player placement."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.views.decorators.http import require_POST

from accounts.role_admin import league_admin_count, listable_users
from accounts.roles import SCOREKEEPER_ROLE, require_league_admin
from facilities.models import Facility
from matches.models import Match

from .default_seasons import created_seasons_message, ensure_default_seasons
from .forms import DivisionCreateForm, EventTypeForm, SeasonForm, SportForm
from .models import (
    Division,
    EventType,
    FreeAgentRequest,
    Roster,
    Season,
    Sport,
    Team,
    on_season_roster,
)
from .season_rules import (
    ALLOWED_TRANSITIONS,
    SeasonAction,
    SeasonState,
    division_matches,
)

# Button labels for each allowed state change on the League Admin seasons page.
TRANSITION_LABELS = {
    (SeasonState.DRAFT, SeasonState.OPEN): "Open registration",
    (SeasonState.OPEN, SeasonState.DRAFT): "Move back to draft",
    (SeasonState.OPEN, SeasonState.ACTIVE): "Start season",
    (SeasonState.ACTIVE, SeasonState.CLOSED): "Close season",
}


def _render_setup(request, template, **context):
    return render(
        request, f"teams/{template}.html", {"nav_section": "league_setup", **context}
    )


@login_required
def manage_free_agents(request):
    require_league_admin(request.user)
    seasons = Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS).annotate(
        request_count=Count("free_agent_requests")
    )
    return _render_setup(request, "manage_free_agents", seasons=seasons)


@login_required
def league_setup(request):
    """League Admin hub linking to every E2 configuration page."""
    require_league_admin(request.user)
    counts = {
        "seasons": Season.objects.count(),
        "sports": Sport.objects.count(),
        "event_types": EventType.objects.count(),
        "divisions": Division.objects.count(),
        "waiting_requests": FreeAgentRequest.objects.filter(
            season__in=Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS)
        ).count(),
        "upcoming_matches": Match.objects.scheduled()
        .filter(
            starts_at__gte=timezone.now(),
            season__in=Season.objects.allowing(SeasonAction.SCHEDULE_MATCH),
        )
        .count(),
        "facilities": Facility.objects.count(),
        "league_admins": league_admin_count(),
        "scorekeepers": listable_users()
        .filter(groups__name=SCOREKEEPER_ROLE)
        .distinct()
        .count(),
    }
    return _render_setup(request, "league_setup", counts=counts)


@login_required
def manage_divisions(request):
    require_league_admin(request.user)
    seasons = Season.objects.order_by("-start_date", "name")
    return _render_setup(request, "manage_divisions", seasons=seasons)


@login_required
def manage_season_free_agents(request, season_pk):
    require_league_admin(request.user)
    season = get_object_or_404(
        Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS), pk=season_pk
    )
    free_agents = (
        FreeAgentRequest.objects.filter(season=season)
        .exclude(on_season_roster())
        .select_related("player", "division", "sport")
        .order_by("requested_at", "pk")
    )
    teams = list(
        Team.objects.filter(season=season)
        .annotate(roster_count=Count("roster"))
        .select_related("division", "sport", "season")
        .order_by("pk")
    )
    available_spots = sum(
        max(0, team.max_roster_size - team.roster_count) for team in teams
    )
    return _render_setup(
        request,
        "manage_free_agents",
        season=season,
        free_agents=free_agents,
        teams=teams,
        available_spots=available_spots,
    )


@login_required
def manage_season_divisions(request, season_pk):
    require_league_admin(request.user)
    season = get_object_or_404(Season, pk=season_pk)
    form = DivisionCreateForm(request.POST or None, season=season)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                division = form.save()
        except IntegrityError:
            form.add_error(
                "name", "A division with this name already exists in this season."
            )
        else:
            messages.success(request, f"Added {division.name} to {season.name}.")
            return redirect("teams:manage_season_divisions", season_pk=season.pk)
    divisions = Division.objects.filter(season=season).order_by("name", "pk")
    return _render_setup(
        request, "manage_divisions", season=season, form=form, divisions=divisions
    )


@transaction.atomic
def _place_free_agents(season_pk):
    season = get_object_or_404(
        Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS).select_for_update(),
        pk=season_pk,
    )
    free_agents = list(
        FreeAgentRequest.objects.filter(season=season)
        .select_for_update(of=("self",))
        .annotate(already_placed=on_season_roster())
        .select_related("player")
        .order_by("requested_at", "pk")
    )
    teams = list(
        Team.objects.filter(season=season)
        .select_for_update(of=("self",))
        .select_related("season")
        .order_by("pk")
    )
    # Aggregate separately because PostgreSQL cannot lock grouped rows.
    roster_counts = dict(
        Team.objects.filter(season=season)
        .values_list("pk")
        .annotate(size=Count("roster"))
    )

    matched = remaining = 0
    for free_agent in free_agents:
        if free_agent.already_placed:
            free_agent.delete()
            continue

        available = (
            team
            for team in teams
            if team.sport_id == free_agent.sport_id
            and division_matches(team.division_id, free_agent.division_id)
            and roster_counts[team.pk] < team.max_roster_size
        )
        # In a tie, min keeps the first team in primary key order.
        team = min(available, key=lambda team: roster_counts[team.pk], default=None)
        if team is None:
            remaining += 1
            continue
        Roster.objects.create(team=team, player=free_agent.player)
        free_agent.delete()
        roster_counts[team.pk] += 1
        matched += 1

    return season, matched, remaining


@login_required
@require_POST
def match_free_agents(request, season_pk):
    require_league_admin(request.user)
    season, matched, remaining = _place_free_agents(season_pk)
    if remaining:
        messages.info(
            request,
            f"Placed {matched} player(s). {remaining} remain in the pool because "
            "no eligible team with an open spot matched their sport and division.",
        )
    else:
        messages.success(request, f"Placed {matched} player(s) in {season.name}.")
    return redirect("teams:manage_season_free_agents", season_pk=season.pk)


@login_required
def manage_sports(request):
    """Display and manage sports for League Admins."""
    require_league_admin(request.user)

    form = SportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            sport = form.save()
            seasons = ensure_default_seasons(sport)
        messages.success(request, created_seasons_message(seasons))
        return redirect("teams:manage_sports")

    sports = Sport.objects.annotate(event_type_count=Count("event_types")).order_by(
        "name"
    )

    return _render_setup(request, "manage_sports", form=form, sports=sports)


@login_required
def edit_sport(request, pk):
    """League Admins change a sport's name and its periods."""
    require_league_admin(request.user)
    sport = get_object_or_404(Sport, pk=pk)
    form = SportForm(request.POST or None, instance=sport)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Saved {sport}.")
        return redirect("teams:manage_sports")
    return _render_setup(request, "edit_sport", form=form, sport=sport)


@login_required
def manage_event_types(request):
    """Display and manage event types for League Admins."""
    require_league_admin(request.user)

    form = EventTypeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event type added successfully.")
        return redirect("teams:manage_event_types")

    event_types = EventType.objects.select_related("sport").order_by(
        "sport__name", "name"
    )

    return _render_setup(
        request,
        "manage_event_types",
        form=form,
        has_sports=Sport.objects.exists(),
        event_types=event_types,
    )


@login_required
@require_POST
def set_scoring_event_type(request, pk):
    """League Admins mark (scoring=on) or clear the sport's scoring stat."""
    require_league_admin(request.user)
    event_type = get_object_or_404(EventType.objects.select_related("sport"), pk=pk)
    sport = event_type.sport
    mark = request.POST.get("scoring") == "on"
    with transaction.atomic():
        # Lock the sport's types, so two admins can't mark two at once.
        list(EventType.objects.select_for_update().filter(sport=sport))
        EventType.objects.filter(sport=sport, is_scoring=True).exclude(
            pk=event_type.pk
        ).update(is_scoring=False)
        event_type.is_scoring = mark
        event_type.save(update_fields=["is_scoring"])
    if mark:
        text = f"{event_type.name} is now the scoring stat for {sport.name}."
    else:
        text = f"{sport.name} has no scoring stat."
    messages.success(request, text)
    return redirect("teams:manage_event_types")


def _season_transitions(season):
    return [
        {"state": target, "label": TRANSITION_LABELS[(season.state, target)]}
        for target in SeasonState.values
        if target in ALLOWED_TRANSITIONS.get(season.state, ())
    ]


def _season_hints(season):
    """What advance_season_states does next to this season, for the seasons list."""
    if not season.auto_state:
        return []
    hints = []
    registers = season.state in (SeasonState.DRAFT, SeasonState.OPEN)
    if registers and season.registration_closes_on:
        closes = date_format(season.registration_closes_on, "M j, Y")
        hints.append(f"Registration closes {closes}")
    # An open season with no registration date never becomes active, so it
    # never closes by date either.
    if season.end_date and (
        season.state == SeasonState.ACTIVE
        or (registers and season.registration_closes_on)
    ):
        ends = date_format(season.end_date, "M j, Y")
        hints.append(f"Closes automatically after {ends}")
    return hints


@login_required
def manage_seasons(request):
    require_league_admin(request.user)
    seasons = (
        Season.objects.select_related("sport")
        .annotate(team_count=Count("teams"))
        .order_by("-start_date", "name")
    )
    rows = [
        {
            "season": season,
            "transitions": _season_transitions(season),
            "hints": _season_hints(season),
        }
        for season in seasons
    ]
    return _render_setup(request, "manage_seasons", rows=rows)


@login_required
def season_form(request, pk=None):
    require_league_admin(request.user)
    season = get_object_or_404(Season, pk=pk) if pk else None
    if season and season.state == SeasonState.CLOSED:
        messages.error(request, f"{season.name} is closed and can't be edited.")
        return redirect("teams:manage_seasons")
    form = SeasonForm(request.POST or None, instance=season)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        if season:
            messages.success(request, f"Saved {saved.name}.")
        else:
            messages.success(
                request,
                f"Created {saved.name} as a draft. Players see it once you open registration.",
            )
        return redirect("teams:manage_seasons")
    return _render_setup(request, "season_form", form=form, season=season)


@login_required
@require_POST
def change_season_state(request, pk):
    require_league_admin(request.user)
    target = request.POST.get("state", "")
    with transaction.atomic():
        season = get_object_or_404(Season.objects.select_for_update(), pk=pk)
        try:
            season.move_to(target)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request, f"{season.name} is now {season.get_state_display().lower()}."
            )
    return redirect("teams:manage_seasons")
