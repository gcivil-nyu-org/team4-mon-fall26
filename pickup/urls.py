from django.urls import path

from . import views

app_name = "pickup"

urlpatterns = [
    path("", views.game_list, name="list"),
    path("new/", views.create_game, name="create"),
    path("<int:pk>/", views.game_detail, name="detail"),
    path("<int:pk>/join/", views.join_game, name="join"),
    path("<int:pk>/leave/", views.leave_game, name="leave"),
    path("<int:pk>/cancel/", views.cancel_game, name="cancel"),
]
