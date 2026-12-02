from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class SportsmanshipRating(models.Model):
    """One team's sportsmanship in one match, 1 to 5, from the match official.

    Only the season average is ever shown to players. The note is for League
    Admins only.
    """

    match = models.ForeignKey(
        "matches.Match", on_delete=models.CASCADE, related_name="sportsmanship"
    )
    team = models.ForeignKey(
        "teams.Team", on_delete=models.CASCADE, related_name="sportsmanship"
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    note = models.CharField(max_length=300, blank=True)
    rated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["match", "team"], name="one_rating_per_team_per_match"
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="sportsmanship_rating_1_to_5",
            ),
        ]

    def __str__(self):
        return f"{self.team} in {self.match}: {self.rating}/5"
