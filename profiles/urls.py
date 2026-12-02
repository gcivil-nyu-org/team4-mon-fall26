from django.urls import path

from . import views

app_name = "profiles"

urlpatterns = [
    path("<int:pk>/", views.profile_detail, name="detail"),
    path("new/", views.create_profile, name="create"),
    path("<int:pk>/edit/", views.edit_profile, name="edit"),
    path("kudos/<int:match_pk>/", views.give_kudos_view, name="give_kudos"),
]
