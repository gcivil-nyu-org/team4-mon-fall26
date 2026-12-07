from django.urls import path

from . import (
    availability_views,
    comment_views,
    leaderboard_views,
    mvp_views,
    pickem_views,
    reaction_views,
    round_robin_views,
    views,
)

app_name = "matches"

urlpatterns = [
    path("<int:pk>/", views.match_detail, name="detail"),
    path("<int:pk>/reactions/", reaction_views.toggle_reaction, name="toggle_reaction"),
    path("<int:pk>/mvp/", mvp_views.vote_mvp, name="vote_mvp"),
    path("<int:pk>/pick/", pickem_views.make_pick, name="make_pick"),
    path("pickem/", pickem_views.pickem, name="pickem"),
    path(
        "<int:pk>/availability/",
        availability_views.set_availability,
        name="set_availability",
    ),
    path(
        "<int:pk>/comments/<int:comment_pk>/report/",
        comment_views.comment_report,
        name="report_comment",
    ),
    path(
        "<int:pk>/comments/<int:comment_pk>/delete/",
        comment_views.comment_delete,
        name="delete_comment",
    ),
    path(
        "moderation/comments/<int:comment_pk>/",
        comment_views.comment_moderate,
        name="moderate_comment",
    ),
    path("mine/", views.my_matches, name="mine"),
    path("recaps/", views.recaps, name="recaps"),
    path("calendar.ics", views.my_calendar, name="calendar"),
    path("schedule/", views.schedule, name="schedule"),
    path("schedule/<int:pk>/", views.season_schedule, name="season_schedule"),
    path("manage/", views.manage_matches, name="manage"),
    path("manage/new/", views.match_form, name="create"),
    path("manage/round-robin/", round_robin_views.round_robin, name="round_robin"),
    path("manage/<int:pk>/edit/", views.match_form, name="edit"),
    path("manage/<int:pk>/cancel/", views.cancel_match, name="cancel"),
    path("manage/<int:pk>/score/", views.record_score, name="score"),
    path("mine/<int:pk>/score/", views.submit_score, name="submit_score"),
    path("leaders/", leaderboard_views.player_leaders, name="player_leaders"),
    path("records/", leaderboard_views.records, name="records"),
    path("compare/", leaderboard_views.compare, name="compare"),
    path("standings/", views.standings_seasons, name="standings"),
    path("standings/<int:pk>/", views.season_standings, name="season_standings"),
    path(
        "standings/<int:pk>/power/",
        views.season_power_rankings,
        name="power_rankings",
    ),
    path("standings/<int:pk>/awards/", views.season_awards_page, name="season_awards"),
]
