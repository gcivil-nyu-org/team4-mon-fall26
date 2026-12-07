from django.contrib import admin

from .models import SportsmanshipRating


@admin.register(SportsmanshipRating)
class SportsmanshipRatingAdmin(admin.ModelAdmin):
    list_display = ("__str__", "rating", "rated_by", "updated_at")
    list_filter = ("rating",)
    raw_id_fields = ("match", "team", "rated_by")
