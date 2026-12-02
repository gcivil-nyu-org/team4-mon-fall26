from django import template

from awards.catalog import BADGES
from awards.models import PlayerAward

register = template.Library()


@register.inclusion_tag("awards/_badges.html")
def awards_summary(player):
    """The profile's Badges card: one row per badge earned, with a count.

    Catalog order, so the list reads the same on every profile.
    """
    counts, latest = {}, {}
    for code, earned_on in PlayerAward.objects.filter(player=player).values_list(
        "code", "earned_on"
    ):
        counts[code] = counts.get(code, 0) + 1
        if code not in latest or earned_on > latest[code]:
            latest[code] = earned_on
    earned = [
        {"badge": badge, "count": counts[badge.code], "latest": latest[badge.code]}
        for badge in BADGES
        if badge.code in counts
    ]
    return {"player": player, "earned": earned}
