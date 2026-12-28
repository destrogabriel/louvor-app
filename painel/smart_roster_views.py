"""Review and explicitly apply a scoped, signed roster preview."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.models import TeamMember
from escalas.substitutions import cover_declines
from escalas.models import Event, EventAssignment
from escalas.publication import manageable_events_for, managed_participants
from escalas.smart_roster import MAX_PER_FUNCTION, MAX_TOTAL, active_counts, plan_roster, roster_functions, standard_formation

from .month_navigation import event_detail_url

SALT = "louvor.smart-roster.v1"
MAX_AGE = 30 * 60


class RosterRequestForm(forms.Form):
    def __init__(self, *args, functions, counts, default_roles=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.functions = functions
        for fn in functions:
            self.fields[f"role_{fn.pk}"] = forms.IntegerField(
                label=fn.name, required=False, min_value=0, max_value=MAX_PER_FUNCTION,
                initial=1 if fn.pk in default_roles else None,
                help_text=f"Já escalados: {counts[fn.pk]}. Informe o total desejado.",
                widget=forms.NumberInput(attrs={"inputmode": "numeric", "placeholder": "0"}),
            )

    def clean(self):
        data = super().clean()
        quotas = {fn.pk: data[f"role_{fn.pk}"] for fn in self.functions if data.get(f"role_{fn.pk}")}
        if not quotas:
            raise forms.ValidationError("Informe a quantidade desejada de pelo menos uma função.")
        if sum(quotas.values()) > MAX_TOTAL:
            raise forms.ValidationError(f"Informe até {MAX_TOTAL} vagas no total por solicitação.")
        self.quotas = quotas
        return data


def snapshot(event, team, user, quotas, plan):
    return {
        "event": event.pk, "team": team.pk, "user": user.pk, "published": event.is_published,
        "start": event.start_at.isoformat(), "end": event.end_at.isoformat(), "arrival": event.arrival_at.isoformat(),
        "quotas": [[pk, count] for pk, count in sorted(quotas.items())],
        "rows": [[row["member"].pk, row["function"].pk] for row in plan["rows"]],
        "summary": [[row["function"].pk, row["existing"], row["suggested"], row["missing"]] for row in plan["summary"]],
    }


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def smart_roster(request, pk, team_id):
    events = manageable_events_for(request.user).filter(
        status=Event.Status.SCHEDULED, start_at__gt=timezone.now(),
    ).filter(Q(is_published=False) | ~Q(regular_key="")).select_related("team__church").prefetch_related("guest_teams")
    if request.method == "POST":
        events = events.select_for_update(of=("self",))
    event = get_object_or_404(events, pk=pk)
    team = get_object_or_404(managed_participants(request.user, event), pk=team_id)
    if team.pk in event.guest_team_ids:
        messages.info(request, "Equipe convidada neste evento. As sugestões estão pausadas.")
        return redirect(event_detail_url(event, anchor=f"#equipe-{team.pk}"))
    plan = None
    token = None
    error = ""
    data = None
    approved = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "preview":
            data = request.POST
        elif action == "apply":
            try:
                approved = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=MAX_AGE)
                if (approved["event"], approved["team"], approved["user"]) != (event.pk, team.pk, request.user.pk):
                    raise signing.BadSignature
                data = {f"role_{role}": count for role, count in approved["quotas"]}
            except (signing.BadSignature, KeyError, ValueError, TypeError):
                return HttpResponseBadRequest("Prévia inválida ou expirada. Gere uma nova sugestão.")
            # Share the event/member locks used by the manual flow, including
            # other memberships of the same people for overlap/availability.
            user_ids = TeamMember.objects.filter(team=team).order_by().values("user_id")
            list(TeamMember.objects.filter(user_id__in=user_ids).order_by("pk").select_for_update(of=("self",)))
            team = get_object_or_404(managed_participants(request.user, event), pk=team_id)
        else:
            return HttpResponseBadRequest("Ação inválida.")
    functions = list(roster_functions(event, team))
    standard_roles, missing_roles = standard_formation(functions)
    # Include standard catalog roles even if no member is yet qualified. The
    # preview will report the unfilled slot; it will never use generic vocals.
    known = {fn.pk for fn in functions}
    functions.extend(fn for fn in standard_roles if fn.pk not in known)
    standard_ids = {fn.pk for fn in standard_roles}
    functions.sort(key=lambda fn: (fn.pk not in standard_ids, fn.name.casefold(), fn.pk))
    form = RosterRequestForm(data, functions=functions, counts=active_counts(event, team), default_roles=standard_ids)
    if form.is_bound and form.is_valid():
        plan = plan_roster(event, team, functions, form.quotas)
        current = snapshot(event, team, request.user, form.quotas, plan)
        if approved is not None:
            # Recompute rather than silently replacing an unavailable musician,
            # overwriting a manually filled slot or accepting a forged ID.
            if current != approved:
                error = "A programação ou a disponibilidade mudou. Confira a nova sugestão antes de confirmar."
            elif plan["rows"]:
                try:
                    with transaction.atomic():
                        additions = []
                        for row in plan["rows"]:
                            assignment = EventAssignment(event=event, member=row["member"], function=row["function"],
                                                         status=EventAssignment.Status.PENDING)
                            assignment.full_clean()
                            assignment.save()
                            additions.append(assignment)
                        cover_declines(event, additions)
                except (ValidationError, IntegrityError):
                    error = "Não foi possível aplicar a sugestão. Nenhuma escalação foi adicionada. Gere uma nova prévia."
                    plan = None
                else:
                    messages.success(request, f"{len(plan['rows'])} escalação(ões) adicionada(s). As novas escalações já estão visíveis." if event.is_published else f"{len(plan['rows'])} escalação(ões) adicionada(s). Revise o rascunho antes de publicar.")
                    return redirect("painel:event_detail", pk=event.pk)
        if plan and plan["rows"]:
            token = signing.dumps(current, salt=SALT, compress=True)
    return render(request, "painel/smart_roster.html", {
        "event": event, "team": team, "form": form, "plan": plan, "token": token,
        "error": error, "has_functions": bool(functions),
        "standard_roles": standard_roles, "missing_standard_roles": missing_roles,
    })
