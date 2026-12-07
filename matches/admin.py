from django.contrib import admin

from .models import (
    Match,
    MatchAppearance,
    MatchAvailability,
    MatchComment,
    MatchPeriodScore,
    MVPVote,
    Pick,
    PlayerStat,
)

admin.site.register(MatchPeriodScore)
admin.site.register(PlayerStat)
admin.site.register(MatchAppearance)


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("__str__", "season", "facility", "starts_at", "status")
    list_filter = ("status", "season")
    search_fields = ("home_team__name", "away_team__name", "facility__name")


@admin.register(MatchComment)
class MatchCommentAdmin(admin.ModelAdmin):
    list_display = ("__str__", "created_at", "is_flagged")
    list_filter = ("is_flagged",)


@admin.register(MatchAvailability)
class MatchAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("__str__", "team", "status", "updated_at")
    list_filter = ("status",)


@admin.register(MVPVote)
class MVPVoteAdmin(admin.ModelAdmin):
    list_display = ("__str__", "updated_at")
    raw_id_fields = ("match", "voter", "nominee")


@admin.register(Pick)
class PickAdmin(admin.ModelAdmin):
    list_display = ("__str__", "choice", "updated_at")
    list_filter = ("choice",)
    raw_id_fields = ("match", "user")
