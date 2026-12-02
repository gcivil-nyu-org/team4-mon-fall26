"""An iCalendar (.ics) file of a player's upcoming matches (RFC 5545).

Written by hand: the format is plain text, and a library would be a new
dependency for one file. Cancelled matches are left out.
"""

import datetime

from django.utils import timezone

PRODID = "-//PlayNYU//Matches//EN"


def _escape(text):
    """Escape a TEXT value: backslash, semicolon, comma and newlines."""
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line):
    """Fold a content line at 75 octets, as RFC 5545 asks."""
    data = line.encode("utf-8")
    if len(data) <= 75:
        return line
    parts, chunk = [], b""
    for char in line:
        encoded = char.encode("utf-8")
        limit = 75 if not parts else 74  # A folded line starts with a space.
        if len(chunk) + len(encoded) > limit:
            parts.append(chunk.decode("utf-8"))
            chunk = b""
        chunk += encoded
    parts.append(chunk.decode("utf-8"))
    return "\r\n ".join(parts)


def _utc(moment):
    return moment.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")


def match_calendar(matches, host, now=None):
    """The .ics text for these matches. host names the site in each UID."""
    stamp = _utc(now or timezone.now())
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:PlayNYU matches",
    ]
    for match in matches:
        if match.is_cancelled:
            continue
        facility = match.facility
        location = ", ".join(part for part in (facility.name, facility.address) if part)
        lines += [
            "BEGIN:VEVENT",
            f"UID:match-{match.pk}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(match.starts_at)}",
            f"DTEND:{_utc(match.ends_at)}",
            f"SUMMARY:{_escape(f'{match.home_team.name} vs {match.away_team.name}')}",
            f"LOCATION:{_escape(location)}",
            # The sport is already loaded with the teams; the season isn't.
            f"DESCRIPTION:{_escape(f'{match.home_team.sport.name} · PlayNYU')}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
