"""Receivers that create notifications.

All receivers live in this app (connected on import from apps.ready), so
matches/, teams/ and core/ are never edited for notifications.

Contract for score recording: whoever records a score sends
``score_recorded`` with ``match=`` (a matches.Match) and, when known,
``home_score=`` / ``away_score=``. As a fallback the Match post-save
receiver also detects score fields if they are ever added to the model.

Bulk seed scripts wrap their writes in ``muted()`` so demo data notifies nobody.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import Signal, receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as date_format

from accounts.role_admin import role_changed
from accounts.roles import LEAGUE_ADMIN_ROLE, SCOREKEEPER_ROLE
from awards.grant import NOTIFY_WITHIN, awards_granted
from chat.signals import announcement_pinned
from core.names import display_name
from matches.models import Match
from pickup import signals as pickup_signals
from profiles.models import Kudos
from teams.models import Roster, Team, TeamFollow

score_recorded = Signal()
"""Sent when a score is recorded on a match.

Send with ``match=`` and optionally ``home_score=`` / ``away_score=``.
In-app only; no email is sent.
"""
captain_changed = Signal()
"""Sent after a team captain hands the role to another roster player."""

MATCH_SCORE_ATTRS = ("home_score", "away_score")
MATCH_SCHEDULE_ATTRS = ("starts_at", "ends_at", "facility_id")
VERB_MAX_LENGTH = 255

# A ContextVar, so a mute in one thread or task never silences another.
_muted = ContextVar("notifications_muted", default=False)


@contextmanager
def muted():
    """Create no notifications inside this block. For seed scripts only.

    Only the current thread or async task is muted, and the previous state
    comes back on exit, also after an exception.
    """
    token = _muted.set(True)
    try:
        yield
    finally:
        _muted.reset(token)


def is_muted():
    return _muted.get()


def _team_member_ids(team):
    """Roster players plus the captain: everyone a team event reaches."""
    ids = set(Roster.objects.filter(team=team).values_list("player_id", flat=True))
    if team.captain_id:
        ids.add(team.captain_id)
    return ids


def _notify_ids(user_ids, verb, link=""):
    from .models import Notification

    if _muted.get():
        return
    recipients = {uid for uid in user_ids if uid is not None}
    if not recipients or not verb:
        return
    # Long team and facility names can pass the column limit.
    verb = verb[:VERB_MAX_LENGTH]
    Notification.objects.bulk_create(
        [Notification(recipient_id=uid, verb=verb, link=link) for uid in recipients]
    )


def _match_link(match):
    return f"{reverse('matches:schedule')}?season={match.season_id}"


def _match_member_ids(match):
    """Both teams' roster players and captains, in one query."""
    teams = (match.home_team, match.away_team)
    ids = set(Roster.objects.filter(team__in=teams).values_list("player_id", flat=True))
    ids.update(team.captain_id for team in teams if team.captain_id)
    return ids


def _notify_match_teams(match, verb, link=""):
    ids = _match_member_ids(match)
    _notify_ids(ids, verb, link or _match_link(match))
    return ids


def _notify_result(match, verb):
    """The teams, then their followers (#372), who aren't members.

    Followers get the match page, since they may not follow the schedule.
    """
    members = _notify_match_teams(match, verb, _match_link(match))
    followers = set(
        TeamFollow.objects.filter(
            team_id__in=(match.home_team_id, match.away_team_id)
        ).values_list("user_id", flat=True)
    )
    _notify_ids(followers - members, verb, reverse("matches:detail", args=[match.pk]))


def _score_values(match):
    """The match's score fields, or None when the model has no such fields."""
    if not all(hasattr(match, attr) for attr in MATCH_SCORE_ATTRS):
        return None
    return tuple(getattr(match, attr) for attr in MATCH_SCORE_ATTRS)


def _score_verb(match, home_score=None, away_score=None):
    if home_score is not None and away_score is not None:
        return (
            f"Final score: {match.home_team} {home_score} – "
            f"{away_score} {match.away_team}"
        )
    return f"Score recorded: {match}"


