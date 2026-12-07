from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.http import Http404, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.views.decorators.http import require_POST

from accounts.placeholders import placeholder_for, send_invite_email_safely
from core.names import display_name
from accounts.role_admin import league_admin_count, listable_users
from accounts.roles import LEAGUE_ADMIN_ROLE, SCOREKEEPER_ROLE, has_role
from chat.models import Conversation
from facilities.models import Facility
from matches.match_context import recent_form
from matches.models import Match
from matches.schedule import seasons_visible_to, team_schedule
from matches.standings import standings_by_team
from matches.stats import team_player_stats, team_stat_totals
from notifications.signals import captain_changed

from .default_seasons import created_seasons_message, ensure_default_seasons
from .forms import (
    AddPlayerForm,
    CaptainHandoffForm,
    DivisionCreateForm,
    EventTypeForm,
    FreeAgentFilterForm,
    FreeAgentRequestForm,
    SeasonForm,
    SportForm,
    TeamCreateForm,
)
from .models import (
    Division,
    EventType,
    FreeAgentRequest,
    Roster,
    Season,
    Sport,
    Team,
    season_team_for,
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

FREE_AGENTS_PER_PAGE = 20


@login_required
def team_list(request):
    teams = Team.objects.filter(roster__player=request.user).select_related(
        "season", "division"
    )
    return render(request, "teams/team_list.html", {"teams": teams})


TEAMS_PER_PAGE = 20


def _clean_filter_id(value):
    """An int primary key from the query string, or None when it is missing."""
    if value and value.isdecimal():
        return int(value)
    return None


@login_required
def team_directory(request):
    """Every team the viewer can see, with filters and standings."""
    visible_seasons = seasons_visible_to(request.user)
    teams = (
        Team.objects.filter(Q(season__isnull=True) | Q(season__in=visible_seasons))
        .select_related("sport", "season", "division")
        .order_by(F("season__start_date").desc(nulls_last=True), "name")
    )
    sports = (
        Sport.objects.filter(
            Q(teams__season__isnull=True) | Q(teams__season__in=visible_seasons)
        )
        .distinct()
        .order_by("name")
    )
    seasons = visible_seasons.order_by(F("start_date").desc(nulls_last=True), "name")
    sport_id = _clean_filter_id(request.GET.get("sport"))
    season_id = _clean_filter_id(request.GET.get("season"))
    if sport_id is not None and not Sport.objects.filter(pk=sport_id).exists():
        sport_id = None
    if season_id is not None and not visible_seasons.filter(pk=season_id).exists():
        season_id = None
    if sport_id is not None:
        teams = teams.filter(sport_id=sport_id)
        # A season with no sport takes teams of any sport.
        seasons = seasons.filter(Q(sport_id=sport_id) | Q(sport__isnull=True))
        if season_id is not None and not seasons.filter(pk=season_id).exists():
            season_id = None
    if season_id is not None:
        teams = teams.filter(season_id=season_id)
    division_id = _clean_filter_id(request.GET.get("division"))
    if (
        division_id is None
        or season_id is None
        or not Division.objects.filter(pk=division_id, season_id=season_id).exists()
    ):
        division_id = None
    if division_id is not None:
        teams = teams.filter(division_id=division_id)
    divisions = (
        Division.objects.filter(season_id=season_id).order_by("name")
        if season_id is not None
        else []
    )
    # PostgreSQL rejects NUL in text, so drop it instead of a 500 (#295).
    query = (request.GET.get("q") or "").replace("\x00", "").strip()
    if query:
        teams = teams.filter(name__icontains=query)
    following = request.GET.get("following") == "1"
    if following:
        teams = teams.filter(follows__user=request.user)
    page_obj = Paginator(teams, TEAMS_PER_PAGE).get_page(request.GET.get("page"))
    standings = standings_by_team(
        {team.season_id for team in page_obj if team.season_id is not None}
    )
    mine = set(
        Roster.objects.filter(player=request.user).values_list("team_id", flat=True)
    )
    rows = [
        {
            "team": team,
            "standing": standings.get(team.pk),
            "is_mine": team.pk in mine,
        }
        for team in page_obj
    ]
    params = QueryDict(mutable=True)
    if sport_id is not None:
        params["sport"] = sport_id
    if season_id is not None:
        params["season"] = season_id
    if division_id is not None:
        params["division"] = division_id
    if query:
        params["q"] = query
    if following:
        params["following"] = "1"
    return render(
        request,
        "teams/team_directory.html",
        {
            "page_obj": page_obj,
            "rows": rows,
            "sports": sports,
            "seasons": seasons,
            "divisions": divisions,
            "selected": {
                "sport": sport_id,
                "season": season_id,
                "division": division_id,
                "q": query,
                "following": following,
            },
            "querystring": params.urlencode(),
        },
    )


@login_required
def create_team(request):
    form = TeamCreateForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        team = None
        with transaction.atomic():
            season = form.cleaned_data["season"]
            if season is not None:
                season = Season.objects.select_for_update().get(pk=season.pk)
                current = season_team_for(request.user, season)
                if not season.allows(SeasonAction.CREATE_TEAM):
                    form.add_error(
                        "season", "That season isn't accepting new teams right now."
                    )
                elif current is not None:
                    form.add_error(
                        "season",
                        "You're already on a team this season. Players can be on "
                        "one team per season.",
                    )
                elif season.max_roster_size < 1:
                    form.add_error(
                        "season",
                        "That season's rosters are full, so it can't take a new team.",
                    )

            if not form.errors:
                team = form.save(commit=False)
                selected_sport = form.cleaned_data["sport"]
                team.sport = selected_sport
                team.season = season
                team.captain = request.user
                team.save()
                Roster.objects.create(
                    team=team, player=request.user, role=Roster.Role.CAPTAIN
                )
                if season is not None:
                    # A player on a team is no longer a free agent (#296).
                    FreeAgentRequest.objects.filter(
                        player=request.user, season=season
                    ).delete()
        if team is not None:
            messages.success(request, f"Team {team.name} created. You are the captain.")
            return redirect("teams:detail", pk=team.pk)
    return render(
        request,
        "teams/team_form.html",
        {
            "form": form,
            "has_sports": form.fields["sport"].queryset.exists(),
            "has_open_seasons": form.fields["season"].queryset.exists(),
            "is_league_admin": request.user.is_superuser
            or has_role(request.user, LEAGUE_ADMIN_ROLE),
        },
    )


@login_required
def team_detail(request, pk):
    team = get_object_or_404(
        Team.objects.select_related("captain", "season", "division", "sport"), pk=pk
    )
    visible_seasons = seasons_visible_to(request.user)
    if (
        team.season_id is not None
        and not visible_seasons.filter(pk=team.season_id).exists()
    ):
        raise Http404
    # Captain first, then players in the order they joined.
    roster = list(team.roster.select_related("player").order_by("role", "joined_at"))
    is_member = any(entry.player_id == request.user.pk for entry in roster)
    upcoming_matches, past_matches = team_schedule(team, request.user)
    standing = None
    if team.season_id is not None:
        standing = standings_by_team([team.season_id]).get(team.pk)
    team_stats = team_stat_totals(team, request.user)
    stat_event_types, player_stats = team_player_stats(team, request.user)
    if not any(row["games"] or any(row["values"]) for row in player_stats):
        player_stats = []
        team_stats = []
    context = {
        "team": team,
        "is_member": is_member,
        "is_captain": team.captain_id == request.user.pk,
        "roster": roster,
        "standing": standing,
        "upcoming_matches": upcoming_matches,
        "past_matches": past_matches,
        "team_form": recent_form(team, upcoming_matches + past_matches),
        "team_stats": team_stats,
        "stat_event_types": stat_event_types,
        "player_stats": player_stats,
        "can_view_schedule": team.season_id is not None
        and visible_seasons.filter(pk=team.season_id).exists(),
    }
    if is_member:
        conversation = (
            Conversation.objects.filter(team=team)
            .select_related("pinned_message__author")
            .first()
        )
        context.update(
            {
                "announcement": conversation.announcement if conversation else None,
                "can_add": team.allows(SeasonAction.ADD_PLAYER),
                "can_remove": team.allows(SeasonAction.REMOVE_PLAYER),
                "can_leave": team.allows(SeasonAction.LEAVE_TEAM),
                "is_full": len(roster) >= team.max_roster_size,
            }
        )
        if context["is_captain"]:
            context["disband_blocker"] = _disband_blocker(team, len(roster))
            context["can_handoff"] = team.roster.filter(
                role=Roster.Role.PLAYER, player__is_active=True
            ).exists()
    return render(request, "teams/team_detail.html", context)


@login_required
def add_player(request, pk):
    team = get_object_or_404(Team, pk=pk)
    if team.captain_id != request.user.pk:
        raise PermissionDenied("Only the captain can add players.")
    if not team.allows(SeasonAction.ADD_PLAYER):
        messages.error(request, "This season isn't accepting new players.")
        return redirect("teams:detail", pk=team.pk)
    if request.method == "GET" and team.is_full():
        messages.info(request, f"The roster is full ({team.max_roster_size} players).")
        return redirect("teams:detail", pk=team.pk)

    form = AddPlayerForm(request.POST or None, team=team, inviter=request.user)
    if request.method == "POST":
        with transaction.atomic():
            season = None
            if team.season_id:
                season = Season.objects.select_for_update().get(pk=team.season_id)
            # Lock the team so two adds can't both pass the roster-size check.
            Team.objects.select_for_update().get(pk=team.pk)
            added = form.is_valid()
            if added and season and not season.allows(SeasonAction.ADD_PLAYER):
                form.add_error(None, "This season isn't accepting new players.")
                added = False
            if added:
                # TODO: players are added without consent; replace with an invite/accept flow later.
                player = form.player
                if player is None:
                    player, created = placeholder_for(
                        form.cleaned_data["email"], invited_by=request.user
                    )
                    if created:
                        transaction.on_commit(
                            lambda: send_invite_email_safely(
                                request, player, team, request.user
                            )
                        )
                if team.season_id:
                    FreeAgentRequest.objects.filter(
                        player=player, season_id=team.season_id
                    ).delete()
                Roster.objects.create(team=team, player=player, role=Roster.Role.PLAYER)
        if added:
            if player.is_active:
                message = f"Added {display_name(player)} to {team.name}."
            else:
                message = (
                    f"Added {display_name(player)} to {team.name}. They'll see the team "
                    "when they sign up with that email."
                )
            messages.success(request, message)
            return redirect("teams:detail", pk=team.pk)
    return render(request, "teams/add_player.html", {"form": form, "team": team})


@login_required
@require_POST
def remove_player(request, pk, entry_pk):
    team = get_object_or_404(Team, pk=pk)
    if team.captain_id != request.user.pk:
        raise PermissionDenied("Only the captain can remove players.")
    if not team.allows(SeasonAction.REMOVE_PLAYER):
        messages.error(
            request,
            "Rosters are locked once the season starts, so players can't be removed.",
        )
        return redirect("teams:detail", pk=team.pk)
    entry = get_object_or_404(
        team.roster.select_related("player"), pk=entry_pk, role=Roster.Role.PLAYER
    )
    entry.delete()
    messages.success(request, f"Removed {display_name(entry.player)} from {team.name}.")
    return redirect("teams:detail", pk=team.pk)


@login_required
@require_POST
def leave_team(request, pk):
    team = get_object_or_404(Team, pk=pk)
    entry = get_object_or_404(team.roster, player=request.user)
    # Nobody else can manage the team yet, so the captain has to stay.
    if entry.role == Roster.Role.CAPTAIN:
        messages.error(
            request,
            "Captains can't leave their own team. To remove an empty team, "
            "use Delete team.",
        )
        return redirect("teams:detail", pk=team.pk)
    if not team.allows(SeasonAction.LEAVE_TEAM):
        messages.error(
            request,
            "Rosters are locked once the season starts, so you can't leave this team.",
        )
        return redirect("teams:detail", pk=team.pk)
    entry.delete()
    messages.success(request, f"You left {team.name}.")
    return redirect("teams:list")


@login_required
def handoff_captain(request, pk):
    team = get_object_or_404(Team, pk=pk)
    if team.captain_id != request.user.pk:
        raise PermissionDenied("Only the captain can transfer captaincy.")
    form = CaptainHandoffForm(request.POST or None, team=team)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if team.season_id:
                Season.objects.select_for_update().get(pk=team.season_id)
            team = Team.objects.select_for_update().get(pk=team.pk)
            if team.captain_id != request.user.pk:
                raise PermissionDenied(
                    "Only the current captain can transfer captaincy."
                )
            new_entry = get_object_or_404(
                Roster.objects.select_for_update().select_related("player"),
                pk=form.cleaned_data["new_captain"].pk,
                team=team,
                role=Roster.Role.PLAYER,
                player__is_active=True,
            )
            old_entry = get_object_or_404(
                Roster.objects.select_for_update(),
                team=team,
                player=request.user,
                role=Roster.Role.CAPTAIN,
            )
            old_entry.role = Roster.Role.PLAYER
            old_entry.save(update_fields=["role"])
            new_entry.role = Roster.Role.CAPTAIN
            new_entry.save(update_fields=["role"])
            team.captain = new_entry.player
            team.save(update_fields=["captain"])
            captain_changed.send(
                sender=Team,
                new_captain=new_entry.player,
                former_captain=request.user,
                team=team,
            )
        messages.success(
            request,
            f"{display_name(new_entry.player)} is now captain. You are now a player.",
        )
        return redirect("teams:detail", pk=team.pk)
    return render(
        request,
        "teams/handoff_captain.html",
        {"form": form, "team": team},
    )


def _disband_blocker(team, roster_size):
    """Why the captain can't delete the team, or None when they can.

    Always one query, so the team page's query count stays fixed.
    """
    # Matches protect their teams, so a team with any match can't be deleted.
    has_matches = Match.objects.filter(Q(home_team=team) | Q(away_team=team)).exists()
    if not team.allows(SeasonAction.LEAVE_TEAM):
        return "Teams can't be deleted once the season starts."
    if roster_size > 1:
        return "Remove the other players before you delete the team."
    if has_matches:
        return "This team has matches. Ask a League Admin to delete it."
    return None


@login_required
@require_POST
def disband_team(request, pk):
    """The captain deletes a team that has only them and no matches (#272)."""
    team = get_object_or_404(Team, pk=pk)
    if team.captain_id != request.user.pk:
        raise PermissionDenied("Only the captain can delete the team.")
    with transaction.atomic():
        # Same lock order as the roster views: season, then team.
        if team.season_id:
            Season.objects.select_for_update().get(pk=team.season_id)
        team = Team.objects.select_for_update().get(pk=team.pk)
        blocker = _disband_blocker(team, team.roster.count())
        if blocker is None:
            name = team.name
            team.delete()
    if blocker is not None:
        messages.error(request, blocker)
        return redirect("teams:detail", pk=team.pk)
    messages.success(request, f"You deleted {name}.")
    return redirect("teams:list")


def _on_season_roster():
    """True for a free agent request whose player is on a team that season."""
    return Exists(
        Roster.objects.filter(
            player_id=OuterRef("player_id"), team__season_id=OuterRef("season_id")
        )
    )


@login_required
def free_agent_pool(request):
    current_requests = (
        FreeAgentRequest.objects.filter(player=request.user)
        .select_related("season", "division")
        .order_by("season__start_date", "season__name")
    )
    form = FreeAgentRequestForm(request.POST or None, user=request.user)
    if request.method == "GET":
        season_id = request.GET.get("season", "")
        if (
            season_id.isdecimal()
            and form.fields["season"].queryset.filter(pk=season_id).exists()
        ):
            form.initial["season"] = season_id

    if request.method == "POST" and form.is_valid():
        selected_season = form.cleaned_data["season"]
        created = False
        with transaction.atomic():
            try:
                season = (
                    Season.objects.allowing(SeasonAction.REQUEST_FREE_AGENT)
                    .select_for_update()
                    .get(pk=selected_season.pk)
                )
            except Season.DoesNotExist:
                form.add_error("season", "That season is no longer accepting requests.")
            else:
                if season_team_for(request.user, season) is not None:
                    form.add_error("season", "You already have a team in this season.")
                else:
                    _, created = FreeAgentRequest.objects.get_or_create(
                        player=request.user,
                        season=season,
                        defaults={
                            "sport": form.cleaned_data["sport"],
                            "division": form.cleaned_data["division"],
                        },
                    )

        if created:
            messages.success(
                request, f"You're now in the {season.name} free agent pool."
            )
            return redirect("teams:free_agent_pool")
        if not form.errors:
            messages.info(request, "You already requested placement this season.")
            return redirect("teams:free_agent_pool")

    # Every signed-in player sees the pool. No emails: see the template.
    filter_form = FreeAgentFilterForm(request.GET or None)
    pool = filter_form.filter(
        FreeAgentRequest.objects.filter(
            season__in=filter_form.fields["season"].queryset, player__is_active=True
        )
        .exclude(_on_season_roster())
        .select_related("player", "sport", "division", "season")
        .order_by("requested_at", "pk")
    )
    free_agents = Paginator(pool, FREE_AGENTS_PER_PAGE).get_page(
        request.GET.get("page")
    )
    querystring = request.GET.copy()
    querystring.pop("page", None)
    # One query: the seasons where the viewer captains a team get a Message link.
    captain_season_ids = set(
        Team.objects.filter(captain=request.user, season__isnull=False).values_list(
            "season_id", flat=True
        )
    )

    return render(
        request,
        "teams/free_agent_pool.html",
        {
            "form": form,
            "requests": current_requests,
            "has_available_seasons": form.fields["season"].queryset.exists(),
            "filter_form": filter_form,
            "is_filtered": bool(filter_form.active_filters()),
            "free_agents": free_agents,
            "querystring": querystring.urlencode(),
            "captain_season_ids": captain_season_ids,
        },
    )


@login_required
@require_POST
def cancel_free_agent_request(request, pk):
    season_id = (
        FreeAgentRequest.objects.filter(pk=pk, player=request.user)
        .values_list("season_id", flat=True)
        .first()
    )
    if season_id is None:
        raise Http404

    with transaction.atomic():
        season = Season.objects.select_for_update().get(pk=season_id)
        if not season.allows(SeasonAction.REQUEST_FREE_AGENT):
            messages.error(
                request, f"{season.name} is closed, so requests can't be changed."
            )
            return redirect("teams:free_agent_pool")
        request_to_cancel = FreeAgentRequest.objects.filter(
            pk=pk, player=request.user
        ).first()
        if request_to_cancel is not None:
            request_to_cancel.delete()
            messages.success(request, "Your free agent request was cancelled.")
        else:
            messages.info(request, "That request has already been processed.")
    return redirect("teams:free_agent_pool")


def _require_league_admin(user):
    if not (user.is_superuser or has_role(user, LEAGUE_ADMIN_ROLE)):
        raise PermissionDenied("League Admin access is required.")


@login_required
def manage_free_agents(request):
    _require_league_admin(request.user)
    seasons = Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS).annotate(
        request_count=Count("free_agent_requests")
    )
    return render(
        request,
        "teams/manage_free_agents.html",
        {"seasons": seasons, "nav_section": "league_setup"},
    )


