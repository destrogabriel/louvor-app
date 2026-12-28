"""Server-side filters for the existing, permission-scoped member directory."""
from django import forms
from django.shortcuts import render, redirect
from django.db.models import Q, Exists, OuterRef
from django.urls import reverse

from equipe.models import MinistryFunction, Team, TeamMember
from equipe.permissions import teams_for
from escalas.team_roles import team_categories
from igrejas.models import Church
from usuarios.models import MemberProfilePhoto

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
        choices=[("active", "Ativos"), ("inactive", "Inativos"), ("all", "Todos"), ("", "Todos (legado)")],
    )

    def __init__(self, *args, actor, visible_teams=None, **kwargs):
        super().__init__(*args, **kwargs)
        if visible_teams is None:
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
            pk__in=TeamMember.objects.filter(team__in=visible_teams, removed_at__isnull=True).values("functions__pk")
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
    status = data.get("status")
    if status == "active":
        members = members.filter(is_active=True, user__is_active=True)
    elif status == "inactive":
        members = members.filter(Q(is_active=False) | Q(user__is_active=False))
    # A single filter call makes function and category match the same function.
    # DISTINCT avoids duplicated memberships when several functions match.
    return members.filter(**filters).distinct() if filters else members


def render_member_list(request, template_name, context):
    """Drop-in replacement for render() ONLY in the existing member_list view.

    The existing view still owns authorization, search and management context.
    """
    context = dict(context)
    params = request.GET.copy()
    if "status" not in params:
        params["status"] = "active"
    elif params["status"] == "":
        params["status"] = "all"  # compatibility with explicit legacy URLs
    form = MemberFilterForm(params, actor=request.user, visible_teams=context["managed_teams"])
    members = context["members"]
    # Accommodate an older view that materializes its authorized memberships.
    if not hasattr(members, "filter"):
        members = TeamMember.objects.filter(pk__in=[member.pk for member in members])
    members = apply_member_filters(members, form)
    context["members"], page_context = paginate_members(request, members)
    context["members"] = context["members"].annotate(has_profile_photo=Exists(
        MemberProfilePhoto.objects.filter(user_id=OuterRef("user_id"))
    ))
    context.update(page_context)
    context["member_filters"] = form
    # Only send role IDs that already appear in this manager's directory.
    scope = {team.pk: team_categories(team.pk, team.church) for team in context["managed_teams"]}
    choices = {team_id: {} for team_id in scope}
    links = TeamMember.objects.filter(
        team_id__in=scope, removed_at__isnull=True, functions__isnull=False
    ).order_by().values_list("team_id", "functions__pk", "functions__category").distinct()
    for team_id, role_id, category in links:
        if not scope[team_id] or category in scope[team_id]:
            choices[team_id][role_id] = category
    context["member_role_choices"] = choices
    context["member_status"] = params.get("status") if params.get("status") in ("active", "inactive", "all") else "active"
    context["member_status_tabs"] = []
    for value, label in (("active", "Ativos"), ("inactive", "Inativos"), ("all", "Todos")):
        tab_params = member_list_params(request)
        tab_params.pop("page", None)
        tab_params["status"] = value
        context["member_status_tabs"].append({
            "value": value, "label": label, "query": tab_params.urlencode(),
        })
    context["advanced_filters_open"] = any(params.get(key) for key in ("church", "team", "category", "function")) or bool(form.errors)
    context["member_return_search"] = member_return_query(request)
    return render(request, template_name, context)


# Only list filter parameters travel back from detail/edit screens. No arbitrary
# return URL, no authorization decisions based on these parameters.
def member_list_params(request):
    params = request.GET.copy()
    for key in list(params):
        if key not in {"q", "church", "team", "category", "function", "status", "page"}:
            params.pop(key)
        else:
            params.setlist(key, [params[key][:100]])
    return params


def member_return_query(request):
    query = member_list_params(request).urlencode()
    return "?" + query if query else ""


def redirect_member_list(request):
    return redirect(reverse("painel:member_list") + member_return_query(request))
