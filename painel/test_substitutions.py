"""Run with config.test_settings: no production database is required."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment, SubstitutionRequest
from escalas.substitutions import eligible_replacements
from igrejas.models import Church
from notificacoes.models import EventUpdateNotice


class SubstitutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        church = Church.objects.create(name="Igreja teste")
        external_church = Church.objects.create(name="Outra igreja")
        cls.team = Team.objects.create(name="Louvor", church=church)
        cls.additional = Team.objects.create(name="Vocal", church=church)
        cls.foreign_team = Team.objects.create(name="Externa", church=external_church)
        cls.function = MinistryFunction.objects.create(name="Bateria", category=MinistryFunction.Category.INSTRUMENT)
        cls.other_function = MinistryFunction.objects.create(name="Baixo", category=MinistryFunction.Category.INSTRUMENT)
        def member(name, team=cls.team, leader=False, qualified=True):
            user = users.create_user(username=name, first_name=name)
            membership = TeamMember.objects.create(user=user, team=team,
                access_level=TeamMember.AccessLevel.LEADER if leader else TeamMember.AccessLevel.MEMBER)
            if qualified:
                membership.functions.add(cls.function)
            return membership
        cls.original = member("original")
        cls.replacement = member("substituto")
        cls.other_candidate = member("outro-substituto")
        cls.leader = member("lider", leader=True, qualified=False)
        cls.other_leader = member("lider-vocal", cls.additional, leader=True)
        cls.foreign = member("externo", cls.foreign_team, leader=True)
        cls.unqualified = member("sem-funcao", qualified=False)
        cls.admin = users.create_superuser(username="admin-sub", password="test-only-321!")
        start = timezone.now() + timedelta(days=4)
        cls.event = Event.objects.create(team=cls.team, title="Culto", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start+timedelta(hours=2), is_published=True)
        cls.event.additional_teams.add(cls.additional)
        cls.slot = EventAssignment.objects.create(event=cls.event, member=cls.original,
            function=cls.function, status=EventAssignment.Status.CONFIRMED, notes="Nota original privada")

    def url(self, name, pk=None):
        return reverse("painel:" + name, args=[] if pk is None else [pk])

    def request_swap(self):
        self.client.force_login(self.original.user)
        response = self.client.post(self.url("substitution_create", self.slot.pk), {"reason": "Motivo privado"})
        self.assertRedirects(response, self.url("substitution_list"))
        return SubstitutionRequest.objects.get()

    def review(self, item, action="approve", member=None, actor=None):
        self.client.force_login(actor or self.leader.user)
        data = {"action": action}
        if member is not None:
            data["replacement"] = member.pk
        return self.client.post(self.url("substitution_review", item.pk), data)

    def test_replacement_eligibility_depends_on_the_shift(self):
        start = timezone.localtime(self.event.start_at).replace(hour=19, minute=0)
        self.event.start_at, self.event.end_at = start, start+timedelta(hours=2)
        self.event.save()
        item = self.request_swap()
        period = Unavailability.objects.create(member=self.replacement, shift="MORNING",
            start_date=start.date(), end_date=start.date(), team_only=True)
        self.assertIn(self.replacement, eligible_replacements(item))
        period.shift = "NIGHT"
        period.save()
        self.assertNotIn(self.replacement, eligible_replacements(item))

    def test_request_keeps_original_confirmed_and_notifies_only_own_leader(self):
        self.client.force_login(self.original.user)
        self.assertNotContains(self.client.get(self.url("my_assignments")), "Solicitar substituição")
        self.assertContains(self.client.get(self.url("substitution_create", self.slot.pk)), "Solicitar substituição")
        item = self.request_swap()
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.status, EventAssignment.Status.CONFIRMED)
        self.assertEqual(item.status, SubstitutionRequest.Status.PENDING)
        notice = EventUpdateNotice.objects.get(kind=EventUpdateNotice.Kind.SUBSTITUTION)
        self.assertEqual(notice.recipient_id, self.leader.user_id)
        self.assertNotIn(item.reason, notice.message)
        self.assertContains(self.client.get(self.url("my_assignments")), "Substituição em análise")
        self.assertContains(self.client.get(self.url("substitution_list")), "Motivo privado")
        self.client.force_login(self.leader.user)
        self.assertContains(self.client.get(self.url("notification_list")), "Pedidos anteriores da equipe")
        self.assertContains(self.client.get(self.url("substitution_review", item.pk)), "Aprovar substituição")

    def test_duplicate_request_is_idempotent_and_database_constraint(self):
        self.request_swap()
        self.client.post(self.url("substitution_create", self.slot.pk), {"reason": "Outro pedido"})
        self.assertEqual(SubstitutionRequest.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SubstitutionRequest.objects.create(assignment=self.slot, event=self.event,
                requester=self.original.user, team=self.team, function=self.function)

    def test_only_owner_can_request_confirmed_future_published_slot(self):
        url = self.url("substitution_create", self.slot.pk)
        self.client.force_login(self.replacement.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.client.force_login(self.original.user)
        for status in (EventAssignment.Status.PENDING, EventAssignment.Status.DECLINED):
            EventAssignment.objects.filter(pk=self.slot.pk).update(status=status)
            self.assertEqual(self.client.post(url, {}).status_code, 404)
        EventAssignment.objects.filter(pk=self.slot.pk).update(status=EventAssignment.Status.CONFIRMED)
        Event.objects.filter(pk=self.event.pk).update(is_published=False)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        Event.objects.filter(pk=self.event.pk).update(is_published=True, status=Event.Status.CANCELLED)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        Event.objects.filter(pk=self.event.pk).update(status=Event.Status.SCHEDULED,
            start_at=timezone.now()-timedelta(days=2), end_at=timezone.now()-timedelta(days=1))
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.assertFalse(SubstitutionRequest.objects.exists())

    def test_foreign_and_unrelated_users_cannot_read_or_approve(self):
        item = self.request_swap()
        for actor in (self.original.user, self.replacement.user, self.other_leader.user, self.foreign.user):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(self.url("substitution_review", item.pk)).status_code, 404)
            self.assertEqual(self.review(item, member=self.replacement, actor=actor).status_code, 404)
            if actor != self.original.user:
                self.assertNotContains(self.client.get(self.url("substitution_list")), "Motivo privado")
                self.assertEqual(self.client.post(self.url("substitution_cancel", item.pk)).status_code, 404)

    def test_candidates_exclude_inactive_unqualified_foreign_and_same_person(self):
        item = self.request_swap()
        self.assertEqual(set(eligible_replacements(item).values_list("pk", flat=True)),
            {self.replacement.pk, self.other_candidate.pk})
        TeamMember.objects.filter(pk=self.other_candidate.pk).update(is_active=False)
        self.assertEqual(list(eligible_replacements(item).values_list("pk", flat=True)), [self.replacement.pk])
        MinistryFunction.objects.filter(pk=self.function.pk).update(is_active=False)
        self.assertFalse(eligible_replacements(item).exists())

    def test_candidates_exclude_unavailability_and_other_event_conflicts(self):
        item = self.request_swap()
        day = timezone.localtime(self.event.start_at).date()
        Unavailability.objects.create(member=self.replacement, start_date=day, end_date=day)
        other = Event.objects.create(team=self.team, title="Ensaio concorrente", event_type=Event.EventType.REHEARSAL,
            start_at=self.event.start_at, end_at=self.event.end_at)
        EventAssignment.objects.create(event=other, member=self.other_candidate, function=self.function)
        self.assertFalse(eligible_replacements(item).exists())
        self.assertEqual(self.review(item, member=self.replacement).status_code, 200)
        self.assertEqual(EventAssignment.objects.get(pk=self.slot.pk).status, EventAssignment.Status.CONFIRMED)
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.PENDING)

    def test_candidates_exclude_occupied_instrument_and_duplicate_slot(self):
        item = self.request_swap()
        self.replacement.functions.add(self.other_function)
        EventAssignment.objects.create(event=self.event, member=self.replacement, function=self.other_function)
        EventAssignment.objects.create(event=self.event, member=self.other_candidate, function=self.function,
            status=EventAssignment.Status.DECLINED)
        self.assertFalse(eligible_replacements(item).exists())

    def test_approval_replaces_only_original_slot_and_preserves_request_history(self):
        other_role = MinistryFunction.objects.create(name="Voz", category=MinistryFunction.Category.VOCAL)
        self.original.functions.add(other_role)
        other_slot = EventAssignment.objects.create(event=self.event, member=self.original, function=other_role,
            status=EventAssignment.Status.CONFIRMED)
        item = self.request_swap()
        self.assertRedirects(self.review(item, member=self.replacement), self.url("substitution_manage"))
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.APPROVED)
        self.assertEqual(item.reviewed_by_id, self.leader.user_id)
        self.assertEqual(item.replacement_id, self.replacement.user_id)
        self.assertIsNone(item.assignment_id)
        self.assertFalse(EventAssignment.objects.filter(pk=self.slot.pk).exists())
        self.assertTrue(EventAssignment.objects.filter(pk=other_slot.pk).exists())
        new = EventAssignment.objects.get(event=self.event, member=self.replacement, function=self.function)
        self.assertEqual(new.status, EventAssignment.Status.PENDING)
        self.assertEqual(new.notes, "")
        self.assertTrue(EventUpdateNotice.objects.filter(recipient=self.original.user, kind=EventUpdateNotice.Kind.SUBSTITUTION).exists())
        self.client.force_login(self.replacement.user)
        self.assertContains(self.client.get(self.url("my_assignments")), "Bateria")
        self.client.post(self.url("assignment_response", new.pk), {"status": "CONFIRMED"})
        new.refresh_from_db()
        self.assertEqual(new.status, EventAssignment.Status.CONFIRMED)
        self.client.force_login(self.original.user)
        self.assertContains(self.client.get(self.url("substitution_list")+"?filtro=historico"), "Aprovada")
        self.review(item, member=self.other_candidate)
        self.assertEqual(EventAssignment.objects.filter(event=self.event, function=self.function).count(), 1)

    def test_rejection_and_requester_cancellation_leave_original(self):
        item = self.request_swap()
        self.assertRedirects(self.review(item, action="reject"), self.url("substitution_manage"))
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.REJECTED)
        self.assertEqual(EventAssignment.objects.get(pk=self.slot.pk).status, EventAssignment.Status.CONFIRMED)
        self.client.force_login(self.original.user)
        self.client.post(self.url("substitution_create", self.slot.pk), {})
        second = SubstitutionRequest.objects.get(status=SubstitutionRequest.Status.PENDING)
        self.assertEqual(self.client.get(self.url("substitution_cancel", second.pk)).status_code, 405)
        self.assertRedirects(self.client.post(self.url("substitution_cancel", second.pk)), self.url("substitution_list"))
        second.refresh_from_db()
        self.assertEqual(second.status, SubstitutionRequest.Status.CANCELLED)
        self.assertEqual(EventAssignment.objects.get(pk=self.slot.pk).status, EventAssignment.Status.CONFIRMED)

    def test_decline_closes_request_and_reconfirmation_does_not_reopen(self):
        item = self.request_swap()
        self.client.post(self.url("assignment_response", self.slot.pk), {"status": "DECLINED"})
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.CANCELLED)
        self.client.post(self.url("assignment_response", self.slot.pk), {"status": "CONFIRMED"})
        self.review(item, member=self.replacement)
        self.assertTrue(EventAssignment.objects.filter(pk=self.slot.pk, status="CONFIRMED").exists())
        self.assertFalse(EventAssignment.objects.filter(event=self.event, member=self.replacement).exists())

    def test_assignment_removal_and_cancelled_event_do_not_allow_approval(self):
        item = self.request_swap()
        self.client.force_login(self.leader.user)
        self.client.post(self.url("assignment_remove", self.slot.pk))
        item.refresh_from_db()
        self.assertIsNone(item.assignment_id)
        self.assertEqual(item.status, SubstitutionRequest.Status.CANCELLED)
        self.review(item, member=self.replacement)
        self.assertFalse(EventAssignment.objects.filter(event=self.event, member=self.replacement).exists())

    def test_event_cancellation_closes_pending_request(self):
        item = self.request_swap()
        self.client.force_login(self.leader.user)
        self.client.post(self.url("event_remove", self.event.pk), {"operation": "cancel"})
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.CANCELLED)
        self.review(item, member=self.replacement)
        self.assertFalse(EventAssignment.objects.filter(event=self.event, member=self.replacement).exists())

    def test_admin_can_approve_and_stale_membership_is_rechecked(self):
        item = self.request_swap()
        TeamMember.objects.filter(pk=self.replacement.pk).update(is_active=False)
        self.assertEqual(self.review(item, member=self.replacement, actor=self.admin).status_code, 200)
        self.assertTrue(EventAssignment.objects.filter(pk=self.slot.pk).exists())
        self.assertRedirects(self.review(item, member=self.other_candidate, actor=self.admin), self.url("substitution_manage"))
        item.refresh_from_db()
        self.assertEqual(item.status, SubstitutionRequest.Status.APPROVED)
        self.assertEqual(item.reviewed_by_id, self.admin.pk)

    def test_reason_length_validation(self):
        self.client.force_login(self.original.user)
        response = self.client.post(self.url("substitution_create", self.slot.pk), {"reason": "a"*301})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(SubstitutionRequest.objects.exists())

    def test_additional_team_leader_can_review_own_team_only(self):
        source = TeamMember.objects.create(user=self.original.user, team=self.additional)
        source.functions.add(self.function)
        candidate = TeamMember.objects.create(user=self.replacement.user, team=self.additional)
        candidate.functions.add(self.function)
        self.slot.delete()
        slot = EventAssignment.objects.create(event=self.event, member=source,
            function=self.function, status=EventAssignment.Status.CONFIRMED)
        self.client.force_login(source.user)
        self.client.post(self.url("substitution_create", slot.pk), {})
        item = SubstitutionRequest.objects.get()
        self.assertEqual(item.team_id, self.additional.pk)
        self.assertEqual(self.review(item, member=candidate).status_code, 404)
        self.assertRedirects(self.review(item, member=candidate, actor=self.other_leader.user),
            self.url("substitution_manage"))
        self.assertTrue(EventAssignment.objects.filter(event=self.event, member=candidate, status="PENDING").exists())

    def test_cross_membership_unavailability_excludes_same_person(self):
        item = self.request_swap()
        link = TeamMember.objects.create(user=self.replacement.user, team=self.additional)
        day = timezone.localtime(self.event.start_at).date()
        Unavailability.objects.create(member=link, start_date=day, end_date=day)
        self.assertFalse(eligible_replacements(item).filter(pk=self.replacement.pk).exists())

    def test_external_removal_closes_request_for_review(self):
        item = self.request_swap()
        # Direct/admin deletion sets the link to null even if the normal view
        # was bypassed; historical data remains but approval is impossible.
        self.slot.delete()
        item.refresh_from_db()
        self.assertIsNone(item.assignment_id)
        self.client.force_login(self.leader.user)
        self.assertNotContains(self.client.get(self.url("substitution_list")), "Motivo privado")
        self.assertContains(self.client.get(self.url("substitution_manage")+"?filtro=historico"), "Encerrada")
        self.review(item, member=self.replacement)
        self.assertFalse(EventAssignment.objects.filter(event=self.event, member=self.replacement).exists())

    def test_management_and_personal_lists_are_separate(self):
        item = self.request_swap()
        own = self.url("substitution_list")
        manage = self.url("substitution_manage")
        self.assertContains(self.client.get(own), item.reason)
        self.assertNotContains(self.client.get(own), "Analisar solicitação")
        self.assertEqual(self.client.get(manage).status_code, 403)
        self.client.force_login(self.leader.user)
        self.assertNotContains(self.client.get(own), item.reason)
        response = self.client.get(manage)
        self.assertContains(response, item.reason)
        self.assertContains(response, "Analisar solicitação")
        self.assertNotContains(response, "Cancelar solicitação")
        self.assertNotContains(self.client.get(self.url("dashboard")), f'href="{manage}"')
        self.assertNotContains(self.client.get(self.url("dashboard")), "Analisar solicitações")

    def test_management_is_scoped_and_hidden_from_members(self):
        item = self.request_swap()
        manage = self.url("substitution_manage")
        for actor in (self.other_leader.user, self.foreign.user):
            self.client.force_login(actor)
            self.assertNotContains(self.client.get(manage), item.reason)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(manage), item.reason)
        self.client.force_login(self.replacement.user)
        self.assertNotContains(self.client.get(self.url("dashboard")), f'href="{manage}"')
        self.assertEqual(self.client.get(manage).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(manage).status_code, 302)

    def test_leader_own_request_is_personal_and_managed_without_cancel_in_management(self):
        self.leader.functions.add(self.function)
        slot = EventAssignment.objects.create(event=self.event, member=self.leader,
            function=self.function, status=EventAssignment.Status.CONFIRMED)
        self.client.force_login(self.leader.user)
        self.client.post(self.url("substitution_create", slot.pk), {"reason": "Pedido do líder"})
        personal = self.client.get(self.url("substitution_list"))
        self.assertContains(personal, "Pedido do líder")
        self.assertContains(personal, "Cancelar solicitação")
        self.assertNotContains(personal, "Analisar solicitação")
        management = self.client.get(self.url("substitution_manage"))
        self.assertContains(management, "Pedido do líder")
        self.assertContains(management, "Analisar solicitação")
        self.assertNotContains(management, "Cancelar solicitação")

    def decline(self):
        self.client.force_login(self.original.user)
        response = self.client.post(self.url("assignment_response", self.slot.pk), {"status": "DECLINED"})
        self.assertEqual(response.status_code, 302)
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.status, "DECLINED")

    def test_refusal_and_replacement_in_event_without_a_separate_request(self):
        self.decline()
        self.decline()
        self.assertFalse(SubstitutionRequest.objects.exists())
        notice = EventUpdateNotice.objects.get(kind=EventUpdateNotice.Kind.DECLINED)
        self.assertEqual(notice.recipient, self.leader.user)
        self.assertEqual(notice.event, self.event)
        self.assertNotIn(self.slot.notes, notice.message)
        self.assertContains(self.client.get(self.url("my_assignments")), "Recusada")
        detail = self.url("event_detail", self.event.pk)
        fill = self.url("fill_vacancy", self.slot.pk)
        self.assertNotContains(self.client.get(detail), fill)
        self.client.force_login(self.leader.user)
        page = self.client.get(detail)
        self.assertContains(page, "Recusada")
        self.assertContains(page, "Preencher vaga de Bateria")
        self.assertNotContains(page, "Gerenciar substituições")
        self.assertEqual(self.client.get(fill).status_code, 405)
        for person in (self.replacement, self.other_candidate):
            reply = self.client.post(fill, {"replacement": person.pk})
            self.assertEqual(reply.status_code, 302)
            self.assertIn("#equipe-", reply.url)
        self.slot.refresh_from_db()
        new = self.slot.replaced_by
        self.assertEqual((new.member, new.function, new.status), (self.replacement, self.function, "PENDING"))
        self.assertFalse(new.notes)
        self.assertEqual(self.event.assignments.count(), 2)
        page = self.client.get(detail)
        self.assertEqual(page.context["coordination"]["total"], 1)
        self.assertContains(page, "Vaga preenchida")
        self.assertNotContains(page, fill)
        self.client.force_login(self.original.user)
        self.client.post(self.url("assignment_response", self.slot.pk), {"status": "CONFIRMED"})
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.status, "DECLINED")
        self.client.force_login(self.replacement.user)
        self.client.post(self.url("assignment_response", new.pk), {"status": "CONFIRMED"})
        self.client.force_login(self.leader.user)
        self.assertEqual(self.client.get(detail).context["coordination"]["percentage"], 100)
        self.client.post(self.url("assignment_remove", new.pk))
        self.slot.refresh_from_db()
        self.assertIsNone(self.slot.replaced_by_id)
        self.assertContains(self.client.get(detail), fill)

    def test_leader_must_manage_the_vacancy_and_candidate_must_still_be_eligible(self):
        self.decline()
        fill = self.url("fill_vacancy", self.slot.pk)
        for actor in (self.original, self.other_leader, self.foreign):
            self.client.force_login(actor.user)
            self.assertEqual(self.client.post(fill, {"replacement": self.replacement.pk}).status_code, 404)
        self.client.force_login(self.leader.user)
        self.assertEqual(self.client.post(fill, {"replacement": "x"}).status_code, 400)
        day = timezone.localdate(self.event.start_at)
        Unavailability.objects.create(member=self.replacement, start_date=day, end_date=day)
        self.other_candidate.is_active = False
        self.other_candidate.save(update_fields=["is_active"])
        for candidate in (self.original, self.replacement, self.other_candidate, self.unqualified,
                          self.other_leader, self.foreign):
            self.assertEqual(self.client.post(fill, {"replacement": candidate.pk}).status_code, 302)
        self.assertEqual(self.event.assignments.count(), 1)

    def test_no_replacement_after_reconfirmation_or_for_guests_drafts_or_closed_events(self):
        self.decline()
        fill = self.url("fill_vacancy", self.slot.pk)
        data = {"replacement": self.replacement.pk}
        self.client.post(self.url("assignment_response", self.slot.pk), {"status": "CONFIRMED"})
        self.client.force_login(self.leader.user)
        self.assertEqual(self.client.post(fill, data).status_code, 302)
        self.decline()
        self.client.force_login(self.leader.user)
        self.event.guest_teams.add(self.team)
        self.assertEqual(self.client.post(fill, data).status_code, 302)
        self.event.guest_teams.clear()
        for change in ({"is_published": False}, {"is_published": True, "status": Event.Status.CANCELLED},
                       {"status": Event.Status.SCHEDULED, "start_at": timezone.now() - timedelta(days=2),
                        "end_at": timezone.now() - timedelta(days=1)}):
            Event.objects.filter(pk=self.event.pk).update(**change)
            self.assertEqual(self.client.post(fill, data).status_code, 404)
        self.assertEqual(self.event.assignments.count(), 1)

    def test_manual_addition_covers_vacancy_and_declined_person_is_not_suggested_again(self):
        from escalas.smart_roster import eligible_members
        self.original.functions.add(self.other_function)
        self.decline()
        self.assertNotIn(self.original, eligible_members(self.event, self.team))
        self.client.force_login(self.leader.user)
        detail = self.url("event_detail", self.event.pk)
        response = self.client.post(detail, {"member": self.replacement.pk, "function": self.function.pk})
        self.assertEqual(response.status_code, 302)
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.replaced_by.member, self.replacement)
        self.assertNotContains(self.client.get(detail), "Preencher vaga de Bateria")
