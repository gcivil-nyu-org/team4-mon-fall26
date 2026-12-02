from django import template

from sportsmanship.rules import can_rate, team_average

register = template.Library()


@register.inclusion_tag("sportsmanship/_rate_link.html", takes_context=True)
def sportsmanship_link(context, match):
    """Match page header: the Rate sportsmanship link, for those who may.

    The match page already knows whether the viewer is a League Admin
    (can_moderate), so no extra query.
    """
    user = context["request"].user
    return {
        "match": match,
        "show": can_rate(user, match, is_admin=context.get("can_moderate")),
    }


@register.inclusion_tag("sportsmanship/_team_average.html")
def team_sportsmanship(team):
    """Team info row: the average over all ratings, never single ratings."""
    average, count = team_average(team)
    return {"average": average, "count": count}
