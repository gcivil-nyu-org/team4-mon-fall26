"""Follow button and follower count on the team page (#372)."""

from django import template

from ..follows import is_member
from ..models import TeamFollow

register = template.Library()


@register.inclusion_tag("teams/_follow_button.html", takes_context=True)
def follow_button(context, team):
    """Follow or Following for a signed-in non-member, else nothing."""
    user = context["request"].user
    if not user.is_authenticated or is_member(user, team):
        return {"show": False}
    return {
        "show": True,
        "team": team,
        "following": TeamFollow.objects.filter(team=team, user=user).exists(),
        "csrf_token": context.get("csrf_token"),
    }


@register.simple_tag
def follower_count(team):
    return TeamFollow.objects.filter(team=team).count()
