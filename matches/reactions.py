from django.db.models import Count, Q

from .models import MatchReaction


def reaction_summary(match, user):
    """Return fixed reaction choices with counts and the viewer's selection."""
    counts = {
        row["kind"]: (row["total"], row["mine"])
        for row in MatchReaction.objects.filter(match=match)
        .values("kind")
        .annotate(total=Count("pk"), mine=Count("pk", filter=Q(user=user)))
    }
    return [
        {
            "kind": kind,
            "label": label,
            "count": counts.get(kind, (0, 0))[0],
            "selected": counts.get(kind, (0, 0))[1] > 0,
        }
        for kind, label in MatchReaction.Kind.choices
    ]
