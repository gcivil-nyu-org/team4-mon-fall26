"""Match creation shared by the demo and class league commands."""

from facilities.models import Facility
from matches.models import Match


def active_facilities(sport):
    active = Facility.objects.filter(is_active=True)
    return list(active.filter(sports=sport)) or list(active)


def seed_match(season, home, away, facilities, slot, window, score):
    """Rotate venues by slot, leaving conflicts to normal validation if all are busy."""
    starts_at, ends_at = window
    start = slot % len(facilities)
    for facility in facilities[start:] + facilities[:start]:
        if not Match.objects.overlapping(facility, starts_at, ends_at).exists():
            break
    else:
        facility = facilities[start]
    match = Match(
        season=season,
        home_team=home,
        away_team=away,
        facility=facility,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    if score is not None:
        match.home_score, match.away_score = score
    match.validate_schedulable()
    match.full_clean()
    match.save()
    return match
