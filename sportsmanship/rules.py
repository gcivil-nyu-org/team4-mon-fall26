"""Who rates sportsmanship, and the season average teams see."""

from django.db.models import Avg, Count

from accounts.roles import LEAGUE_ADMIN_ROLE, has_role

from .models import SportsmanshipRating


def can_rate(user, match, is_admin=None):
    """The match's scorekeeper or a League Admin, once the match has a result.

    Pass is_admin when the caller already knows, to save the role query.
    """
    if match.is_cancelled or not match.has_result:
        return False
    if match.scorekeeper_id is not None and match.scorekeeper_id == user.pk:
        return True
    if is_admin is None:
        is_admin = user.is_superuser or has_role(user, LEAGUE_ADMIN_ROLE)
    return bool(is_admin)


def team_average(team):
    """(average rounded to 0.1, number of ratings), or (None, 0)."""
    result = SportsmanshipRating.objects.filter(team=team).aggregate(
        average=Avg("rating"), count=Count("pk")
    )
    if not result["count"]:
        return None, 0
    return round(result["average"], 1), result["count"]
