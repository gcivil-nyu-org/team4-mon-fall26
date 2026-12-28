from django import forms

from .inbox import reachable_users
from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["body"]
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "rows": 2,
                    "maxlength": Message.MAX_BODY_LENGTH,
                    "placeholder": "Write a message…",
                }
            ),
        }
        labels = {"body": "New message"}
        help_texts = {
            "body": f"Up to {Message.MAX_BODY_LENGTH} characters.",
        }

    def clean_body(self):
        body = (self.cleaned_data.get("body") or "").strip()
        if not body:
            raise forms.ValidationError("Write a message before sending.")
        return body


class NewConversationForm(forms.Form):
    """One to fifteen reachable people, plus an optional group name."""

    title = forms.CharField(max_length=80, required=False, label="Group name")

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        people, invalid = selected_people(self.user, self.data, ignore_self=True)
        if invalid:
            raise forms.ValidationError("You can't message this person.")
        if not 1 <= len(people) <= 15:
            raise forms.ValidationError("Choose between 1 and 15 people.")
        cleaned["people"] = people
        return cleaned


def selected_people(user, data, *, ignore_self=False):
    """Keep reachable picks in selection order, even when other picks are invalid."""
    ids = {}
    invalid = False
    values = data.getlist("to") if hasattr(data, "getlist") else ()
    for raw in values:
        try:
            pk = int(raw)
        except (TypeError, ValueError):
            invalid = True
            continue
        if ignore_self and pk == user.pk:
            continue
        # Out-of-range integers cannot be bound as database IDs.
        if not -(2**63) <= pk < 2**63:
            invalid = True
            continue
        ids[pk] = None
    people = reachable_users(user).in_bulk(list(ids))
    chosen = [people[pk] for pk in ids if pk in people]
    return chosen, invalid or len(chosen) != len(ids)