@login_required
def league_setup(request):
    """League Admin hub linking to every E2 configuration page."""
    _require_league_admin(request.user)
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
    return render(
        request,
        "teams/league_setup.html",
        {"counts": counts, "nav_section": "league_setup"},
    )


@login_required
def manage_divisions(request):
    _require_league_admin(request.user)
    seasons = Season.objects.order_by("-start_date", "name")
    return render(
        request,
        "teams/manage_divisions.html",
        {"seasons": seasons, "nav_section": "league_setup"},
    )


@login_required
def manage_season_free_agents(request, season_pk):
    _require_league_admin(request.user)
    season = get_object_or_404(
        Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS), pk=season_pk
    )
    free_agents = (
        FreeAgentRequest.objects.filter(season=season)
        .exclude(_on_season_roster())
        .select_related("player", "division")
        .order_by("requested_at", "pk")
    )
    teams = list(
        Team.objects.filter(season=season)
        .annotate(roster_count=Count("roster"))
        .select_related("division")
        .order_by("pk")
    )
    available_spots = sum(
        max(0, team.max_roster_size - team.roster_count) for team in teams
    )
    return render(
        request,
        "teams/manage_free_agents.html",
        {
            "season": season,
            "free_agents": free_agents,
            "teams": teams,
            "available_spots": available_spots,
            "nav_section": "league_setup",
        },
    )


