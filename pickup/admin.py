from django.contrib import admin

from .models import PickupGame, PickupRSVP


@admin.register(PickupGame)
class PickupGameAdmin(admin.ModelAdmin):
    list_display = ("__str__", "starts_at", "capacity", "is_cancelled")
    list_filter = ("is_cancelled", "sport")
    raw_id_fields = ("host",)


@admin.register(PickupRSVP)
class PickupRSVPAdmin(admin.ModelAdmin):
    list_display = ("__str__", "created_at")
    raw_id_fields = ("game", "user")
