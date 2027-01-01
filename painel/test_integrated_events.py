"""Run only with: python manage.py test painel.test_integrated_events --settings=config.test_settings"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember, MinistryFunction
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment
from escalas.publication import own_future_assignments, visible_events_for
from igrejas.models import Church
from musicas.models import Song, EventSong
from musicas.permissions import library_for
from notificacoes.models import EventUpdateNotice
from painel.agenda_forms import AssignmentForm, EventForm
from painel.music_forms import SongForm


class IntegratedEventTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.church = Church.objects.create(name="Igreja A")
        cls.other_church = Church.objects.create(name="Igreja B")
        cls.base = Team.objects.create(name="Base X", church=cls.church)
        cls.vocal = Team.objects.create(name="Louvor", church=cls.church)
        cls.base_y = Team.objects.create(name="Base Y", church=cls.church)
        cls.other_team = Team.objects.create(name="Outra equipe", church=cls.other_church)
        user_model = get_user_model()
        cls.admin = user_model.objects.create_superuser(username="admin_test", password="test12345")
        cls.base_leader = user_model.objects.create_user(username="base_leader")
        cls.vocal_leader = user_model.objects.create_user(username="vocal_leader")
        cls.singer = user_model.objects.create_user(username="singer")
        cls.outsider = user_model.objects.create_user(username="outsider")
        cls.bassist = user_model.objects.create_user(username="bassist")
        cls.fn = MinistryFunction.objects.create(name="Vocal", category=MinistryFunction.Category.VOCAL)
        cls.fn2 = MinistryFunction.objects.create(name="Baixo", category=MinistryFunction.Category.INSTRUMENT)
        for user, team in [(cls.base_leader, cls.base), (cls.vocal_leader, cls.vocal)]:
            TeamMember.objects.create(user=user, team=team, access_level=TeamMember.AccessLevel.LEADER)
        cls.singer_member = TeamMember.objects.create(user=cls.singer, team=cls.vocal)
        cls.singer_member.functions.add(cls.fn, cls.fn2)
        cls.base_member = TeamMember.objects.create(user=cls.bassist, team=cls.base)
        cls.base_member.functions.add(cls.fn2)
        cls.other_member = TeamMember.objects.create(user=cls.outsider, team=cls.other_team)
        cls.other_member.functions.add(cls.fn)
        cls.song = Song.objects.create(team=cls.base_y, title="Música comum", original_key="G")
        cls.other_song = Song.objects.create(team=cls.other_team, title="Música privada")
        cls.start = timezone.now() + timedelta(days=5)
        cls.event = Event.objects.create(team=cls.base, title="Culto integrado", event_type=Event.EventType.SERVICE,
                                         start_at=cls.start, end_at=cls.start + timedelta(hours=2))
        cls.event.additional_teams.add(cls.vocal)

    def post_assignment(self, user, member, function):
        self.client.force_login(user)
        return self.client.post(reverse("painel:event_detail", args=[self.event.pk]),
                                {"member": member.pk, "function": function.pk, "notes": ""})

    def add_assignment(self, member=None, function=None):
        obj = EventAssignment(event=self.event, member=member or self.singer_member, function=function or self.fn)
        obj.full_clean()
        obj.save()
        return obj

    def publish(self):
        self.client.force_login(self.base_leader)
        response = self.client.post(reverse("painel:event_publish", args=[self.event.pk]))
        self.assertEqual(response.status_code, 302)
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_published)

    def event_data(self, extra):
        return {"team": self.base.pk, "additional_teams": extra, "title": "Culto novo",
                "event_type": Event.EventType.SERVICE,
                "start_at": timezone.localtime(self.start).strftime("%Y-%m-%dT%H:%M"),
                "end_at": timezone.localtime(self.start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
                "location": "", "notes": ""}

    def test_legacy_primary_team_without_additional_teams(self):
        event = Event.objects.create(team=self.base, title="Antigo", event_type="SERVICE", start_at=self.start,
                                     end_at=self.start + timedelta(hours=1), is_published=True)
        self.assertEqual(event.team_names, "Base X")
        self.assertIn(event, visible_events_for(self.bassist))
        self.assertNotIn(event, visible_events_for(self.singer))

    def test_create_event_additional_team_same_church(self):
        self.client.force_login(self.base_leader)
        response = self.client.post(reverse("painel:event_create"), self.event_data([self.vocal.pk]))
        self.assertEqual(response.status_code, 302)
        event = Event.objects.get(title="Culto novo")
        self.assertEqual(list(event.additional_teams.all()), [self.vocal])
        self.assertFalse(event.is_published)

    def test_other_church_rejected_even_for_admin(self):
        form = EventForm(self.event_data([self.other_team.pk]), teams=teams_for(self.admin, leaders_only=True))
        self.assertFalse(form.is_valid())
        self.assertIn("additional_teams", form.errors)
        with self.assertRaises(ValidationError):
            EventAssignment(event=self.event, member=self.other_member, function=self.fn).full_clean()

    def test_draft_visibility_and_publication(self):
        self.assertIn(self.event, visible_events_for(self.base_leader))
        self.assertIn(self.event, visible_events_for(self.vocal_leader))
        self.assertNotIn(self.event, visible_events_for(self.singer))
        self.add_assignment()
        self.publish()
        self.assertIn(self.event, visible_events_for(self.singer))
        self.assertNotIn(self.event, visible_events_for(self.outsider))

    def test_assignments_permissions(self):
        self.assertEqual(self.post_assignment(self.base_leader, self.singer_member, self.fn).status_code, 200)
        self.assertFalse(self.event.assignments.exists())
        self.assertEqual(self.post_assignment(self.vocal_leader, self.singer_member, self.fn).status_code, 302)
        self.assertEqual(self.post_assignment(self.base_leader, self.base_member, self.fn2).status_code, 302)
        self.assertEqual(self.event.assignments.count(), 2)
        singer_assignment = self.event.assignments.get(member=self.singer_member)
        self.client.force_login(self.base_leader)
        self.assertEqual(self.client.post(reverse("painel:assignment_remove", args=[singer_assignment.pk])).status_code, 404)
        self.client.force_login(self.vocal_leader)
        self.assertEqual(self.client.post(reverse("painel:assignment_remove", args=[singer_assignment.pk])).status_code, 302)

    def test_cannot_remove_team_with_assignments(self):
        self.add_assignment()
        form = EventForm(self.event_data([]), instance=self.event, teams=teams_for(self.base_leader, leaders_only=True))
        self.assertFalse(form.is_valid())
        self.assertIn("additional_teams", form.errors)

    def test_shared_library_and_repertoire(self):
        self.assertIn(self.song, library_for(self.singer))
        self.assertNotIn(self.other_song, library_for(self.singer))
        self.client.force_login(self.vocal_leader)
        url = reverse("painel:repertoire_add_from_library", args=[self.song.pk])
        response = self.client.post(url, {"event": self.event.pk, "execution_key": "D", "notes": ""})
        self.assertEqual(response.status_code, 302)
        item = EventSong.objects.get(event=self.event, song=self.song)
        self.assertEqual(item.execution_key, "D")
        self.publish()
        self.client.force_login(self.singer)
        response = self.client.get(reverse("painel:repertoire", args=[self.event.pk]))
        self.assertContains(response, self.song.title)
        self.assertEqual(self.client.get(reverse("painel:repertoire_add_from_library", args=[self.other_song.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("painel:repertoire_remove", args=[self.event.pk, item.pk])).status_code, 404)
        self.client.force_login(self.vocal_leader)
        self.assertEqual(self.client.post(reverse("painel:repertoire_remove", args=[self.event.pk, item.pk])).status_code, 302)
        self.assertTrue(Song.objects.filter(pk=self.song.pk).exists())
        self.assertFalse(EventSong.objects.filter(pk=item.pk).exists())

    def test_duplicate_library_title_across_teams(self):
        form = SongForm({"title": self.song.title, "artist": "", "original_key": "G", "is_active": "on"}, team=self.vocal)
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_dashboard_no_duplicate_event_and_cancel_notice(self):
        self.add_assignment()
        self.add_assignment(function=self.fn2)
        self.publish()
        Event.objects.create(team=self.vocal, title="Sem escala", event_type="SERVICE", start_at=self.start,
                             end_at=self.start + timedelta(hours=2), is_published=True)
        self.client.force_login(self.singer)
        response = self.client.get(reverse("painel:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_events"], 1)
        self.assertEqual(response.context["pending"], 2)
        self.assertEqual([e.pk for e in response.context["upcoming_events"]], [self.event.pk])
        self.assertEqual(own_future_assignments(self.singer).count(), 2)
        self.client.force_login(self.base_leader)
        response = self.client.post(reverse("painel:event_remove", args=[self.event.pk]), {"operation": "cancel"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(EventUpdateNotice.objects.filter(event=self.event, recipient=self.singer).count(), 1)
        self.assertFalse(own_future_assignments(self.singer).exists())

    def test_only_admin_can_create_recurring_events_with_participants(self):
        data = self.event_data([self.vocal.pk])
        data.update({"title": "Culto recorrente", "frequency": "weekly", "occurrences": 2, "action": "create"})
        url = reverse("painel:recurring_event_create")
        self.client.force_login(self.base_leader)
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertFalse(Event.objects.filter(title="Culto recorrente").exists())
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        events = Event.objects.filter(title="Culto recorrente")
        self.assertEqual(events.count(), 2)
        self.assertTrue(all(event.additional_teams.filter(pk=self.vocal.pk).exists() for event in events))


    def test_next_service_is_general_but_commitments_are_personal(self):
        self.add_assignment()
        self.publish()
        earlier = self.start - timedelta(days=1)
        # Another team in the same church: no personal assignment required.
        next_service = Event.objects.create(team=self.base_y, title="Próximo culto da igreja",
            event_type=Event.EventType.SERVICE, start_at=earlier, end_at=earlier + timedelta(hours=2),
            is_published=True)
        for title, kind, status, published, team in [
            ("Ensaio", Event.EventType.REHEARSAL, Event.Status.SCHEDULED, True, self.base_y),
            ("Cancelado", Event.EventType.SERVICE, Event.Status.CANCELLED, True, self.base_y),
            ("Rascunho", Event.EventType.SERVICE, Event.Status.SCHEDULED, False, self.base_y),
            ("Outra igreja", Event.EventType.SERVICE, Event.Status.SCHEDULED, True, self.other_team),
        ]:
            Event.objects.create(team=team, title=title, event_type=kind, status=status,
                start_at=earlier - timedelta(days=1), end_at=earlier - timedelta(days=1) + timedelta(hours=1),
                is_published=published)
        self.client.force_login(self.singer)
        response = self.client.get(reverse("painel:dashboard"))
        self.assertEqual(response.context["next_event"].pk, next_service.pk)
        self.assertEqual([event.pk for event in response.context["upcoming_events"]], [self.event.pk])
        self.assertEqual(response.context["total_events"], 1)
        self.client.force_login(self.vocal_leader)
        response = self.client.get(reverse("painel:dashboard"))
        self.assertEqual(response.context["next_event"].pk, next_service.pk)
        self.assertEqual(response.context["upcoming_events"], [])

    def test_personal_agenda_filters_unassigned_and_declined(self):
        assignment = self.add_assignment()
        self.publish()
        Event.objects.create(team=self.vocal, title="Sem escala", event_type="SERVICE", start_at=self.start,
            end_at=self.start + timedelta(hours=2), is_published=True)
        self.client.force_login(self.singer)
        url = reverse("painel:agenda_list")
        response = self.client.get(url)
        self.assertEqual([event.pk for event in response.context["events"]], [self.event.pk])
        self.assertFalse(response.context["management"])
        # A normal member cannot select management mode through the URL.
        response = self.client.get(url, {"modo": "gerenciar"})
        self.assertEqual([event.pk for event in response.context["events"]], [self.event.pk])
        self.assertFalse(response.context["management"])
        assignment.status = EventAssignment.Status.DECLINED
        assignment.save(update_fields=["status"])
        self.assertFalse(self.client.get(url).context["events"].exists())

    def test_management_agenda_preserves_drafts_and_team_scope(self):
        extra = Event.objects.create(team=self.base_y, title="Outra equipe", event_type="SERVICE",
            start_at=self.start, end_at=self.start + timedelta(hours=1))
        url = reverse("painel:agenda_list")
        self.client.force_login(self.vocal_leader)
        self.assertFalse(self.client.get(url).context["events"].exists())
        self.assertRedirects(self.client.get(url, {"modo": "gerenciar"}), reverse("painel:calendar_view"), fetch_redirect_response=False)
        day = timezone.localtime(self.start).date()
        query = {"mes": day.strftime("%Y-%m"), "dia": day.isoformat(), "modo": "rascunhos"}
        managed = self.client.get(reverse("painel:calendar_view"), query)
        self.assertEqual(list(managed.context["page_obj"]), [self.event])
        self.assertNotContains(managed, extra.title)
        self.client.force_login(self.admin)
        managed = self.client.get(reverse("painel:calendar_view"), query)
        self.assertIn(extra, managed.context["page_obj"])

    def test_calendar_shows_church_events_even_from_old_management_links(self):
        self.add_assignment()
        self.publish()
        Event.objects.create(team=self.vocal, title="Sem escala", event_type="SERVICE", start_at=self.start,
            end_at=self.start + timedelta(hours=2), is_published=True)
        local_date = timezone.localtime(self.start).date()
        query = {"mes": local_date.strftime("%Y-%m"), "dia": local_date.isoformat()}
        url = reverse("painel:calendar_view")
        self.client.force_login(self.singer)
        response = self.client.get(url, query)
        self.assertEqual(len(response.context["selected_events"]), 2)
        self.assertIn(self.event, response.context["selected_events"])
        self.client.force_login(self.vocal_leader)
        self.assertEqual(len(self.client.get(url, query).context["selected_events"]), 2)
        response = self.client.get(url, dict(query, modo="gerenciar"))
        self.assertEqual(len(response.context["selected_events"]), 2)
        self.assertNotContains(response, "modo=gerenciar")

    def test_function_choices_are_specific_to_authorized_members(self):
        inactive = MinistryFunction.objects.create(name="Inativa", category=MinistryFunction.Category.OTHER, is_active=False)
        self.base_member.functions.add(inactive)
        self.client.force_login(self.base_leader)
        url = reverse("painel:event_detail", args=[self.event.pk])
        response = self.client.get(url)
        self.assertNotContains(response, 'id="louvor-member-functions"')
        response = self.client.get(url, {"equipe": self.base.pk})
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertFalse(form.fields["function"].queryset.exists())
        self.assertEqual(form.member_functions[str(self.base_member.pk)], [[str(self.fn2.pk), self.fn2.name]])
        self.assertNotIn(str(self.singer_member.pk), form.member_functions)
        self.assertNotIn(str(self.other_member.pk), form.member_functions)
        self.assertContains(response, 'id="louvor-member-functions"')
        self.assertContains(response, 'louvor_assignment_functions.js')
        form = AssignmentForm({"member": self.base_member.pk, "function": self.fn2.pk, "notes": ""},
                              event=self.event, teams=teams_for(self.base_leader, leaders_only=True))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(list(form.fields["function"].queryset), [self.fn2])

    def test_forged_function_is_rejected(self):
        self.assertEqual(self.post_assignment(self.base_leader, self.base_member, self.fn).status_code, 200)
        self.assertFalse(self.event.assignments.exists())
        self.assertEqual(self.post_assignment(self.base_leader, self.base_member, self.fn2).status_code, 302)
        self.assertEqual(self.event.assignments.count(), 1)

    def test_library_no_longer_shows_origin_team(self):
        self.client.force_login(self.singer)
        response = self.client.get(reverse("painel:song_list"))
        self.assertContains(response, self.song.title)
        self.assertContains(response, "Repertório")
        self.assertNotContains(response, "Cadastro:")
        self.assertContains(response, self.church.name)

    def test_delete_draft_returns_to_manage_events(self):
        self.client.force_login(self.base_leader)
        response = self.client.post(reverse("painel:event_remove", args=[self.event.pk]), {"operation": "delete"})
        from .month_navigation import managed_calendar_url
        self.assertRedirects(response, managed_calendar_url(self.event), fetch_redirect_response=False)
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())

    def test_consecutive_manual_assignments_keep_authorized_team_form_open(self):
        self.client.force_login(self.vocal_leader)
        url = reverse("painel:event_detail", args=[self.event.pk])
        selected = url + f"?equipe={self.vocal.pk}"
        target = selected + "#adicionar-integrante"
        for function in (self.fn, self.fn2):
            response = self.client.post(selected, {"member": self.singer_member.pk, "function": function.pk, "notes": ""})
            self.assertRedirects(response, target, fetch_redirect_response=False)
            reopened = self.client.get(selected)
            self.assertEqual(reopened.context["form_group_id"], self.vocal.pk)
            self.assertContains(reopened, 'id="adicionar-integrante"')
        self.assertEqual(self.event.assignments.count(), 2)
        assignment = self.event.assignments.get(function=self.fn)
        response = self.client.post(reverse("painel:assignment_remove", args=[assignment.pk]), {"open_team": self.vocal.pk})
        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.assertEqual(self.event.assignments.count(), 1)

    def guest_url(self, team=None):
        return reverse("painel:event_guest_team", args=[self.event.pk, (team or self.vocal).pk])

    def guest_preview(self):
        page = self.client.get(reverse("painel:event_detail", args=[self.event.pk]))
        return next(group for group in page.context["groups"] if group["team"] == self.vocal)

    def test_guest_team_changes_require_own_leadership_and_a_future_event(self):
        from django.test import Client
        url = self.guest_url()
        for user in (self.outsider, self.singer, self.base_leader):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, {"action": "mark"}).status_code, 404)
        self.client.force_login(self.admin)
        for team in (self.other_team, self.base_y):
            self.assertEqual(self.client.post(self.guest_url(team), {"action":"mark"}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"action":"invalid"}).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(url, {"action": "mark"}).status_code, 403)
        Event.objects.filter(pk=self.event.pk).update(status="CANCELLED")
        self.assertEqual(self.client.post(url, {"action": "mark"}).status_code, 404)
        Event.objects.filter(pk=self.event.pk).update(status="SCHEDULED", start_at=timezone.now()-timedelta(hours=1))
        self.assertEqual(self.client.post(url, {"action": "mark"}).status_code, 404)
        self.assertFalse(self.event.guest_teams.exists())

    def test_guest_marker_keeps_assignments_until_explicit_confirmation(self):
        from escalas.models import SubstitutionRequest
        from painel.models import AuditEntry
        singer = self.add_assignment()
        singer.status = "CONFIRMED"
        singer.save()
        base = self.add_assignment(self.base_member, self.fn2)
        declined = self.add_assignment(self.singer_member, self.fn2)
        declined.status = "DECLINED"
        declined.save()
        self.publish()
        swap = SubstitutionRequest.objects.create(assignment=singer, event=self.event, team=self.vocal,
                                                 requester=self.singer, function=self.fn)
        self.client.force_login(self.vocal_leader)
        url = self.guest_url()
        detail = reverse("painel:event_detail", args=[self.event.pk])
        for _ in range(2):
            response = self.client.post(url, {"action":"mark", "montagem":"revisar"})
            self.assertEqual(response.url, f"{detail}?montagem=revisar#equipe-{self.vocal.pk}")
        self.assertEqual(self.event.guest_teams.count(), 1)
        self.assertEqual(self.event.assignments.count(), 3)
        self.assertTrue(any(change["field"] == "guest_teams" for entry in
                            AuditEntry.objects.filter(actor_id=self.vocal_leader.pk) for change in entry.changes))
        self.assertEqual(self.guest_preview()["guest_slots"], [singer])
        token = self.guest_preview()["guest_token"]
        self.client.post(url, {"action":"remove"})
        self.assertEqual(self.event.assignments.count(), 3)
        self.client.force_login(self.admin)
        self.client.post(url, {"action":"remove","token":token})
        self.assertEqual(self.event.assignments.count(), 3)
        self.client.force_login(self.vocal_leader)
        for _ in range(2):
            self.client.post(url, {"action":"remove", "token":token})
        self.assertEqual(set(self.event.assignments.all()), {base, declined})
        self.assertTrue(self.event.guest_teams.filter(pk=self.vocal.pk).exists())
        swap.refresh_from_db()
        self.assertEqual(swap.status, "CANCELLED")
        self.assertEqual(list(EventUpdateNotice.objects.filter(kind="REMOVED").values_list(
            "recipient_id", flat=True)), [self.singer.pk])
        self.client.force_login(self.bassist)
        page = self.client.get(detail)
        self.assertContains(page, "Base X / Equipe de louvor convidada")
        self.assertNotContains(page, "Louvor (convidada)")
        self.assertNotContains(page, "Confirmar remoção")
        self.assertNotContains(page, "Desmarcar")

    def test_guest_removal_requires_same_names_status_and_marker(self):
        self.client.force_login(self.vocal_leader)
        slot = self.add_assignment()
        self.client.post(self.guest_url(), {"action":"mark"})
        old = self.guest_preview()["guest_token"]
        slot.status = "CONFIRMED"
        slot.save()
        self.client.post(self.guest_url(), {"action":"remove","token":old})
        slot.refresh_from_db()
        old = self.guest_preview()["guest_token"]
        self.client.post(self.guest_url(), {"action":"unmark"})
        self.client.post(self.guest_url(), {"action":"mark"})
        self.client.post(self.guest_url(), {"action":"remove","token":old})
        slot.refresh_from_db()
        old = self.guest_preview()["guest_token"]
        extra = self.add_assignment(self.singer_member, self.fn2)
        self.client.post(self.guest_url(), {"action":"remove","token":old})
        self.assertSetEqual(set(self.event.assignments.all()), {slot, extra})
        self.client.post(self.guest_url(), {"action":"remove","token":self.guest_preview()["guest_token"]})
        self.assertFalse(self.event.assignments.exists())
        self.assertFalse(EventUpdateNotice.objects.exists())

    def test_guest_marker_follows_event_only_and_keeps_manual_additions_available(self):
        self.client.force_login(self.admin)
        self.client.post(self.guest_url(), {"action":"mark"})
        self.client.post(self.guest_url(self.base), {"action":"mark"})
        self.client.post(self.guest_url(self.base), {"action":"unmark"})
        self.assertEqual(self.event.guest_team_ids, {self.vocal.pk})
        self.assertEqual(self.post_assignment(self.vocal_leader, self.singer_member, self.fn).status_code, 302)
        self.assertEqual(self.event.assignments.get().member, self.singer_member)
        self.assertTrue(self.guest_preview()["is_guest"])

    def test_detaching_guest_from_draft_clears_the_marker(self):
        self.client.force_login(self.admin)
        self.event.guest_teams.add(self.vocal)
        response = self.client.post(reverse("painel:event_edit", args=[self.event.pk]), self.event_data([]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.event.guest_teams.exists())
