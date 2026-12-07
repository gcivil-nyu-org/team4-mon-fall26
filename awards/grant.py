"""Bring PlayerAward rows in line with the rules: add new, remove stale."""

import datetime

from django.db import transaction
from django.dispatch import Signal

from .models import PlayerAward
from .rules import compute_grants

# Sent after new awards are saved, with awards= (the new PlayerAward rows)
# and today=. The notifications app tells each player about recent ones.
awards_granted = Signal()

# Only awards earned this recently notify, so a first run on old results
# doesn't flood everyone's bell.
NOTIFY_WITHIN = datetime.timedelta(days=7)


def sync_awards(today, dry_run=False, notify=True):
    """Add the awards the rules give and remove the ones they no longer give.

    A score correction can take an award away; that sends no notification.
    Returns (added, removed) as lists, saved unless dry_run.
    """
    wanted = {grant.key: grant for grant in compute_grants()}
    existing = {award.key: award for award in PlayerAward.objects.all()}
    added = [
        PlayerAward(
            code=grant.code,
            player_id=grant.player_id,
            match_id=grant.match_id,
            season_id=grant.season_id,
            team_id=grant.team_id,
            earned_on=grant.earned_on,
        )
        for key, grant in wanted.items()
        if key not in existing
    ]
    removed = [award for key, award in existing.items() if key not in wanted]
    if dry_run:
        return added, removed
    with transaction.atomic():
        if removed:
            PlayerAward.objects.filter(pk__in=[a.pk for a in removed]).delete()
        added = PlayerAward.objects.bulk_create(added)
    if notify and added:
        awards_granted.send(sender=PlayerAward, awards=added, today=today)
    return added, removed
