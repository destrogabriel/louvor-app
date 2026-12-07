from django.contrib import admin
from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "team",
        "event_type",
        "start_at",
        "end_at",
        "status"
    )

    list_filter = (
        "event_type",
        "status",
        "team"
    )

    search_fields = (
        "title",
        "team__name",
        "location"
    )

    date_hierarchy = "start_at"

    list_select_related = ("team",)