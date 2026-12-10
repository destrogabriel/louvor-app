"""Server-side filters for the existing, permission-scoped member directory."""
from django import forms
from django.shortcuts import render

from equipe.models import MinistryFunction, Team, TeamMember
from equipe.permissions import teams_for
from igrejas.models import Church

from .list_pagination import paginate_members


class ChurchChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, church):
        return church.name


class TeamChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, team):
        return f"{team.name} - {team.church.name}"


class FunctionChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, function):
        suffix = "" if function.is_active else " - inativa"
        return f"{function.name} ({function.get_category_display()}){suffix}"


class MemberFilterForm(forms.Form):
    church = ChurchChoiceField(
        label="Igreja", queryset=Church.objects.none(), required=False,
        empty_label="Todas as igrejas",
    )
    team = TeamChoiceField(
        label="Equipe", queryset=Team.objects.none(), required=False,
        empty_label="Todas as equipes",
    )
    category = forms.ChoiceField(label="Categoria", required=False)
    function = FunctionChoiceField(
        label="Função", queryset=MinistryFunction.objects.none(), required=False,
        empty_label="Todas as funções",
    )
    status = forms.ChoiceField(
        label="Situação do vínculo", required=False,
        choices=[("", "Todas as situações"), ("active", "Ativo"), ("inactive", "Inativo")],
    )

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        visible_teams = teams_for(actor, leaders_only=True)
        self.fields["church"].queryset = Church.objects.filter(
            pk__in=visible_teams.values("church_id")
        ).order_by("name", "pk")
        self.fields["team"].queryset = visible_teams.select_related("church").order_by(
            "church__name", "name", "pk"
        )
        self.fields["category"].choices = [
            ("", "Todas as categorias"),
            *MinistryFunction._meta.get_field("category").flatchoices,
        ]
        self.fields["function"].queryset = MinistryFunction.objects.filter(
            pk__in=TeamMember.objects.filter(team__in=visible_teams).values("functions__pk")
        ).order_by("category", "name", "pk")

    def clean(self):
        data = super().clean()
        church = data.get("church")
        team = data.get("team")
        category = data.get("category")
        function = data.get("function")
        if church and team and team.church_id != church.pk:
            self.add_error("team", "Selecione uma equipe da igreja escolhida.")
        if category and function and function.category != category:
            self.add_error("function", "Selecione uma função da categoria escolhida.")
        return data


def apply_member_filters(members, form):
    # Always narrow the original queryset. Never replace its permission scope.
    if not form.is_valid():
        return members.none()
    data = form.cleaned_data
    filters = {}
    if data.get("church"):
        filters["team__church_id"] = data["church"].pk
    if data.get("team"):
        filters["team_id"] = data["team"].pk
    if data.get("category"):
        filters["functions__category"] = data["category"]
    if data.get("function"):
        filters["functions__pk"] = data["function"].pk
    if data.get("status"):
        filters["is_active"] = data["status"] == "active"
    # A single filter call makes function and category match the same function.
    # DISTINCT avoids duplicated memberships when several functions match.
    return members.filter(**filters).distinct() if filters else members


def render_member_list(request, template_name, context):
    """Drop-in replacement for render() ONLY in the existing member_list view.

    The existing view still owns authorization, search and management context.
    """
    context = dict(context)
    form = MemberFilterForm(request.GET, actor=request.user)
    members = context["members"]
    # Accommodate an older view that materializes its authorized memberships.
    if not hasattr(members, "filter"):
        members = TeamMember.objects.filter(pk__in=[member.pk for member in members])
    members = apply_member_filters(members, form)
    context["members"], page_context = paginate_members(request, members)
    context.update(page_context)
    context["member_filters"] = form
    return render(request, template_name, context)