def _rescheduled_verb(match):
    when = date_format(timezone.localtime(match.starts_at), "D M j g:i A")
    return (
        f"Match rescheduled: {match.home_team} vs {match.away_team}, "
        f"{when} at {match.facility}"
    )


def _saved_fields(update_fields):
    """Names and attnames that this save writes, or None when it writes all."""
    if update_fields is None:
        return None
    names = set(update_fields)
    return names | {f"{name}_id" for name in names}


@receiver(pre_save, sender=Match)
def match_pre_save(sender, instance, raw=False, **kwargs):
    """Stash the stored row: post_save can no longer see what changed."""
    instance._pre_save_state = None
    if raw or instance.pk is None:
        return
    attrs = MATCH_SCHEDULE_ATTRS + ("status",)
    if _score_values(instance) is not None:
        attrs += MATCH_SCORE_ATTRS
    instance._pre_save_state = (
        Match.objects.filter(pk=instance.pk).values(*attrs).first()
    )


def _changed(instance, stored, attrs, saved):
    """True when this save writes a new value for one of ``attrs``."""
    return any(
        getattr(instance, attr) != stored[attr]
        for attr in attrs
        if saved is None or attr in saved
    )


@receiver(post_save, sender=Match)
def match_saved(sender, instance, created, update_fields=None, raw=False, **kwargs):
    if raw:
        return
    if created:
        if instance.status != Match.Status.SCHEDULED:
            return
        _notify_match_teams(
            instance,
            f"New match scheduled: {instance.home_team} vs {instance.away_team}",
        )
        return
    stored = getattr(instance, "_pre_save_state", None)
    if stored is None:
        return
    saved = _saved_fields(update_fields)
    cancelled = Match.Status.CANCELLED
    if _changed(instance, stored, ("status",), saved) and instance.status == cancelled:
        # A cancellation replaces every other notice from the same save.
        _notify_match_teams(
            instance,
            f"Match cancelled: {instance.home_team} vs {instance.away_team}",
        )
        return
    if instance.status != cancelled and _changed(
        instance, stored, MATCH_SCHEDULE_ATTRS, saved
    ):
        _notify_match_teams(instance, _rescheduled_verb(instance))
    values = _score_values(instance)
    if values is None or not all(v is not None for v in values):
        return
    if saved is not None and not saved.intersection(MATCH_SCORE_ATTRS):
        return
    if any(stored[attr] is None for attr in MATCH_SCORE_ATTRS):
        _notify_result(instance, _score_verb(instance, *values))


@receiver(score_recorded)
def score_recorded_handler(sender, match=None, **kwargs):
    if match is None:
        return
    _notify_result(
        match, _score_verb(match, kwargs.get("home_score"), kwargs.get("away_score"))
    )


