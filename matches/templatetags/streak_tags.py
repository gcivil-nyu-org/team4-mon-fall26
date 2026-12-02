from django import template

from matches.streaks import player_streaks, team_streaks

register = template.Library()


@register.inclusion_tag("matches/_streaks.html", takes_context=True)
def team_streak_card(context, team):
    """Team page: the win or unbeaten run still going, or nothing."""
    return {"streaks": team_streaks(team, context["request"].user)}


@register.inclusion_tag("matches/_streaks.html", takes_context=True)
def player_streak_card(context, player):
    """Profile: scoring and appearance runs still going, or nothing."""
    return {"streaks": player_streaks(player, context["request"].user)}
