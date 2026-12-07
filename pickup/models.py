"""Pickup games: drop-in sessions with RSVP and a waitlist (#381).

No team needed. League Admins create games (the liability note in
docs/IDEAS.md). Who is going and who waits comes from join order, first come
first served, so leaving promotes the next player with no stored status.
"""

from django.conf import settings
from django.db import models

from core.names import display_name

MIN_CAPACITY = 2
MAX_CAPACITY = 50


class PickupGame(models.Model):
    sport = models.ForeignKey(
        "teams.Sport",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pickup_games",
        help_text="Leave empty for an open gym of any sport.",
    )
    facility = models.ForeignKey(
        "facilities.Facility", on_delete=models.PROTECT, related_name="pickup_games"
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField()
    note = models.CharField(max_length=200, blank=True, default="")
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="hosted_pickup_games",
    )
    is_cancelled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at")),
                name="pickup_ends_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__gte=MIN_CAPACITY)
                & models.Q(capacity__lte=MAX_CAPACITY),
                name="pickup_capacity_range",
            ),
        ]

    @property
    def title(self):
        return f"{self.sport.name if self.sport else 'Open gym'} pickup"

    def __str__(self):
        return f"{self.title} at {self.facility}"


class PickupRSVP(models.Model):
    game = models.ForeignKey(PickupGame, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pickup_rsvps",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "pickup RSVP"
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["game", "user"], name="unique_pickup_rsvp")
        ]

    def __str__(self):
        return f"{display_name(self.user)} for {self.game}"