@login_required
def manage_season_divisions(request, season_pk):
    _require_league_admin(request.user)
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
    return render(
        request,
        "teams/manage_divisions.html",
        {
            "season": season,
            "form": form,
            "divisions": divisions,
            "nav_section": "league_setup",
        },
    )


@login_required
@require_POST
def match_free_agents(request, season_pk):
    _require_league_admin(request.user)
    matched = 0
    stale = 0

    with transaction.atomic():
        season = get_object_or_404(
            Season.objects.allowing(SeasonAction.MATCH_FREE_AGENTS).select_for_update(),
            pk=season_pk,
        )
        free_agents = list(
            FreeAgentRequest.objects.filter(season=season)
            .select_for_update(of=("self",))
            .select_related("player", "division")
            .order_by("requested_at", "pk")
        )
        teams = list(
            Team.objects.filter(season=season)
            .select_for_update(of=("self",))
            .select_related("season", "division")
            .order_by("pk")
        )
        roster_counts = {team.pk: team.roster.count() for team in teams}

        for free_agent in free_agents:
            if season_team_for(free_agent.player, season) is not None:
                free_agent.delete()
                stale += 1
                continue

            available = [
                team
                for team in teams
                if team.sport_id == free_agent.sport_id
                and division_matches(team.division_id, free_agent.division_id)
                and roster_counts[team.pk] < team.max_roster_size
            ]
            if not available:
                continue

            team = min(
                available,
                key=lambda candidate: (roster_counts[candidate.pk], candidate.pk),
            )
            Roster.objects.create(
                team=team,
                player=free_agent.player,
                role=Roster.Role.PLAYER,
            )
            free_agent.delete()
            roster_counts[team.pk] += 1
            matched += 1

        remaining = len(free_agents) - matched - stale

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
    _require_league_admin(request.user)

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

    return render(
        request,
        "teams/manage_sports.html",
        {"form": form, "sports": sports, "nav_section": "league_setup"},
    )


