from django.urls import path

from . import fair, views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("health/", views.health, name="health"),
    path("fair/", fair.fair, name="fair"),
    path("overview/", views.overview, name="overview"),
]
