from django.contrib import admin
from .models import (
    Team,
    MinistryFunction,
    TeamMember,
    Unavailability
)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "church", "is_active")
    search_fields = ("name", "church__name")
    list_filter = ("church", "is_active")

    def get_readonly_fields(self, request, obj=None):
        return ("church",) if obj else ()


@admin.register(MinistryFunction)
class MinistryFunctionAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "is_active")
    search_fields = ("name",)
    list_filter = ("category", "is_active")


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "team",
        "access_level",
        "is_active",
        "removed_at",
    )

    readonly_fields = ("removed_at",)

    def save_model(self, request, obj, form, change):
        if obj.is_active:
            obj.removed_at = None
        super().save_model(request, obj, form, change)

    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "team__name"
    )

    list_filter = (
        "team",
        "access_level",
        "is_active"
    )

    filter_horizontal = ("functions",)

@admin.register(Unavailability)
class UnavailabilityAdmin(admin.ModelAdmin):

    list_display = (
        "member",
        "start_date",
        "end_date",
        "shift",
        "team_only",
    )

    list_filter = (
        "member__team",
        "shift",
        "start_date"
    )

    search_fields = (
        "member__user__username",
        "member__user__first_name",
        "member__user__last_name"
    )