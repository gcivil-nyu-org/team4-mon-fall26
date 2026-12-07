from django import forms

from .models import SportsmanshipRating

CHOICES = [("", "Not rated")] + [(n, f"{n} of 5") for n in range(5, 0, -1)]


class TeamRatingForm(forms.Form):
    rating = forms.TypedChoiceField(
        choices=CHOICES, coerce=int, required=False, empty_value=None
    )
    note = forms.CharField(
        max_length=SportsmanshipRating._meta.get_field("note").max_length,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        label="Note (League Admins only)",
    )

    def __init__(self, *args, team, **kwargs):
        super().__init__(*args, **kwargs)
        self.team = team
        self.fields["rating"].label = f"{team.name}"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("note") and not cleaned.get("rating"):
            self.add_error("rating", "Choose a rating to go with the note.")
        return cleaned
