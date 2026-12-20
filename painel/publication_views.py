from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from equipe.models import TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment
from .month_navigation import event_detail_url, month_mode


@login_required
@require_POST
@transaction.atomic
def event_publish(request, pk):
    event = get_object_or_404(
        Event.objects.filter(
            team__in=teams_for(request.user, leaders_only=True),
        ).select_for_update(of=("self",)),
        pk=pk,
    )
    if event.is_published:
        messages.info(request, "Esta programação já está publicada.")
        return redirect(event_detail_url(event, month_mode(request)))

    if event.status != Event.Status.SCHEDULED or event.start_at <= timezone.now():
        messages.error(request, "Somente eventos futuros e não cancelados podem ser publicados.")
        return redirect(event_detail_url(event, month_mode(request)))

    # Revalida as escalações, pois o integrante pode ter registrado
    # uma indisponibilidade depois da montagem do rascunho.
    assignments = list(
        EventAssignment.objects.filter(event=event)
        .exclude(status=EventAssignment.Status.DECLINED)
        .select_related("member__user", "member__team", "function", "event")
        .order_by("pk")
        .select_for_update(of=("self",))
    )
    # Compartilha o bloqueio de integrante com o registro de indisponibilidade.
    list(TeamMember.objects.filter(
        pk__in={assignment.member_id for assignment in assignments}
    ).order_by("pk").select_for_update(of=("self",)))

    errors = []
    for assignment in assignments:
        try:
            assignment.full_clean()
        except ValidationError as exc:
            name = assignment.member.user.get_full_name() or assignment.member.user.username
            errors.append(f"{name}: {'; '.join(exc.messages)}")

    if errors:
        messages.error(request, "Revise a escala antes de publicar: " + " | ".join(errors))
        return redirect(event_detail_url(event, month_mode(request)))

    event.is_published = True
    event.save(update_fields=["is_published"])
    messages.success(request, "Programação publicada! Os integrantes já podem consultar a agenda. A escala poderá ser montada depois." if not assignments else "Programação publicada! Os integrantes já podem consultar a escala e o repertório.")
    return redirect(event_detail_url(event, month_mode(request)))
