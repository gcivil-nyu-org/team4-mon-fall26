from django.conf import settings
from django.db import models
from django.db.models import Q

from core.names import display_name

from .catalog import BY_CODE, CODE_CHOICES


class PlayerAward(models.Model):
    """One badge earned by one player. grant_awards adds and removes these.

    A match badge keeps its match, a season badge its season, and a career
    badge neither. earned_on is the day of the match that earned it.
    """

    code = models.CharField(max_length=30, choices=CODE_CHOICES)
    player = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="awards"
    )
    match = models.ForeignKey(
        "matches.Match", null=True, blank=True, on_delete=models.CASCADE
    )
    season = models.ForeignKey(
        "teams.Season", null=True, blank=True, on_delete=models.CASCADE
    )
    team = models.ForeignKey(
        "teams.Team", null=True, blank=True, on_delete=models.SET_NULL
    )
    earned_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-earned_on", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["code", "player", "match"],
                condition=Q(match__isnull=False),
                name="unique_award_per_match",
            ),
            models.UniqueConstraint(
                fields=["code", "player", "season"],
                condition=Q(match__isnull=True, season__isnull=False),
                name="unique_award_per_season",
            ),
            models.UniqueConstraint(
                fields=["code", "player"],
                condition=Q(match__isnull=True, season__isnull=True),
                name="unique_career_award",
            ),
        ]

    @property
    def badge(self):
        return BY_CODE[self.code]

    @property
    def key(self):
        return (self.code, self.player_id, self.match_id, self.season_id)

    def __str__(self):
        return f"{display_name(self.player)}: {self.badge.name}"
