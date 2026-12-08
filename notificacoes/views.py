from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment

from .models import AssignmentNoticeRead, EventUpdateNotice


def visible_assignments(user):
    return EventAssignment.objects.filter(
        member__user=user,
        member__is_active=True,
        member__team_id=F("event__team_id"),
        event__team__in=teams_for(user),
        event__is_published=True,
        event__status=Event.Status.SCHEDULED,
        event__start_at__gt=timezone.now(),
    )


def visible_updates(user):
    return EventUpdateNotice.objects.filter(
        recipient=user,
        event__team__in=teams_for(user),
        event__is_published=True,
    )


def unread_total(user):
    return (
        visible_assignments(user).filter(notice_read__isnull=True).count()
        + visible_updates(user).filter(read_at__isnull=True).count()
    )


@login_required
@never_cache
@require_safe
def notification_list(request):
    assignments = visible_assignments(request.user)
    stats = assignments.aggregate(
        unread=Count("pk", filter=Q(notice_read__isnull=True)),
        pending=Count(
            "pk", filter=Q(status=EventAssignment.Status.PENDING)
        ),
    )
    receipts = AssignmentNoticeRead.objects.filter(
        assignment_id=OuterRef("pk")
    )
    notices = assignments.select_related(
        "event__team", "function"
    ).annotate(
        notice_seen=Exists(receipts)
    ).order_by("notice_seen", "-created_at", "-pk")

    page_obj = Paginator(notices, 20).get_page(request.GET.get("page"))
    updates = visible_updates(request.user).select_related("event__team")
    update_page = Paginator(updates, 20).get_page(request.GET.get("updates_page"))
    return render(request, "painel/notifications.html", {
        "page_obj": page_obj,
        "unread_count": stats["unread"] + updates.filter(read_at__isnull=True).count(),
        "update_page": update_page,
        "pending_count": stats["pending"],
    })


@login_required
@require_POST
@transaction.atomic
def notification_read(request, pk):
    assignment = get_object_or_404(
        visible_assignments(request.user).select_for_update(of=("self",)),
        pk=pk,
    )
    AssignmentNoticeRead.objects.get_or_create(assignment=assignment)
    return redirect("painel:notification_list")


@login_required
@require_POST
def update_notice_read(request, pk):
    notice = get_object_or_404(visible_updates(request.user), pk=pk)
    visible_updates(request.user).filter(pk=notice.pk, read_at__isnull=True).update(
        read_at=timezone.now()
    )
    return redirect("painel:notification_list")
