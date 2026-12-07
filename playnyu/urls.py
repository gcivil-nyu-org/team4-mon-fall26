"""
URL configuration for playnyu project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path

from accounts.views import PlayNYULoginView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", PlayNYULoginView.as_view(), name="login"),
    path("accounts/", include("accounts.urls")),
    # Django's built-in logout and password views.
    path("accounts/", include("django.contrib.auth.urls")),
    path("teams/", include("teams.urls")),
    path("profiles/", include("profiles.urls")),
    path("matches/", include("matches.urls")),
    path("notifications/", include("notifications.urls")),
    path("chat/", include("chat.urls")),
    path("forums/", include("forums.urls")),
    path("sportsmanship/", include("sportsmanship.urls")),
    path("pickup/", include("pickup.urls")),
    path("facilities/", include("facilities.urls")),
    path("", include("core.urls")),
]
