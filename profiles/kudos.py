"""Kudos: after a match, each player who appeared thanks one teammate.

Rules: the match has a final score and isn't cancelled; giver and receiver
both appeared for the same team in it; one kudos per giver per match; the
window closes KUDOS_WINDOW after the match ends. Profiles show totals only.
"""

import datetime

from django.core.exceptions import ValidationError
from django.db.models import Count
from django.utils import timezone

from core.names import display_name
from matches.models import MatchAppearance

from .models import Kudos

KUDOS_WINDOW = datetime.timedelta(days=7)


def _appearance_team_id(match, user):
    return (
        MatchAppearance.objects.filter(match=match, player=user)
        .values_list("team_id", flat=True)
        .first()
    )


def kudos_state(match, user):
    """What the match page's Kudos card shows the user, or None for no card.

    None unless the match has a result and the user appeared in it. Two
    queries at most, whatever the roster size.
    """
    if match.is_cancelled or not match.has_result:
        return None
    # One query: every appearance in the match gives the user's team and
    # their teammates.
    appearances = list(
        MatchAppearance.objects.filter(match=match).select_related("player")
    )
    team_id = next((a.team_id for a in appearances if a.player_id == user.pk), None)
    if team_id is None:
        return None
    given = (
        Kudos.objects.filter(match=match, giver=user).select_related("receiver").first()
    )
    teammates = sorted(
        (
            a.player
            for a in appearances
            if a.team_id == team_id and a.player_id != user.pk
        ),
        key=lambda player: display_name(player).lower(),
    )
    return {
        "given": given,
        "teammates": teammates,
        "is_open": timezone.now() <= match.ends_at + KUDOS_WINDOW,
        "tags": Kudos.Tag.choices,
    }


def give_kudos(match, giver, receiver_id, tag):
    """Save one kudos, or raise ValidationError with a message for the user."""
    if match.is_cancelled or not match.has_result:
        raise ValidationError("Kudos open once the match has a final score.")
    if timezone.now() > match.ends_at + KUDOS_WINDOW:
        raise ValidationError("Kudos close a week after the match.")
    team_id = _appearance_team_id(match, giver)
    if team_id is None:
        raise ValidationError("Only players who played in this match give kudos.")
    if tag and tag not in Kudos.Tag.values:
        raise ValidationError("Choose one of the listed tags.")
    if str(receiver_id) == str(giver.pk):
        raise ValidationError("Give kudos to a teammate, not yourself.")
    receiver = (
        MatchAppearance.objects.filter(match=match, team_id=team_id)
        .filter(player_id=receiver_id if str(receiver_id).isdecimal() else None)
        .select_related("player")
        .first()
    )
    if receiver is None:
        raise ValidationError("Choose a teammate who played in this match.")
    if Kudos.objects.filter(match=match, giver=giver).exists():
        raise ValidationError("You already gave kudos for this match.")
    return Kudos.objects.create(
        match=match,
        team_id=team_id,
        giver=giver,
        receiver=receiver.player,
        tag=tag or "",
    )


def kudos_totals(player):
    """{"total": n, "tags": [(label, count)]} of kudos the player received.

    Tags most given first. Untagged kudos count in the total only.
    """
    rows = (
        Kudos.objects.filter(receiver=player)
        .values_list("tag")
        .annotate(n=Count("pk"))
        .order_by()
    )
    labels = dict(Kudos.Tag.choices)
    total, tags = 0, []
    for tag, n in rows:
        total += n
        if tag:
            tags.append((labels.get(tag, tag), n))
    tags.sort(key=lambda item: (-item[1], item[0]))
    return {"total": total, "tags": tags}