@login_required
def edit_sport(request, pk):
    """League Admins change a sport's name and its periods."""
    _require_league_admin(request.user)
    sport = get_object_or_404(Sport, pk=pk)
    form = SportForm(request.POST or None, instance=sport)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Saved {sport}.")
        return redirect("teams:manage_sports")
    return render(
        request,
        "teams/edit_sport.html",
        {"form": form, "sport": sport, "nav_section": "league_setup"},
    )


@login_required
def manage_event_types(request):
    """Display and manage event types for League Admins."""
    _require_league_admin(request.user)

    form = EventTypeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event type added successfully.")
        return redirect("teams:manage_event_types")

    event_types = EventType.objects.select_related("sport").order_by(
        "sport__name", "name"
    )

    return render(
        request,
        "teams/manage_event_types.html",
        {
            "form": form,
            "has_sports": Sport.objects.exists(),
            "event_types": event_types,
            "nav_section": "league_setup",
        },
    )


@login_required
@require_POST
def set_scoring_event_type(request, pk):
    """League Admins mark (scoring=on) or clear the sport's scoring stat."""
    _require_league_admin(request.user)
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
    _require_league_admin(request.user)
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
    return render(
        request,
        "teams/manage_seasons.html",
        {"rows": rows, "nav_section": "league_setup"},
    )


@login_required
def season_form(request, pk=None):
    _require_league_admin(request.user)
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
    return render(
        request,
        "teams/season_form.html",
        {"form": form, "season": season, "nav_section": "league_setup"},
    )


@login_required
@require_POST
def change_season_state(request, pk):
    _require_league_admin(request.user)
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
