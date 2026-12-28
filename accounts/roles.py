"""Account-level roles backed by Django's built-in groups."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied

CASUAL_PLAYER_ROLE = "Casual Player"
LEAGUE_ADMIN_ROLE = "League Admin"
SCOREKEEPER_ROLE = "Scorekeeper"


def assign_role(user, role_name):
    group, _ = Group.objects.get_or_create(name=role_name)
    user.groups.add(group)
    return group


def has_role(user, role_name):
    return bool(
        getattr(user, "is_authenticated", False)
        and user.groups.filter(name=role_name).exists()
    )


def users_with_role(role_name):
    """Active users who hold the role, for picking one in a form or a check."""
    return get_user_model().objects.filter(groups__name=role_name, is_active=True)


def is_league_admin(user):
    """Check current membership so a revoked role takes effect immediately."""
    return bool(getattr(user, "is_superuser", False)) or has_role(
        user, LEAGUE_ADMIN_ROLE
    )


def require_league_admin(user, message="League Admin access is required."):
    if not is_league_admin(user):
        raise PermissionDenied(message)
