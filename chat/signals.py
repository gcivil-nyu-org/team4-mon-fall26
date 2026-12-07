"""Keep a team chat next to every team, and announce pinned messages."""

from django.db.models.signals import post_save
from django.dispatch import Signal, receiver

from teams.models import Team

from .models import Conversation

# Sent when a captain pins a message, with conversation= and by= (the captain).
# The notifications app tells the rest of the team.
announcement_pinned = Signal()


@receiver(post_save, sender=Team, dispatch_uid="chat.make_team_conversation")
def make_team_conversation(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        Conversation.for_team(instance)
