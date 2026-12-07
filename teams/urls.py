from django.urls import path

from . import follow_views, views

app_name = "teams"

urlpatterns = [
    path("league/", views.league_setup, name="league_setup"),
    path("sports/manage/", views.manage_sports, name="manage_sports"),
    path("sports/<int:pk>/edit/", views.edit_sport, name="edit_sport"),
    path(
        "event-types/manage/",
        views.manage_event_types,
        name="manage_event_types",
    ),
    path(
        "event-types/<int:pk>/scoring/",
        views.set_scoring_event_type,
        name="set_scoring_event_type",
    ),
    path("", views.team_list, name="list"),
    path("all/", views.team_directory, name="directory"),
    path("new/", views.create_team, name="create"),
    path("<int:pk>/", views.team_detail, name="detail"),
    path("<int:pk>/add-player/", views.add_player, name="add_player"),
    path(
        "<int:pk>/remove/<int:entry_pk>/",
        views.remove_player,
        name="remove_player",
    ),
    path("<int:pk>/leave/", views.leave_team, name="leave"),
    path("<int:pk>/follow/", follow_views.toggle_follow, name="follow"),
    path("<int:pk>/captain/", views.handoff_captain, name="handoff_captain"),
    path("<int:pk>/delete/", views.disband_team, name="disband"),
    path("free-agents/", views.free_agent_pool, name="free_agent_pool"),
    path(
        "free-agents/cancel/<int:pk>/",
        views.cancel_free_agent_request,
        name="cancel_free_agent_request",
    ),
    path("free-agents/manage/", views.manage_free_agents, name="manage_free_agents"),
    path("seasons/", views.manage_seasons, name="manage_seasons"),
    path("seasons/new/", views.season_form, name="create_season"),
    path("seasons/<int:pk>/edit/", views.season_form, name="edit_season"),
    path(
        "seasons/<int:pk>/state/", views.change_season_state, name="change_season_state"
    ),
    path("seasons/divisions/", views.manage_divisions, name="manage_divisions"),
    path(
        "seasons/<int:season_pk>/divisions/",
        views.manage_season_divisions,
        name="manage_season_divisions",
    ),
    path(
        "free-agents/manage/<int:season_pk>/",
        views.manage_season_free_agents,
        name="manage_season_free_agents",
    ),
    path(
        "free-agents/manage/<int:season_pk>/match/",
        views.match_free_agents,
        name="match_free_agents",
    ),
]
