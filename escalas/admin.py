from django.contrib import admin
from equipe.models import TeamMember
from .models import Event, EventAssignment


class EventAssignmentInline(admin.TabularInline):

    model = EventAssignment

    extra = 1

    fields = (
        "member",
        "function",
        "status",
        "notes"
    )

    verbose_name = "Integrante escalado"
    verbose_name_plural = "Escala do evento"

    def get_formset(self, request, obj=None, **kwargs):

        formset = super().get_formset(
            request, obj, **kwargs
        )

        if obj:
            formset.form.base_fields[
                "member"
            ].queryset = TeamMember.objects.filter(
                team__in=[team.pk for team in obj.participating_teams]
            )

        return formset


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

    inlines = [EventAssignmentInline]

    def get_inlines(self, request, obj=None):
        if obj is None:
            return []
        return self.inlines

    def get_readonly_fields(self, request, obj=None):
        if obj:
            if obj.assignments.exists() or obj.is_published:
                return ("team", "additional_teams", "start_at", "end_at")
            return ("team", "additional_teams")
        return ("additional_teams",)