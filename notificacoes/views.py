from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from escalas.models import EventAssignment
from escalas.publication import own_future_assignments, visible_events_for

from .models import AssignmentNoticeRead, EventUpdateNotice
from .announcements import visible_announcements, with_read_state, unread_announcements
from .push_config import push_enabled, public_key
from .reminder_forms import ReminderPreferenceForm
from .reminders import preferences_for


def visible_assignments(user):
    return own_future_assignments(user)


def visible_updates(user):
    return EventUpdateNotice.objects.filter(
        recipient=user,
        event__in=visible_events_for(user),
        event__is_published=True,
    )


def unread_total(user):
    return (
        visible_assignments(user).filter(notice_read__isnull=True).count()
        + visible_updates(user).filter(read_at__isnull=True).count()
        + unread_announcements(user).count()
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
    # Read receipts hide cards, not commitments or their confirmation status.
    read_filter = "lidas" if request.GET.get("filtro") == "lidas" else "nao-lidas"
    show_read = read_filter == "lidas"
    receipts = AssignmentNoticeRead.objects.filter(
        assignment_id=OuterRef("pk")
    )
    notices = assignments.filter(notice_read__isnull=not show_read).select_related(
        "event__team", "member__team", "function"
    ).annotate(
        notice_seen=Exists(receipts)
    ).order_by("notice_seen", "-created_at", "-pk")

    page_obj = Paginator(notices, 20).get_page(request.GET.get("page"))
    updates = visible_updates(request.user).select_related("event__team__church__weekly_rotation").prefetch_related(
        "event__additional_teams", "event__guest_teams"
    )
    announcements = with_read_state(visible_announcements(request.user), request.user).select_related("church", "team")
    unread_count = (stats["unread"] + updates.filter(read_at__isnull=True).count()
                    + announcements.filter(announcement_seen=False).count())
    announcement_page = Paginator(announcements.filter(announcement_seen=show_read), 20).get_page(
        request.GET.get("announcements_page")
    )
    update_page = Paginator(updates.filter(read_at__isnull=not show_read), 20).get_page(
        request.GET.get("updates_page")
    )
    # Reuse this count in the shell for this request only. Never persist it
    # across users or requests.
    request._louvor_unread_count = unread_count
    return render(request, "painel/notifications.html", {
        "page_obj": page_obj,
        "read_filter": read_filter,
        "show_read": show_read,
        "unread_count": unread_count,
        "update_page": update_page,
        "announcement_page": announcement_page,
        "pending_count": stats["pending"],
        "reminder_form": ReminderPreferenceForm(instance=preferences_for(request.user)),
        "preferences_open": request.GET.get("preferencias") == "1",
        "push_enabled": push_enabled(),
        "push_public_key": public_key() if push_enabled() else "",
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
