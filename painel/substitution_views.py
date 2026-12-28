"""Substitution workflow: requester asks, team leader decides, substitute confirms."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from equipe.models import TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment, SubstitutionRequest
from escalas.substitutions import confirmed_slots, eligible_for_role, eligible_replacements, requests_for
from escalas.publication import manageable_events_for, managed_participants, valid_assignments
from .month_navigation import event_detail_url, month_mode
from notificacoes.models import EventUpdateNotice
from .list_pagination import pagination_context


class RequestForm(forms.Form):
    reason = forms.CharField(label="Observação (opcional)", required=False, max_length=300,
                             widget=forms.Textarea(attrs={"rows": 3, "maxlength": 300}),
                             help_text="Visível somente à liderança da equipe e a você.")


class ReplacementField(forms.ModelChoiceField):
    def label_from_instance(self, member):
        return member.user.get_full_name().strip() or member.user.username


class ReviewForm(forms.Form):
    replacement = ReplacementField(label="Integrante substituto", queryset=TeamMember.objects.none(),
                                   empty_label="Selecione um integrante")

    def __init__(self, *args, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["replacement"].queryset = eligible_replacements(item)


def own_confirmed(user):
    return confirmed_slots().filter(member__user=user, member__team__in=teams_for(user))


def notice(item, recipient_id, message):
    EventUpdateNotice.objects.create(event_id=item.event_id, recipient_id=recipient_id,
        kind=EventUpdateNotice.Kind.SUBSTITUTION, message=message)


def notify_leaders(item, message):
    # Never broadcast reasons, contact details or private information to push devices.
    recipients = TeamMember.objects.filter(
        team_id=item.team_id, access_level=TeamMember.AccessLevel.LEADER,
        is_active=True, removed_at__isnull=True, user__is_active=True,
        team__is_active=True, team__church__is_active=True,
    ).exclude(user_id=item.requester_id).values_list("user_id", flat=True)
    EventUpdateNotice.objects.bulk_create([
        EventUpdateNotice(event_id=item.event_id, recipient_id=user_id,
            kind=EventUpdateNotice.Kind.SUBSTITUTION, message=message)
        for user_id in recipients
    ])


def managed_requests(user):
    return requests_for(user).filter(team__in=teams_for(user, leaders_only=True))


def resolve(item, status, actor):
    item.status = status
    item.reviewed_by = actor
    item.resolved_at = timezone.now()
    item.save(update_fields=["status", "reviewed_by", "resolved_at", "replacement"])


@never_cache
@login_required
@require_safe
def substitution_list(request, management=False):
    items = requests_for(request.user).select_related(
        "event", "team__church", "function", "requester", "replacement", "reviewed_by",
    )
    managed_ids = set(teams_for(request.user, leaders_only=True).values_list("pk", flat=True))
    if management:
        if not (request.user.is_superuser or managed_ids):
            raise PermissionDenied
        items = items.filter(team_id__in=managed_ids)
    else:
        items = items.filter(requester=request.user)
    pending_only = request.GET.get("filtro") != "historico"
    if pending_only:
        items = items.filter(is_open=True)
    else:
        items = items.filter(is_open=False)
    page = Paginator(items.order_by("-created_at", "-pk"), 20).get_page(request.GET.get("page"))
    for item in page.object_list:
        item.can_review = management and item.is_open and item.team_id in managed_ids
        item.can_cancel = not management and item.is_open and item.requester_id == request.user.pk
    return render(request, "painel/substitutions.html", {
        "items": page.object_list, "pending_only": pending_only, "management": management,
        **pagination_context(request, page),
    })


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def substitution_create(request, pk):
    slot = get_object_or_404(own_confirmed(request.user).select_related(
        "event", "member__team", "function"), pk=pk)
    form = RequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        # Same lock order as assignment_response/assignment_remove: event first.
        get_object_or_404(Event.objects.select_for_update(of=("self",)), pk=slot.event_id)
        get_object_or_404(TeamMember.objects.select_for_update(of=("self",)),
                          pk=slot.member_id, user=request.user)
        slot = get_object_or_404(own_confirmed(request.user).select_related(
            "event", "member__team", "function").select_for_update(of=("self",)), pk=pk)
        if SubstitutionRequest.objects.filter(assignment=slot, status=SubstitutionRequest.Status.PENDING).exists():
            messages.info(request, "Você já possui uma solicitação em aberto para esta escalação.")
        else:
            item = SubstitutionRequest.objects.create(
                assignment=slot, event=slot.event, team=slot.member.team,
                requester=request.user, function=slot.function, reason=form.cleaned_data["reason"],
            )
            notify_leaders(item, "Um integrante solicitou substituição de uma escala confirmada. Confira as solicitações da sua equipe.")
            messages.success(request, "Solicitação enviada. Sua escala continua confirmada até a aprovação da troca.")
        return redirect("painel:substitution_list")
    if SubstitutionRequest.objects.filter(assignment=slot, status=SubstitutionRequest.Status.PENDING).exists():
        return redirect("painel:substitution_list")
    return render(request, "painel/substitution_create.html", {"slot": slot, "form": form})


@never_cache
@login_required
@require_POST
@transaction.atomic
def substitution_cancel(request, pk):
    item = get_object_or_404(requests_for(request.user).filter(requester=request.user), pk=pk)
    get_object_or_404(Event.objects.select_for_update(of=("self",)), pk=item.event_id)
    item = get_object_or_404(requests_for(request.user).filter(requester=request.user), pk=pk)
    if item.is_open:
        resolve(item, SubstitutionRequest.Status.CANCELLED, request.user)
        notify_leaders(item, "Uma solicitação de substituição foi cancelada pelo próprio integrante.")
        messages.success(request, "Solicitação cancelada. Sua escala permanece confirmada.")
    else:
        messages.info(request, "Esta solicitação não está mais em aberto.")
    return redirect("painel:substitution_list")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def substitution_review(request, pk):
    item = get_object_or_404(managed_requests(request.user).select_related(
        "event", "team", "function", "requester"), pk=pk)
    if request.method == "POST":
        get_object_or_404(Event.objects.select_for_update(of=("self",)), pk=item.event_id)
        item = get_object_or_404(managed_requests(request.user).select_related(
            "event", "team", "function", "requester"), pk=pk)
    if not item.is_open:
        messages.info(request, "Esta solicitação não está mais em aberto.")
        return redirect("painel:substitution_manage")
    form = ReviewForm(request.POST if request.method == "POST" else None, item=item)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "reject":
            resolve(item, SubstitutionRequest.Status.REJECTED, request.user)
            notice(item, item.requester_id, "Sua solicitação de substituição foi recusada pela liderança. Sua escala continua confirmada.")
            messages.success(request, "Solicitação recusada. A escala original foi mantida.")
            return redirect("painel:substitution_manage")
        if action != "approve":
            form.add_error(None, "Escolha aprovar ou recusar a solicitação.")
        elif form.is_valid():
            replacement = form.cleaned_data["replacement"]
            slot = get_object_or_404(confirmed_slots(), pk=item.assignment_id)
            # Serialize against membership updates, unavailability and the normal
            # scheduling flow. Recheck both the authorization and the candidate.
            list(TeamMember.objects.filter(pk__in=[slot.member_id, replacement.pk])
                 .order_by("pk").select_for_update(of=("self",)))
            item = get_object_or_404(managed_requests(request.user).select_related(
                "event", "team", "function", "requester"), pk=pk)
            if not item.is_open:
                messages.error(request, "A escala original mudou. Nenhuma substituição foi realizada.")
                return redirect("painel:substitution_manage")
            replacement = eligible_replacements(item).filter(pk=replacement.pk).first()
            if replacement is None:
                form.add_error("replacement", "O integrante não está mais disponível para esta função. Escolha outro.")
            else:
                slot = get_object_or_404(confirmed_slots().select_for_update(of=("self",)), pk=item.assignment_id)
                new_slot = EventAssignment(event=item.event, member=replacement,
                    function=item.function, status=EventAssignment.Status.PENDING)
                try:
                    # Savepoint ensures the original remains intact on a failed swap.
                    with transaction.atomic():
                        new_slot.full_clean()
                        new_slot.save()
                        item.replacement_id = replacement.user_id
                        resolve(item, SubstitutionRequest.Status.APPROVED, request.user)
                        slot.delete()
                        notice(item, item.requester_id,
                               "Sua substituição foi aprovada. Você não está mais escalado nesta função.")
                        # A new assignment produces its own unread assignment notice.
                except (ValidationError, IntegrityError):
                    form.add_error("replacement", "Não foi possível concluir a troca. A escala original foi mantida. Confira a disponibilidade e tente novamente.")
                else:
                    messages.success(request, "Substituição aprovada. O novo integrante deverá confirmar a participação.")
                    return redirect("painel:substitution_manage")
    return render(request, "painel/substitution_review.html", {"item": item, "form": form})


@login_required
@require_POST
@transaction.atomic
def fill_vacancy(request, pk):
    """A leader fills a refusal from the event without approving a separate request."""
    events = manageable_events_for(request.user).filter(
        is_published=True, status=Event.Status.SCHEDULED, start_at__gt=timezone.now(),
    )
    event = get_object_or_404(events.select_for_update(of=("self",)), assignments__pk=pk)
    slot = get_object_or_404(valid_assignments(event.assignments.filter(
        member__team__in=managed_participants(request.user, event),
    )).select_related("member", "function").select_for_update(of=("self",)), pk=pk)
    team_id = slot.member.team_id
    target = event_detail_url(event, month_mode(request), anchor=f"#equipe-{team_id}")
    if slot.status != EventAssignment.Status.DECLINED or slot.replaced_by_id or team_id in event.guest_team_ids:
        messages.info(request, "Esta vaga já não está disponível. Confira a escala atualizada.")
        return redirect(target)
    try:
        member_id = int(request.POST.get("replacement", ""))
        if not 0 < member_id <= 9223372036854775807:
            raise ValueError
    except ValueError:
        return HttpResponseBadRequest("Integrante inválido.")
    member = eligible_for_role(event, team_id, slot.function, slot.member.user_id).filter(
        pk=member_id,
    ).select_for_update(of=("self",)).first()
    if member is None:
        messages.error(request, "Integrante indisponível para esta vaga. Escolha outra pessoa.")
        return redirect(target)
    try:
        with transaction.atomic():
            new = EventAssignment(event=event, member=member, function=slot.function)
            new.full_clean()
            new.save()
            slot.replaced_by = new
            slot.save(update_fields=["replaced_by"])
    except (ValidationError, IntegrityError):
        messages.error(request, "Não foi possível preencher a vaga. Confira a disponibilidade.")
    else:
        messages.success(request, "Vaga preenchida. Aguardando confirmação do novo integrante.")
    return redirect(target)
