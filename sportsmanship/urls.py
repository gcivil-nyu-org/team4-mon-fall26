from django.urls import path

from . import views

app_name = "sportsmanship"

urlpatterns = [
    path("matches/<int:match_pk>/", views.rate_match, name="rate"),
]
