from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from equipe.models import MinistryFunction, TeamMember
from .models import Event, EventAssignment


class EventAssignmentFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if self.instance.status == Event.Status.CANCELLED:
            return
        occupied = set()
        for form in self.forms:
            data = form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            member = data.get("member")
            function = data.get("function")
            if not member or not function or data.get("status") == EventAssignment.Status.DECLINED:
                continue
            group = EventAssignment.exclusive_function_group(function.category)
            if not group:
                continue
            key = (member.user_id, group)
            if key in occupied:
                if function.category == MinistryFunction.Category.INSTRUMENT:
                    raise ValidationError(
                        "Um integrante não pode ser escalado em dois instrumentos no mesmo evento."
                    )
                raise ValidationError(
                    "Um integrante não pode acumular duas funções vocais ou de ministração no mesmo evento."
                )
            occupied.add(key)


class EventAssignmentInline(admin.TabularInline):

    model = EventAssignment
    formset = EventAssignmentFormSet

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
