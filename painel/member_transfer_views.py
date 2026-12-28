"""Manage team memberships without rewriting historical assignments."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from .member_filters import member_return_query
from django.views.decorators.http import require_http_methods

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment, WeeklyRotation, LeaderBasePreference
from escalas.leader_bases import base_leaders, rotation_exclusions
from escalas.team_roles import team_functions


def manageable_sources(user, operation):
    # Only administrators may extend leadership to a second team, and only
    # through linking. Moving/deactivating leadership remains out of scope.
    roles = [TeamMember.AccessLevel.MEMBER]
    if user.is_superuser and operation == "link":
        roles.append(TeamMember.AccessLevel.LEADER)
    return TeamMember.objects.filter(
        team__in=teams_for(user, leaders_only=True),
        access_level__in=roles,
        removed_at__isnull=True,
        is_active=True,
        user__is_active=True,
    ).select_related("user", "team__church")


def destination_teams(actor, source, operation):
    memberships = TeamMember.objects.filter(user_id=source.user_id)
    excluded = memberships.exclude(access_level=TeamMember.AccessLevel.MEMBER)
    if operation == "link" and source.access_level == TeamMember.AccessLevel.LEADER:
        # Never implicitly promote or restore an existing destination. Its
        # access level, functions and history remain under the admin editor.
        excluded = memberships
    elif operation == "link":
        excluded = memberships.filter(
            Q(is_active=True) | ~Q(access_level=TeamMember.AccessLevel.MEMBER)
        )
    return (teams_for(actor, leaders_only=True)
            .filter(church_id=source.team.church_id)
            .exclude(pk=source.team_id)
            .exclude(pk__in=excluded.values("team_id"))
            .order_by("name", "pk"))


def open_assignments(member):
    # Include drafts, future events and events in progress, even for an
    # inactive membership. Preserve declined, completed and cancelled history.
    return EventAssignment.objects.filter(
        member=member,
        event__status=Event.Status.SCHEDULED,
        event__end_at__gt=timezone.now(),
        status__in=(EventAssignment.Status.PENDING, EventAssignment.Status.CONFIRMED),
    )


def has_open_assignments(member):
    return open_assignments(member).exists()


class DestinationField(forms.ModelChoiceField):
    def label_from_instance(self, team):
        current = self.memberships.get(team.pk)
        if current is not None:
            suffix = "vínculo ativo" if current.is_active else "reativar vínculo"
            return f"{team.name} ({suffix})"
        return team.name


class ChangeTeamForm(forms.Form):
    destination = DestinationField(label="Equipe de destino", queryset=Team.objects.none())
    confirm = forms.BooleanField(label="Confirmo esta alteração.")

    def __init__(self, *args, actor, source, operation, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["destination"]
        field.queryset = destination_teams(actor, source, operation)
        field.memberships = {
            item.team_id: item for item in TeamMember.objects.filter(
                user_id=source.user_id, team__in=field.queryset
            )
        }


@login_required
@require_http_methods(["GET"])
def member_manage(request, pk):
    memberships = list(TeamMember.objects.filter(
        team__in=teams_for(request.user, leaders_only=True), user_id=pk,
        removed_at__isnull=True,
    ).select_related("user", "team__church").prefetch_related("functions")
        .order_by("team__church__name", "team__name", "pk"))
    if not memberships:
        raise Http404
    # The memberships above are already scoped to the actor’s managed teams.
    managed_ids = {membership.team_id for membership in memberships}
    request._louvor_can_manage = True
    from .member_lifecycle_views import removable_memberships
    removable_ids = set(removable_memberships(request.user).filter(
        user_id=pk,
    ).values_list("pk", flat=True))
    for membership in memberships:
        membership.can_remove = membership.pk in removable_ids
        membership.can_edit = (
            membership.team_id in managed_ids and
            (request.user.is_superuser or membership.access_level != TeamMember.AccessLevel.LEADER)
        )
        membership.can_change_team = (
            membership.team_id in managed_ids and membership.is_active and
            membership.user.is_active and membership.access_level == TeamMember.AccessLevel.MEMBER
        )
        membership.can_link_leader = (
            request.user.is_superuser and membership.is_active and
            membership.user.is_active and membership.access_level == TeamMember.AccessLevel.LEADER
        )
    rotations = []
    leader_teams = {m.team_id: m.team for m in memberships if m.is_active and m.user.is_active
                    and m.access_level == TeamMember.AccessLevel.LEADER}
    if len(leader_teams) >= 2:
        for rule in WeeklyRotation.objects.filter(
            first_base_id__in=leader_teams, second_base_id__in=leader_teams,
        ).select_related("church"):
            bases = [leader_teams[rule.first_base_id], leader_teams[rule.second_base_id]]
            if any(base.church_id != rule.church_id for base in bases):
                continue
            blocked = rotation_exclusions(rule, user_id=pk)
            rotations.append({"rule": rule, "bases": bases,
                              "primary": next(b for b in bases if pk not in blocked[b.pk])})
    return render(request, "painel/member_manage.html", {
        "rotations": rotations,
        "person": memberships[0].user,
        "member_return_search": member_return_query(request),
        "memberships": memberships,
    })


@login_required
@require_http_methods(["GET", "POST"])
def member_change_team(request, pk, operation):
    if operation not in ("transfer", "link"):
        raise Http404
    source = get_object_or_404(manageable_sources(request.user, operation), pk=pk)
    form = ChangeTeamForm(actor=request.user, source=source, operation=operation)

    if request.method == "POST":
        try:
            with transaction.atomic():
                # Lock the source team before membership/invitation changes.
                get_object_or_404(Team.objects.select_for_update(of=("self",)),
                    pk=source.team_id, pk__in=teams_for(request.user, leaders_only=True).values("pk"))
                # Consistent lock order serializes these operations for a person.
                list(TeamMember.objects.filter(user_id=source.user_id)
                     .order_by("pk").select_for_update(of=("self",)))
                source = get_object_or_404(manageable_sources(request.user, operation), pk=pk)
                form = ChangeTeamForm(request.POST, actor=request.user,
                                      source=source, operation=operation)
                if form.is_valid():
                    team = form.cleaned_data["destination"]
                    destination = TeamMember.objects.filter(
                        user_id=source.user_id, team_id=team.pk,
                    ).first()
                    if (source.access_level == TeamMember.AccessLevel.LEADER and
                            destination is not None):
                        form.add_error("destination", "Já existe um vínculo nesta equipe. Edite-o no gerenciamento de integrantes.")
                    elif operation == "transfer" and has_open_assignments(source):
                        form.add_error(None, "Existem escalações pendentes ou confirmadas em eventos futuros ou em andamento, incluindo rascunhos. Resolva essas escalações antes de transferir.")
                    elif destination is not None and destination.access_level != TeamMember.AccessLevel.MEMBER:
                        form.add_error("destination", "O vínculo de destino possui acesso de liderança. Use o gerenciamento administrativo.")
                    elif operation == "link" and destination is not None and destination.is_active:
                        form.add_error("destination", "O integrante já está vinculado a essa equipe.")
                    elif destination is not None and not destination.is_active and has_open_assignments(destination):
                        form.add_error("destination", "O vínculo de destino possui escalações em aberto. Revise-as antes de reativá-lo.")
                    else:
                        if destination is None:
                            destination = TeamMember.objects.create(
                                user_id=source.user_id, team=team,
                                access_level=source.access_level,
                                is_active=True,
                            )
                            destination.functions.set(team_functions(team, source.functions.all()))
                        elif not destination.is_active:
                            # Preserve the destination's own historical functions.
                            destination.is_active = True
                            destination.removed_at = None
                            destination.save(update_fields=["is_active", "removed_at"])
                        if operation == "transfer":
                            from .member_lifecycle_views import revoke_pending_member_invitations
                            revoke_pending_member_invitations(source)
                            source.is_active = False
                            source.save(update_fields=["is_active"])
                        messages.success(request, "Integrante transferido com sucesso!" if operation == "transfer" else "Integrante vinculado com sucesso!")
                        return redirect(reverse("painel:member_manage", args=[source.user_id]) + member_return_query(request))
        except IntegrityError:
            # Do not leave a partial transfer if a concurrent insert wins.
            form = ChangeTeamForm(request.POST, actor=request.user, source=source, operation=operation)
            form.is_valid()
            form.add_error(None, "O cadastro foi alterado durante a operação. Atualize a página e tente novamente.")

    return render(request, "painel/member_change_team.html", {
        "source": source,
        "member_return_search": member_return_query(request),
        "form": form,
        "is_transfer": operation == "transfer",
        "is_leader_link": operation == "link" and source.access_level == TeamMember.AccessLevel.LEADER,
        "has_destinations": form.fields["destination"].queryset.exists(),
        "has_open_assignments": operation == "transfer" and has_open_assignments(source),
    })


@login_required
@require_http_methods(["POST"])
@transaction.atomic
def set_leader_base(request, pk, rotation_id):
    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied
    rule = get_object_or_404(WeeklyRotation.objects.select_for_update(), pk=rotation_id)
    links = list(base_leaders(rule).filter(user_id=pk).order_by("pk")
                 .select_for_update(of=("self",)).select_related("team"))
    selected = next((m for m in links if str(m.team_id) == request.POST.get("base")), None)
    if len(links) != 2 or selected is None:
        raise Http404
    LeaderBasePreference.objects.update_or_create(
        rotation=rule, user_id=pk, defaults={"team_id": selected.team_id},
    )
    messages.success(request, f"Base do rodízio atualizada para {selected.team.name}. As escalas salvas foram mantidas.")
    return redirect(reverse("painel:member_manage", args=[pk]) + member_return_query(request))
