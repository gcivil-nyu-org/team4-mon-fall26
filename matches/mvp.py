"""Match MVP: the players who played vote for the best opponent (#368).

Who votes: a player with an appearance in a match that has a result. They pick
one player who appeared for the other team. No self-votes and no teammates, so
a team can't vote as a block for its own star.

When: from the result until 48 hours after the match ends. A player can change
the vote until then.

The result: after voting closes, with at least 3 counted votes, the player
with the most votes is the Match MVP. A tie goes to the higher scoring stat in
the match, then by name. Vote counts are never shown.

A vote counts only while both players still have appearances on opposite
teams. A score-sheet edit that removes an appearance drops its votes.
"""

import datetime
from dataclasses import dataclass

from django.utils import timezone

from .models import MatchAppearance, MVPVote
from .stats import _name_key

VOTE_WINDOW = datetime.timedelta(hours=48)
MIN_VOTES = 3


@dataclass
class MVPResult:
    player: object
    team: object


def closes_at(match):
    return match.ends_at + VOTE_WINDOW


def can_vote_on(match, now=None):
    """Voting is open: a counted result, and inside the window."""
    if not match.has_result or match.is_cancelled:
        return False
    return (now or timezone.now()) <= closes_at(match)


def appearance_teams(sheets):
    """player pk -> the index of the sheet they played for. No query."""
    return {
        row.player.pk: index
        for index, sheet in enumerate(sheets)
        for row in sheet.rows
        if row.played
    }


def counted_votes(votes, played):
    """The (voter_id, nominee_id) pairs where both played, on opposite teams."""
    return [
        (voter, nominee)
        for voter, nominee in votes
        if voter in played and nominee in played and played[voter] != played[nominee]
    ]


def best_nominee(votes, scored, users):
    """The winning nominee's pk for counted votes, or None under MIN_VOTES.

    Most votes, then the higher scoring stat (`scored`: pk -> value), then
    name (`users`: pk -> user). The match page and the season tally share it.
    """
    if len(votes) < MIN_VOTES:
        return None
    tally = {}
    for _, nominee in votes:
        tally[nominee] = tally.get(nominee, 0) + 1
    return min(
        tally,
        key=lambda pk: (-tally[pk], -scored.get(pk, 0), *_name_key(users[pk])),
    )


def pick_winner(sheets, votes, scoring=None):
    """The MVPResult for counted votes, or None under MIN_VOTES."""
    rows = {row.player.pk: (row, sheet.team) for sheet in sheets for row in sheet.rows}
    scored = {
        pk: row.stats.get(scoring.pk, 0) if scoring is not None else 0
        for pk, (row, _) in rows.items()
    }
    best = best_nominee(
        votes, scored, {pk: row.player for pk, (row, _) in rows.items()}
    )
    return MVPResult(rows[best][0].player, rows[best][1]) if best is not None else None


def mvp_context(match, user, sheets, scoring=None, now=None):
    """What the match page shows about the MVP vote, or {} when nothing.

    One query for the votes, and none when the match has no result.
    """
    if not match.has_result or match.is_cancelled:
        return {}
    played = appearance_teams(sheets)
    if not played:
        return {}
    votes = counted_votes(
        MVPVote.objects.filter(match=match).values_list("voter_id", "nominee_id"),
        played,
    )
    now = now or timezone.now()
    if can_vote_on(match, now):
        if user.pk not in played:
            return {}
        opponents = sheets[1 - played[user.pk]]
        choices = [row.player for row in opponents.rows if row.played]
        if not choices:
            return {}
        return {
            "mvp_open": True,
            "mvp_closes_at": closes_at(match),
            "mvp_team": opponents.team,
            "mvp_choices": choices,
            "mvp_mine": next(
                (nominee for voter, nominee in votes if voter == user.pk), None
            ),
        }
    winner = pick_winner(sheets, votes, scoring)
    return {"mvp_winner": winner} if winner else {}


def valid_nominee(match, voter, nominee_id):
    """The voter's opponent with this pk who played, or None. Two queries."""
    mine = (
        MatchAppearance.objects.filter(match=match, player=voter)
        .values_list("team_id", flat=True)
        .first()
    )
    if mine is None:
        return None
    appearance = (
        MatchAppearance.objects.filter(match=match, player_id=nominee_id)
        .exclude(team_id=mine)
        .select_related("player")
        .first()
    )
    return appearance.player if appearance else None
