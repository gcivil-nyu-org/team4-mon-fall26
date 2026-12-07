from django import forms
from django.utils import timezone

from facilities.models import Facility
from matches.forms import DateTimeLocalInput
from matches.models import Match

from .models import MAX_CAPACITY, MIN_CAPACITY, PickupGame


class PickupGameForm(forms.ModelForm):
    """A League Admin creates a pickup game (#381)."""

    class Meta:
        model = PickupGame
        fields = ["sport", "facility", "starts_at", "ends_at", "capacity", "note"]
        labels = {"starts_at": "Starts", "ends_at": "Ends", "sport": "Sport"}
        widgets = {"starts_at": DateTimeLocalInput(), "ends_at": DateTimeLocalInput()}
        help_texts = {
            "starts_at": "New York time.",
            "capacity": f"Players who can go, {MIN_CAPACITY} to {MAX_CAPACITY}. "
            "The rest join a waitlist.",
            "note": 'Optional, for example "Bring a light and a dark shirt".',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["facility"].queryset = Facility.objects.filter(
            is_active=True
        ).order_by("name")
        self.fields["sport"].empty_label = "Any sport (open gym)"
        self.fields["capacity"].min_value = MIN_CAPACITY
        self.fields["capacity"].max_value = MAX_CAPACITY
        self.fields["capacity"].widget.attrs.update(min=MIN_CAPACITY, max=MAX_CAPACITY)

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if not MIN_CAPACITY <= capacity <= MAX_CAPACITY:
            raise forms.ValidationError(
                f"Choose {MIN_CAPACITY} to {MAX_CAPACITY} players."
            )
        return capacity

    def clean(self):
        cleaned = super().clean()
        starts_at, ends_at = cleaned.get("starts_at"), cleaned.get("ends_at")
        facility = cleaned.get("facility")
        if starts_at and ends_at:
            if ends_at <= starts_at:
                self.add_error("ends_at", "The game must end after it starts.")
            elif starts_at <= timezone.now():
                self.add_error("starts_at", "Pick a time in the future.")
            elif (
                facility
                and Match.objects.overlapping(facility, starts_at, ends_at).exists()
            ):
                self.add_error(
                    "starts_at",
                    f"A league match uses {facility.name} at this time.",
                )
        return cleaned