@receiver(post_save, sender=Roster)
def roster_entry_added(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    ids = _team_member_ids(instance.team)
    # The signal has no actor. A captain's own roster row comes from creating
    # the team, so don't tell them they joined it (#276). Added players still hear.
    if instance.player_id == instance.team.captain_id:
        ids.discard(instance.player_id)
    _notify_ids(
        ids,
        f"{display_name(instance.player)} joined {instance.team}",
        reverse("teams:detail", args=[instance.team_id]),
    )


# Teams being deleted in this thread. Django sends every pre_delete of a
# cascade before it deletes rows, so the roster rows can check this set.
_deleting_teams = ContextVar("notifications_deleting_teams", default=frozenset())


@receiver(pre_delete, sender=Team, dispatch_uid="notify-team-pre-delete")
def team_pre_delete(sender, instance, **kwargs):
    _deleting_teams.set(_deleting_teams.get() | {instance.pk})


@receiver(post_delete, sender=Team, dispatch_uid="notify-team-post-delete")
def team_post_delete(sender, instance, **kwargs):
    _deleting_teams.set(_deleting_teams.get() - {instance.pk})


@receiver(post_delete, sender=Roster)
def roster_entry_removed(sender, instance, **kwargs):
    if instance.team_id in _deleting_teams.get():
        # The whole team is going (#272): nobody "left", and the link would 404.
        return
    try:
        team = instance.team
    except Team.DoesNotExist:
        # The team itself was deleted: there is no team page left to link.
        return
    ids = _team_member_ids(team) | {instance.player_id}
    _notify_ids(
        ids,
        f"{display_name(instance.player)} left {team}",
        reverse("teams:detail", args=[team.pk]),
    )


@receiver(role_changed, dispatch_uid="notify-role-changed")
def role_changed_handler(sender, user, role, granted, actor, **kwargs):
    """Tell only the user whose role changed (#261). The verb never has an email."""
    by = display_name(actor)
    link = ""
    if not granted:
        verb = f"{by} removed your {role} role."
    elif role == SCOREKEEPER_ROLE:
        verb = f"{by} made you a Scorekeeper. Your matches are on My matches."
        link = reverse("matches:mine")
    elif role == LEAGUE_ADMIN_ROLE:
        verb = f"{by} made you a League Admin."
        link = reverse("core:overview")
    else:
        return
    _notify_ids({user.pk}, verb, link)


@receiver(announcement_pinned, dispatch_uid="notify-announcement-pinned")
def announcement_pinned_handler(sender, conversation, by, **kwargs):
    """Tell the team, except the captain who pinned it."""
    team = conversation.team
    verb = f"{display_name(by)} pinned an announcement in {team.name} chat."
    link = reverse("chat:conversation", args=[conversation.pk])
    _notify_ids(_team_member_ids(team) - {by.pk}, verb, link)


@receiver(awards_granted, dispatch_uid="notify-awards-granted")
def awards_granted_handler(sender, awards, today, **kwargs):
    """One notification per new badge earned in the last week."""
    from .models import Notification

    if _muted.get():
        return
    since = today - NOTIFY_WITHIN
    Notification.objects.bulk_create(
        [
            Notification(
                recipient_id=award.player_id,
                verb=f"You earned the {award.badge.name} badge.",
                link=reverse("profiles:detail", args=[award.player_id]) + "#badges",
            )
            for award in awards
            if award.earned_on >= since
        ]
    )


@receiver(post_save, sender=Kudos, dispatch_uid="notify-kudos-received")
def kudos_received(sender, instance, created, **kwargs):
    """Tell the receiver who thanked them, and for what."""
    if not created:
        return
    tag = f" for {instance.get_tag_display().lower()}" if instance.tag else ""
    verb = f"{display_name(instance.giver)} gave you kudos{tag} in {instance.match}."
    _notify_ids(
        {instance.receiver_id},
        verb,
        reverse("matches:detail", args=[instance.match_id]),
    )


@receiver(captain_changed, dispatch_uid="notify-captain-changed")
def captain_changed_handler(sender, new_captain, former_captain, team, **kwargs):
    _notify_ids(
        {new_captain.pk},
        f"{display_name(former_captain)} made you captain of {team}.",
        reverse("teams:detail", args=[team.pk]),
    )


def _pickup_when(game):
    return date_format(timezone.localtime(game.starts_at), "D M j g:i A")


@receiver(pickup_signals.promoted, dispatch_uid="notify-pickup-promoted")
def pickup_promoted_handler(sender, game, user, **kwargs):
    """A spot opened and the first waitlisted player is now going (#381)."""
    _notify_ids(
        {user.pk},
        f"A spot opened: you're going to {game.title}, {_pickup_when(game)}.",
        reverse("pickup:detail", args=[game.pk]),
    )


@receiver(pickup_signals.cancelled, dispatch_uid="notify-pickup-cancelled")
def pickup_cancelled_handler(sender, game, user_ids, **kwargs):
    _notify_ids(
        user_ids,
        f"Cancelled: {game.title}, {_pickup_when(game)} at {game.facility}.",
        reverse("pickup:detail", args=[game.pk]),
    )
