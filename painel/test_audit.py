"""Administrative audit regression tests. Use only config.test_settings."""
import json
from datetime import timedelta

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event
from igrejas.models import Church
from musicas.models import EventSong, Song
from usuarios.models import TeamInvitation
from .audit import ACTOR, audit_actor
from .audit_middleware import AuditMiddleware
from .models import AuditEntry


class AuditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="audit_admin", password="Test-audit-only-843!")
        cls.leader = users.create_user(username="audit_leader", first_name="Líder Teste")
        cls.member = users.create_user(username="audit_member", email="private-member@example.test")
        cls.staff = users.create_user(username="audit_staff", is_staff=True)
        cls.church = Church.objects.create(name="Igreja de teste")
        cls.team = Team.objects.create(church=cls.church, name="Louvor")
        cls.function = MinistryFunction.objects.create(name="Tenor", category=MinistryFunction.Category.VOCAL)
        cls.leader_link = TeamMember.objects.create(team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)
        cls.member_link = TeamMember.objects.create(team=cls.team, user=cls.member)
        start = timezone.now() + timedelta(days=5)
        cls.event = Event.objects.create(team=cls.team, title="Culto de teste", event_type=Event.EventType.SERVICE,
                                         start_at=start, end_at=start + timedelta(hours=2))
        cls.song = Song.objects.create(team=cls.team, title="Canção de teste")

    def url(self, name="audit_history", *args):
        return reverse("painel:" + name, args=args)

    def entry(self, target, action="update"):
        return AuditEntry.objects.get(target_type=target._meta.label_lower, target_id=target.pk, action=action)

    def test_only_active_superuser_can_view_history(self):
        self.assertEqual(self.client.get(self.url()).status_code, 302)
        for person in (self.leader, self.member, self.staff):
            self.client.force_login(person)
            self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(self.url())
        self.assertContains(response, "Histórico e auditoria")
        self.assertIn("no-store", response["Cache-Control"])

    def test_menu_link_is_admin_only(self):
        for person in (self.leader, self.member, self.staff):
            self.client.force_login(person)
            self.assertNotContains(self.client.get(self.url("dashboard")), self.url())
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url("dashboard")), self.url())

    def test_no_interface_to_modify_or_delete_history(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url(), {"action": "delete"}).status_code, 405)
        self.assertFalse(admin.site.is_registered(AuditEntry))
        self.assertFalse(AuditEntry.objects.exists())

    def test_leader_publication_records_actor_and_exact_change(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url("event_publish", self.event.pk)).status_code, 302)
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_published)
        row = self.entry(self.event)
        self.assertEqual((row.actor_id, row.actor_name), (self.leader.pk, "Líder Teste"))
        self.assertEqual(row.references["team_id"], self.team.pk)
        self.assertEqual(row.changes, [{"field": "is_published", "before": False, "after": True, "redacted": False}])
        self.client.post(self.url("event_publish", self.event.pk))
        self.assertEqual(AuditEntry.objects.count(), 1)

    def test_get_invalid_or_unauthorized_mutations_are_not_logged(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(self.url("event_publish", self.event.pk)).status_code, 404)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(self.url("event_publish", self.event.pk)).status_code, 405)
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.leader)
        self.assertEqual(secure.post(self.url("event_publish", self.event.pk)).status_code, 403)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_published)
        self.assertFalse(AuditEntry.objects.exists())

    def test_only_persisted_changes_are_logged_and_content_is_redacted(self):
        with audit_actor(self.leader):
            self.song.notes = "PRIVATE-NOTE-CONTENT"
            self.song.chord_text = "PRIVATE-CHORD-CONTENT"
            self.song.bpm = 88
            self.song.save(update_fields=["notes", "chord_text"])
        row = self.entry(self.song)
        self.assertEqual({change["field"] for change in row.changes}, {"notes", "chord_text"})
        self.assertTrue(all(change == {"field": change["field"], "redacted": True} for change in row.changes))
        self.assertNotIn("PRIVATE-", json.dumps(row.changes))
        self.song.refresh_from_db()
        self.assertIsNone(self.song.bpm)

    def test_unmodified_save_does_not_generate_event(self):
        with audit_actor(self.leader):
            self.song.save()
        self.assertFalse(AuditEntry.objects.exists())

    def test_member_removal_preserves_historical_identifiers(self):
        pk = self.member_link.pk
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url("member_remove", pk), {"confirm": "yes"}).status_code, 302)
        self.assertFalse(TeamMember.objects.filter(pk=pk).exists())
        row = AuditEntry.objects.get(target_type="equipe.teammember", target_id=pk, action="delete")
        self.assertEqual(row.actor_id, self.leader.pk)
        self.assertEqual(row.references, {"user_id": self.member.pk, "team_id": self.team.pk})

    def test_actor_deletion_does_not_erase_records(self):
        actor = get_user_model().objects.create_user(username="temporary_audit_actor")
        pk = actor.pk
        with audit_actor(actor):
            song = Song.objects.create(team=self.team, title="Audit retained")
        actor.delete()
        row = self.entry(song, "create")
        self.assertEqual((row.actor_id, row.actor_name), (pk, "temporary_audit_actor"))

    def test_function_changes_track_relationships_and_ignore_no_op(self):
        with audit_actor(self.leader):
            self.member_link.functions.add(self.function)
            self.member_link.functions.add(self.function)
            self.member_link.functions.clear()
        rows = list(AuditEntry.objects.filter(target_type="equipe.teammember", target_id=self.member_link.pk).order_by("pk"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].changes, [{"field": "functions", "before": [], "after": [self.function.pk], "redacted": False}])
        self.assertEqual(rows[1].changes[0]["after"], [])

    def test_reverse_relation_changes_are_tracked(self):
        field = TeamMember._meta.get_field("functions")
        manager = getattr(self.function, field.remote_field.get_accessor_name())
        with audit_actor(self.admin):
            manager.add(self.member_link)
        row = self.entry(self.member_link)
        self.assertEqual(row.changes[0]["after"], [self.function.pk])

    def test_invitation_bulk_revocation_is_logged_without_token_or_email(self):
        invitation, token = TeamInvitation.issue(team=self.team, email=self.member.email, invited_by=self.leader)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url("invitation_revoke", invitation.pk)).status_code, 302)
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.revoked_at)
        row = self.entry(invitation)
        self.assertEqual([change["field"] for change in row.changes], ["revoked_at"])
        serialized = json.dumps({"changes": row.changes, "references": row.references})
        for secret in (token, invitation.token_hash, self.member.email):
            self.assertNotIn(secret, serialized)

    def test_repertoire_reordering_logs_final_positions_only(self):
        first = EventSong.objects.create(event=self.event, song=self.song, position=1)
        second_song = Song.objects.create(team=self.team, title="Segunda canção")
        second = EventSong.objects.create(event=self.event, song=second_song, position=2)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url("repertoire_move", self.event.pk, first.pk), {"direction": "down"}).status_code, 302)
        self.assertEqual(AuditEntry.objects.count(), 2)
        for item, before, after in ((first, 1, 2), (second, 2, 1)):
            self.assertEqual(self.entry(item).changes, [{"field": "position", "before": before, "after": after, "redacted": False}])

    def test_transaction_rollback_removes_audit_rows_together_with_changes(self):
        with audit_actor(self.leader):
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    self.song.bpm = 90
                    self.song.save(update_fields=["bpm"])
                    self.assertTrue(AuditEntry.objects.exists())
                    raise RuntimeError("rollback")
        self.song.refresh_from_db()
        self.assertIsNone(self.song.bpm)
        self.assertFalse(AuditEntry.objects.exists())
        self.assertIsNone(ACTOR.get())

    def test_middleware_rolls_back_server_failure_and_clears_actor(self):
        request = RequestFactory().post("/test/")
        request.user = self.leader
        def fail(_request):
            Song.objects.create(team=self.team, title="Rolled back")
            return HttpResponse(status=500)
        self.assertEqual(AuditMiddleware(fail)(request).status_code, 500)
        self.assertFalse(Song.objects.filter(title="Rolled back").exists())
        self.assertFalse(AuditEntry.objects.exists())
        self.assertIsNone(ACTOR.get())

    def test_history_filters_by_actor_area_action_and_period(self):
        with audit_actor(self.leader):
            self.song.bpm = 92
            self.song.save(update_fields=["bpm"])
        with audit_actor(self.admin):
            self.event.is_published = True
            self.event.save(update_fields=["is_published"])
        self.client.force_login(self.admin)
        today = timezone.localdate().isoformat()
        response = self.client.get(self.url(), {"actor": str(self.leader.pk), "target_type": "musicas.song",
            "action": "update", "target_id": self.song.pk, "start": today, "end": today})
        self.assertEqual([row.target_id for row in response.context["entries"]], [self.song.pk])
        self.assertContains(response, "92")
        invalid = self.client.get(self.url(), {"start": "2026-12-12", "end": "2026-12-11"})
        self.assertEqual(invalid.context["entries"], [])
        self.assertEqual(AuditEntry.objects.count(), 2)

    def test_user_security_flags_are_audited_but_password_is_not(self):
        with audit_actor(self.admin):
            self.member.is_active = False
            self.member.set_password("SECRET-DO-NOT-LOG-834")
            self.member.save(update_fields=["is_active", "password"])
        row = self.entry(self.member)
        self.assertEqual(row.changes, [{"field": "is_active", "before": True, "after": False, "redacted": False}])
        self.assertNotIn("password", json.dumps(row.changes))

    def test_background_mutations_without_actor_are_not_attributed(self):
        self.song.bpm = 100
        self.song.save(update_fields=["bpm"])
        self.assertFalse(AuditEntry.objects.exists())
