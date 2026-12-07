from django import template

from profiles.kudos import kudos_state, kudos_totals

register = template.Library()


@register.inclusion_tag("profiles/_kudos_card.html", takes_context=True)
def kudos_card(context, match):
    """The match page's Kudos card, for players who appeared in the match."""
    request = context["request"]
    return {
        "match": match,
        "state": kudos_state(match, request.user),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("profiles/_kudos_summary.html")
def kudos_summary(player):
    """The profile's Kudos card: totals only, never who gave them."""
    return {"player": player, "totals": kudos_totals(player)}
