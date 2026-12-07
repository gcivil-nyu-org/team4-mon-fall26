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
from collections import defaultdict
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.utils import timezone

from profiles.models import PlayerProfile
from teams.models import Team

from .models import Match, MatchAppearance, MVPVote, PlayerStat
from .schedule import scoring_event_types
from .standings import counted_matches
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


@dataclass
class SeasonMVP:
    player: object
    team: object
    awards: int  # Match MVP awards this season.


def season_mvps(season, now=None):
    """The players with the most Match MVP awards in the season, ties shared.

    Only matches whose vote has closed count, with the match page's winner
    rule. Players who opted out of leaderboards are left out. Eight queries
    at most, whatever the number of matches or votes.
    """
    now = now or timezone.now()
    matches = counted_matches().filter(season=season, ends_at__lt=now - VOTE_WINDOW)
    votes = defaultdict(list)
    for match_id, voter, nominee in MVPVote.objects.filter(
        match__in=matches
    ).values_list("match_id", "voter_id", "nominee_id"):
        votes[match_id].append((voter, nominee))
    if not votes:
        return []
    teams_by_match = defaultdict(dict)  # match -> {player: team}
    for match_id, player_id, team_id in MatchAppearance.objects.filter(
        match_id__in=votes
    ).values_list("match_id", "player_id", "team_id"):
        teams_by_match[match_id][player_id] = team_id
    sport_of = dict(
        Match.objects.filter(pk__in=votes).values_list("pk", "home_team__sport_id")
    )
    scoring = scoring_event_types(set(sport_of.values()))
    scoring_type = {
        match_id: scoring[sport].pk
        for match_id, sport in sport_of.items()
        if sport in scoring
    }
    scored = defaultdict(dict)  # match -> {player: scoring stat}
    for match_id, player_id, event_type_id, value in PlayerStat.objects.filter(
        match_id__in=votes, event_type__in=set(scoring_type.values())
    ).values_list("match_id", "player_id", "event_type_id", "value"):
        if scoring_type.get(match_id) == event_type_id:
            scored[match_id][player_id] = value
    users = get_user_model().objects.in_bulk(
        {pk for played in teams_by_match.values() for pk in played}
    )
    awards = defaultdict(int)  # (player, team) -> awards
    for match_id, match_votes in votes.items():
        played = teams_by_match[match_id]
        winner = best_nominee(
            counted_votes(match_votes, played), scored[match_id], users
        )
        if winner is not None:
            awards[(winner, played[winner])] += 1
    hidden = set(
        PlayerProfile.objects.filter(
            show_on_leaderboards=False, user_id__in={p for p, _ in awards}
        ).values_list("user_id", flat=True)
    )
    awards = {key: n for key, n in awards.items() if key[0] not in hidden}
    if not awards:
        return []
    most = max(awards.values())
    top = [key for key, n in awards.items() if n == most]
    team_objects = Team.objects.select_related("sport").in_bulk(
        {team for _, team in top}
    )
    return sorted(
        (SeasonMVP(users[player], team_objects[team], most) for player, team in top),
        key=lambda row: _name_key(row.player),
    )
