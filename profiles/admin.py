from django.contrib import admin

from .models import Kudos, PlayerProfile


@admin.register(PlayerProfile)
class PlayerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "net_id", "n_number")
    search_fields = ("user__email", "net_id", "n_number")


@admin.register(Kudos)
class KudosAdmin(admin.ModelAdmin):
    list_display = ("__str__", "tag", "created_at")
    list_filter = ("tag",)
