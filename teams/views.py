from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from accounts.placeholders import placeholder_for, send_invite_email_safely
from accounts.roles import is_league_admin
from chat.models import Conversation
from core.names import display_name
from matches.match_context import recent_form
from matches.models import Match
from matches.schedule import seasons_visible_to, team_schedule
from matches.standings import standings_by_team
from matches.stats import team_player_stats, team_stat_totals
from notifications.signals import captain_changed

from .follows import visible_team
from .forms import (
    AddPlayerForm,
    CaptainHandoffForm,
    FreeAgentFilterForm,
    FreeAgentRequestForm,
    TeamCreateForm,
)
from .models import (
    Division,
    FreeAgentRequest,
    Roster,
    Season,
    Sport,
    Team,
    season_team_for,
    on_season_roster,
)
from .season_rules import SeasonAction

FREE_AGENTS_PER_PAGE = 20


@login_required
def team_list(request):
    teams = Team.objects.filter(roster__player=request.user).select_related(
        "season", "division"
    )
    return render(request, "teams/team_list.html", {"teams": teams})


TEAMS_PER_PAGE = 20


def _clean_filter_id(value, choices):
    """Ignore invalid IDs and stale choices from bookmarked filters."""
    if value and value.isdecimal() and choices.filter(pk=value).exists():
        return int(value)
    return None


def _directory_filters(params, seasons):
    sport_id = _clean_filter_id(params.get("sport"), Sport.objects)
    if sport_id is not None:
        # A season with no sport takes teams of any sport.
        seasons = seasons.filter(Q(sport_id=sport_id) | Q(sport__isnull=True))
    season_id = _clean_filter_id(params.get("season"), seasons)
    divisions = (
        Division.objects.filter(season_id=season_id).order_by("name")
        if season_id is not None
        else Division.objects.none()
    )
    selected = {
        "sport": sport_id,
        "season": season_id,
        "division": _clean_filter_id(params.get("division"), divisions),
        # PostgreSQL rejects NUL in text (#295).
        "q": params.get("q", "").replace("\x00", "").strip(),
        "following": params.get("following") == "1",
    }
    return selected, seasons, divisions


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
    selected, seasons, divisions = _directory_filters(request.GET, seasons)
    params = {
        key: selected[key]
        for key in ("sport", "season", "division")
        if selected[key] is not None
    }
    teams = teams.filter(**params)
    if selected["q"]:
        params["q"] = selected["q"]
        teams = teams.filter(name__icontains=selected["q"])
    if selected["following"]:
        params["following"] = "1"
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
    return render(
        request,
        "teams/team_directory.html",
        {
            "page_obj": page_obj,
            "rows": rows,
            "sports": sports,
            "seasons": seasons,
            "divisions": divisions,
            "selected": selected,
            "querystring": urlencode(params),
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
            "is_league_admin": is_league_admin(request.user),
        },
    )


@login_required
def team_detail(request, pk):
    team = visible_team(
        request.user,
        pk,
        queryset=Team.objects.select_related("captain", "season", "division", "sport"),
    )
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
        "can_view_schedule": team.season_id is not None,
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
            context["can_handoff"] = any(
                entry.role == Roster.Role.PLAYER and entry.player.is_active
                for entry in roster
            )
    return render(request, "teams/team_detail.html", context)


def _lock_season_and_team(team):
    """Lock season before team inside the caller's transaction."""
    season = None
    if team.season_id:
        season = Season.objects.select_for_update().get(pk=team.season_id)
    return season, Team.objects.select_for_update().get(pk=team.pk)


@transaction.atomic
def _add_roster_player(request, team, form):
    # Lock before validation so concurrent adds cannot both take the last spot.
    season, _ = _lock_season_and_team(team)
    if not form.is_valid():
        return None
    if season and not season.allows(SeasonAction.ADD_PLAYER):
        form.add_error(None, "This season isn't accepting new players.")
        return None

    # TODO: Replace direct adds with an invitation and acceptance flow.
    player = form.player
    if player is None:
        player, created = placeholder_for(
            form.cleaned_data["email"], invited_by=request.user
        )
        if created:
            transaction.on_commit(
                lambda: send_invite_email_safely(request, player, team, request.user)
            )
    if team.season_id:
        FreeAgentRequest.objects.filter(
            player=player, season_id=team.season_id
        ).delete()
    Roster.objects.create(team=team, player=player, role=Roster.Role.PLAYER)
    return player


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
        player = _add_roster_player(request, team, form)
        if player is not None:
            message = f"Added {display_name(player)} to {team.name}."
            if not player.is_active:
                message += " They'll see the team when they sign up with that email."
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
            _, team = _lock_season_and_team(team)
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
        _, team = _lock_season_and_team(team)
        blocker = _disband_blocker(team, team.roster.count())
        if blocker is None:
            name = team.name
            team.delete()
    if blocker is not None:
        messages.error(request, blocker)
        return redirect("teams:detail", pk=team.pk)
    messages.success(request, f"You deleted {name}.")
    return redirect("teams:list")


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
        .exclude(on_season_roster())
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
