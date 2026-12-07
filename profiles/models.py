from django.conf import settings
from django.db import models

from core.names import display_name


class PlayerProfile(models.Model):
    """One row per user. Holds the NYU identifiers the user edits on their profile."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="player_profile",
    )
    # Not unique: PlayNYU can't check whose N number it is, so one user's entry
    # must not block another's (#304). Only the owner sees it.
    n_number = models.CharField("N number", max_length=9, null=True, blank=True)
    # Nullable so profiles that haven't been filled in yet don't clash on uniqueness.
    net_id = models.CharField(
        "NetID",
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        error_messages={"unique": "This NetID is already used by another account."},
    )
    # Off leaves the player out of the player leaderboards (#311).
    show_on_leaderboards = models.BooleanField(
        "Show me on leaderboards",
        default=True,
        help_text="Untick to leave your name out of the player leaderboards.",
    )

    def __str__(self):
        return f"Profile of {display_name(self.user)}"


class Kudos(models.Model):
    """One player's thanks to a teammate who played with them in one match.

    One per giver per match. Both players appeared for the same team.
    """

    class Tag(models.TextChoices):
        HUSTLE = "hustle", "Hustle"
        DEFENCE = "defence", "Great defence"
        TEAMWORK = "teamwork", "Teamwork"
        LEADERSHIP = "leadership", "Leadership"
        SPORTSMANSHIP = "sportsmanship", "Sportsmanship"

    match = models.ForeignKey(
        "matches.Match", on_delete=models.CASCADE, related_name="kudos"
    )
    team = models.ForeignKey(
        "teams.Team", on_delete=models.CASCADE, related_name="kudos"
    )
    giver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kudos_given",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kudos_received",
    )
    tag = models.CharField(max_length=20, choices=Tag.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "kudos"
        constraints = [
            models.UniqueConstraint(
                fields=["match", "giver"], name="one_kudos_per_giver_per_match"
            ),
            models.CheckConstraint(
                condition=~models.Q(giver=models.F("receiver")),
                name="kudos_not_to_self",
            ),
        ]

    def __str__(self):
        return (
            f"{display_name(self.giver)} to {display_name(self.receiver)} "
            f"in {self.match}"
        )
