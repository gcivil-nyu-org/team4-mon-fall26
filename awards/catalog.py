"""The badge catalog. Each code has one rule in rules.py.

The text lives here, not in the database, because the rules live in code.
"""

from dataclasses import dataclass

MATCH = "match"  # Earned in one match; can be earned again.
SEASON = "season"  # Earned once per season.
CAREER = "career"  # Earned once.


@dataclass(frozen=True)
class Badge:
    code: str
    name: str
    description: str
    icon: str  # A Tabler icon class.
    scope: str


BADGES = [
    Badge(
        "first-score",
        "First of many",
        "Score for the first time.",
        "ti-sparkles",
        CAREER,
    ),
    Badge(
        "hat-trick",
        "Hat trick",
        "Score 3 or more goals in one match.",
        "ti-ball-football",
        MATCH,
    ),
    Badge(
        "clean-sheet",
        "Clean sheet",
        "Play in a win where the other team didn't score.",
        "ti-shield-check",
        MATCH,
    ),
    Badge(
        "comeback",
        "Comeback",
        "Win after your team trailed going into the last period.",
        "ti-arrow-back-up",
        MATCH,
    ),
    Badge(
        "overtime-hero",
        "Overtime hero",
        "Win a match that went to overtime.",
        "ti-clock-bolt",
        MATCH,
    ),
    Badge(
        "ever-present",
        "Ever-present",
        "Play 10 of your team's matches in a row.",
        "ti-calendar-check",
        CAREER,
    ),
    Badge(
        "multi-sport",
        "Multi-sport",
        "Play for teams in 3 different sports.",
        "ti-layout-grid",
        CAREER,
    ),
    Badge(
        "veteran",
        "Veteran",
        "Play in 3 different semesters.",
        "ti-medal",
        CAREER,
    ),
    Badge(
        "captains-armband",
        "Captain's armband",
        "Captain a team through 5 matches with a final score.",
        "ti-star",
        SEASON,
    ),
    Badge(
        "iron-player",
        "Iron player",
        "Play every match of a finished season, at least 5.",
        "ti-barbell",
        SEASON,
    ),
    Badge(
        "unbeaten",
        "Unbeaten",
        "Finish a season without a loss, after at least 5 matches.",
        "ti-flame",
        SEASON,
    ),
    Badge(
        "champion",
        "Champion",
        "Finish a season top of the standings.",
        "ti-trophy",
        SEASON,
    ),
]

BY_CODE = {badge.code: badge for badge in BADGES}
CODE_CHOICES = [(badge.code, badge.name) for badge in BADGES]
