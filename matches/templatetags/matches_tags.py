from django import template

register = template.Library()

UPCOMING_LIMIT = 5
RESULTS_LIMIT = 3


@register.inclusion_tag("matches/dashboard/_upcoming.html")
def upcoming_matches_panel(upcoming, past):
    """The dashboard panel: the player's next matches, then recent results.

    Takes the two lists of matches.schedule.player_schedule(). Cancelled
    matches stay among the upcoming ones; a result needs both scores.
    """
    return {
        "upcoming": upcoming[:UPCOMING_LIMIT],
        "results": [match for match in past if match.has_result][:RESULTS_LIMIT],
    }


@register.inclusion_tag("matches/dashboard/_recaps.html", takes_context=True)
def recent_recaps_panel(context):
    """The dashboard panel: the latest results the viewer can see."""
    from matches.recaps import PANEL_LIMIT, recaps_for, recent_results

    user = context["request"].user
    return {"recaps": recaps_for(recent_results(user)[:PANEL_LIMIT])}


@register.inclusion_tag("matches/dashboard/_player_of_week.html", takes_context=True)
def player_of_week_panel(context):
    """The dashboard panel: last week's best game (#379), or nothing."""
    from matches.player_of_week import player_of_the_week

    return {"pick": player_of_the_week(context["request"].user)}
