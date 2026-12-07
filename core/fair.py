from base64 import b64encode

import qrcode
import qrcode.image.svg
from django.shortcuts import render
from django.urls import reverse

from teams.models import Season, Sport
from teams.season_rules import SeasonAction, SeasonState


def fair(request):
    """Public fair page with free-agent seasons and a self-hosted QR code."""
    seasons = list(
        Season.objects.allowing(SeasonAction.REQUEST_FREE_AGENT)
        .select_related("sport")
        .order_by("start_date", "name", "pk")
    )
    by_sport = {}
    all_sport_seasons = []
    for season in seasons:
        row = {
            "season": season,
            "is_active": season.state == SeasonState.ACTIVE,
        }
        if season.sport_id:
            by_sport.setdefault(season.sport_id, []).append(row)
        else:
            all_sport_seasons.append(row)

    sports = [
        {"sport": sport, "seasons": by_sport.get(sport.pk, [])}
        for sport in Sport.objects.order_by("name")
    ]
    fair_url = request.build_absolute_uri(reverse("core:fair"))
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=5,
        border=4,
        image_factory=qrcode.image.svg.SvgPathImage,
    )
    qr.add_data(fair_url)
    qr.make(fit=True)
    svg = qr.make_image().to_string(encoding="unicode")
    qr_data = b64encode(svg.encode("utf-8")).decode("ascii")

    return render(
        request,
        "core/fair.html",
        {
            "sports": sports,
            "all_sport_seasons": all_sport_seasons,
            "has_eligible_seasons": bool(seasons),
            "fair_url": fair_url,
            "qr_data_uri": f"data:image/svg+xml;base64,{qr_data}",
        },
    )
