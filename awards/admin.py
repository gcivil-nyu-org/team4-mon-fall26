from django.contrib import admin

from .models import PlayerAward


@admin.register(PlayerAward)
class PlayerAwardAdmin(admin.ModelAdmin):
    list_display = ("__str__", "code", "earned_on", "match", "season")
    list_filter = ("code",)
    raw_id_fields = ("player", "match", "season", "team")
