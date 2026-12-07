"""Pickup events that notifications/signals.py turns into notices (#381)."""

from django.dispatch import Signal

promoted = Signal()
"""Sent with ``game=`` and ``user=``: a waitlisted player is now going."""

cancelled = Signal()
"""Sent with ``game=``, ``user_ids=`` and ``by=``: a League Admin cancelled."""
