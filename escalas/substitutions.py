"""Queries shared by substitution views and the normal assignment workflow."""
from datetime import timedelta

from django.db.models import BooleanField, Case, Exists, F, OuterRef, Q, Value, When
from django.utils import timezone

from equipe.models import TeamMember, Unavailability
from equipe.permissions import teams_for
from .models import Event, EventAssignment, SubstitutionRequest
from .publication import valid_assignments


def confirmed_slots():
    return valid_assignments(EventAssignment.objects.filter(
        status=EventAssignment.Status.CONFIRMED,
        event__is_published=True, event__status=Event.Status.SCHEDULED,
        event__start_at__gt=timezone.now(),
        member__is_active=True, member__removed_at__isnull=True,
        member__user__is_active=True, member__team__is_active=True,
        member__team__church__is_active=True,
    ))


def requests_for(user):
    active_teams = teams_for(user)
    managed = teams_for(user, leaders_only=True)
    # Access is limited to the original team, not the entire church or event.
    links = Event.additional_teams.through.objects.filter(
        event_id=OuterRef("event_id"), team_id=OuterRef("team_id"),
    )
    valid_slot = confirmed_slots().filter(
        pk=OuterRef("assignment_id"), event_id=OuterRef("event_id"),
        member__user_id=OuterRef("requester_id"),
        member__team_id=OuterRef("team_id"), function_id=OuterRef("function_id"),
    )
    return SubstitutionRequest.objects.filter(
        Q(requester=user, team__in=active_teams) | Q(team__in=managed),
        team__church_id=F("event__team__church_id"), event__is_published=True,
    ).filter(Q(team_id=F("event__team_id")) | Exists(links)).annotate(
        is_open=Case(
            When(status=SubstitutionRequest.Status.PENDING, then=Exists(valid_slot)),
            default=Value(False), output_field=BooleanField(),
        ),
    )


def eligible_replacements(item):
    """Same team, exact function, no conflicting dates/roles; no private data exposed."""
    event = item.event
    start = timezone.localtime(event.start_at).date()
    end = timezone.localtime(event.end_at - timedelta(microseconds=1)).date()
    unavailable = Unavailability.objects.filter(
        member__user_id=OuterRef("user_id"), member__is_active=True,
        member__removed_at__isnull=True, member__team__is_active=True,
        member__team__church__is_active=True,
        start_date__lte=end, end_date__gte=start,
    )
    conflict = EventAssignment.objects.filter(
        member__user_id=OuterRef("user_id"), event__status=Event.Status.SCHEDULED,
        event__start_at__lt=event.end_at, event__end_at__gt=event.start_at,
    ).exclude(event=event).exclude(status=EventAssignment.Status.DECLINED)
    duplicate = EventAssignment.objects.filter(
        event=event, function_id=item.function_id, member__user_id=OuterRef("user_id"),
    )
    occupied = EventAssignment.active_exclusive_assignments(event.pk).filter(
        member__user_id=OuterRef("user_id"),
        function__category__in=EventAssignment.exclusive_function_group(item.function.category),
    )
    return TeamMember.objects.filter(
        team_id=item.team_id, is_active=True, removed_at__isnull=True,
        user__is_active=True, team__is_active=True, team__church__is_active=True,
        functions__pk=item.function_id, functions__is_active=True,
    ).exclude(user_id=item.requester_id).filter(
        ~Exists(unavailable), ~Exists(conflict), ~Exists(duplicate), ~Exists(occupied),
    ).select_related("user").order_by("user__first_name", "user__last_name", "user__username", "pk")


def close_pending_for_assignment(assignment):
    # A refusal withdraws a pending substitution; a later reconfirmation must
    # be followed by a fresh request, rather than reopening the old request.
    from painel.audit import audited_update
    return audited_update(SubstitutionRequest.objects.filter(
        assignment=assignment, status=SubstitutionRequest.Status.PENDING,
    ), status=SubstitutionRequest.Status.CANCELLED, resolved_at=timezone.now())
