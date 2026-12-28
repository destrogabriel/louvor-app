"""Run only with config.test_settings (SQLite and in-memory mail)."""
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from usuarios.models import TeamInvitation


@override_settings(DEFAULT_FROM_EMAIL="louvor-test@example.com")
class MemberLifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        church = Church.objects.create(name="Igreja A")
        other_church = Church.objects.create(name="Igreja B")
        cls.team = Team.objects.create(church=church, name="Base X")
        cls.other_team = Team.objects.create(church=other_church, name="Base Y")
        cls.leader = users.create_user(username="leader_remove")
        cls.member = users.create_user(username="member_remove", email="member@example.com", password="Long-test-pass-198!", verified_email="member@example.com")
        cls.other_leader = users.create_user(username="leader_other")
        cls.admin = users.create_superuser(username="admin_remove", password="Long-test-pass-198!")
        cls.fn = MinistryFunction.objects.create(name="Bateria", category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name="Tenor", category=MinistryFunction.Category.VOCAL)
        cls.leader_link = TeamMember.objects.create(team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(team=cls.other_team, user=cls.other_leader, access_level=TeamMember.AccessLevel.LEADER)
        cls.link = TeamMember.objects.create(team=cls.team, user=cls.member)
        cls.link.functions.add(cls.fn)
        cls.other_link = TeamMember.objects.create(team=cls.other_team, user=cls.member)

    def url(self):
        return reverse("painel:member_remove", args=[self.link.pk])

    def issue(self, *, team=None, inviter=None):
        return TeamInvitation.issue(team=team or self.team, email=self.member.email, invited_by=inviter or self.leader)

    def assignment(self, *, future):
        start = timezone.now() + timedelta(days=5 if future else -5)
        event = Event.objects.create(team=self.team, title="Culto", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start + timedelta(hours=1), is_published=True)
        return EventAssignment.objects.create(event=event, member=self.link, function=self.fn, status=EventAssignment.Status.CONFIRMED)

    def send_fresh_invite(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("painel:invitation_list"), {"team": self.team.pk, "email": self.member.email, "functions": [self.voice.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        path = urlsplit(re.search(r"http://testserver/convites/aceitar/[^\s]+", mail.outbox[0].body).group()).path
        invitation = TeamInvitation.objects.filter(team=self.team, revoked_at__isnull=True, accepted_at__isnull=True).get()
        return invitation, path

    def accept(self, path):
        self.client.logout()
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(path).status_code, 302)
        return self.client.post(reverse("painel:invitation_register"))

    def test_leader_sees_remove_button(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("painel:member_manage", args=[self.member.pk]))
        self.assertContains(response, self.url())

    def test_get_and_unconfirmed_post_do_not_remove(self):
        self.client.force_login(self.leader)
        self.assertContains(self.client.get(self.url()), "Excluir integrante")
        self.assertEqual(self.client.post(self.url(), {}).status_code, 200)
        self.assertTrue(TeamMember.objects.filter(pk=self.link.pk).exists())

    def test_removal_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.leader)
        self.assertEqual(client.post(self.url(), {"confirm": "yes"}).status_code, 403)
        self.assertTrue(TeamMember.objects.filter(pk=self.link.pk).exists())

    def test_member_and_other_leader_cannot_remove(self):
        for actor in (self.member, self.other_leader):
            self.client.force_login(actor)
            self.assertEqual(self.client.post(self.url(), {"confirm": "yes"}).status_code, 404)
        self.assertTrue(TeamMember.objects.filter(pk=self.link.pk).exists())

    def test_leadership_is_protected(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(reverse("painel:member_remove", args=[self.leader_link.pk]), {"confirm": "yes"}).status_code, 404)

    def test_unused_membership_deleted_and_pending_invite_revoked(self):
        old, _ = self.issue()
        other, _ = self.issue(team=self.other_team, inviter=self.other_leader)
        accepted, _ = self.issue()
        accepted.accepted_at = timezone.now()
        accepted.accepted_by = self.member
        accepted.save(update_fields=["accepted_at", "accepted_by"])
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url(), {"confirm": "yes"}).status_code, 302)
        self.assertFalse(TeamMember.objects.filter(pk=self.link.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.member.pk, is_active=True).exists())
        self.assertTrue(TeamMember.objects.filter(pk=self.other_link.pk, is_active=True).exists())
        old.refresh_from_db(); other.refresh_from_db(); accepted.refresh_from_db()
        self.assertIsNotNone(old.revoked_at)
        self.assertIsNone(other.revoked_at)
        self.assertIsNotNone(accepted.accepted_at)
        self.assertIsNone(accepted.revoked_at)
        invite, path = self.send_fresh_invite()
        self.assertFalse(invite.allow_reactivation)
        self.assertEqual(self.accept(path).status_code, 302)
        self.assertEqual(TeamMember.objects.get(user=self.member, team=self.team).access_level, TeamMember.AccessLevel.MEMBER)

    def test_historical_membership_inactivated_and_reinvited(self):
        assignment = self.assignment(future=False)
        old, old_token = self.issue()
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url(), {"confirm": "yes"}).status_code, 302)
        self.link.refresh_from_db(); old.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.assertIsNotNone(self.link.removed_at)
        self.assertIsNotNone(old.revoked_at)
        self.assertTrue(EventAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertContains(self.client.get(reverse("painel:invitation_accept", args=[old_token]), follow=True), "Convite indisponível")
        invitation, path = self.send_fresh_invite()
        self.assertTrue(invitation.allow_reactivation)
        self.assertEqual(self.accept(path).status_code, 302)
        self.link.refresh_from_db(); invitation.refresh_from_db()
        self.assertTrue(self.link.is_active)
        self.assertIsNone(self.link.removed_at)
        self.assertFalse(self.link.functions.exists())  # Assign new roles after reactivation.
        self.assertIsNotNone(invitation.accepted_at)
        self.assertTrue(EventAssignment.objects.filter(pk=assignment.pk, member=self.link, function=self.fn).exists())

    def test_open_assignment_blocks_removal(self):
        assignment = self.assignment(future=True)
        self.client.force_login(self.leader)
        self.assertContains(self.client.post(self.url(), {"confirm": "yes"}), "escalações pendentes ou confirmadas")
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_active)
        self.assertTrue(EventAssignment.objects.filter(pk=assignment.pk).exists())

    def test_unavailability_preserved(self):
        today = timezone.localdate()
        item = Unavailability.objects.create(member=self.link, start_date=today, end_date=today)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url(), {"confirm": "yes"}).status_code, 302)
        self.link.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.assertTrue(Unavailability.objects.filter(pk=item.pk).exists())

    def test_legacy_invite_cannot_reactivate_inactive_membership(self):
        old, token = self.issue()
        self.link.is_active = False; self.link.save(update_fields=["is_active"])
        response = self.accept(reverse("painel:invitation_accept", args=[token]))
        self.assertContains(response, "Solicite um novo convite de reativação")
        self.link.refresh_from_db(); old.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.assertIsNone(old.accepted_at)

    def test_inactive_leadership_cannot_be_restored_by_invite(self):
        self.link.is_active = False; self.link.access_level = TeamMember.AccessLevel.LEADER
        self.link.save(update_fields=["is_active", "access_level"])
        invite, path = self.send_fresh_invite()
        self.assertFalse(invite.allow_reactivation)
        self.assertContains(self.accept(path), "Vínculo inativo")
        self.link.refresh_from_db()
        self.assertFalse(self.link.is_active)

    def test_existing_active_membership_preserves_functions(self):
        invite, path = self.send_fresh_invite()
        self.assertFalse(invite.allow_reactivation)
        self.assertEqual(self.accept(path).status_code, 302)
        self.assertEqual(list(self.link.functions.all()), [self.fn])

    def test_email_copy_and_login_recovery_link(self):
        _, path = self.send_fresh_invite()
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("Você foi convidado!", html)
        self.assertNotIn("Seu líder convidou", html)
        self.client.logout()
        self.assertContains(self.client.get(reverse("painel:login")), reverse("painel:password_reset"))

    def test_verified_user_can_reset_password(self):
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        path = urlsplit(re.search(r"http://testserver/redefinir-senha/[^\s]+", mail.outbox[0].body).group()).path
        response = self.client.get(path, follow=True)
        self.assertContains(response, "Crie uma nova senha")
        self.assertEqual(self.client.post(response.redirect_chain[-1][0], {"new_password1": "New-long-pass-835!", "new_password2": "New-long-pass-835!"}).status_code, 302)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password("New-long-pass-835!"))

    def test_unverified_email_never_receives_reset(self):
        self.member.verified_email = ""
        self.member.save(update_fields=["verified_email"])
        self.assertEqual(self.client.post(reverse("painel:password_reset"), {"email": self.member.email}).status_code, 302)
        self.assertEqual(len(mail.outbox), 0)


    def test_admin_force_removes_only_open_assignments_and_archives_history(self):
        future = self.assignment(future=True)
        draft = self.assignment(future=True)
        draft.event.is_published = False
        draft.event.save(update_fields=["is_published"])
        draft.status = EventAssignment.Status.PENDING
        draft.save(update_fields=["status"])
        past = self.assignment(future=False)
        cancelled = self.assignment(future=True)
        cancelled.event.status = Event.Status.CANCELLED
        cancelled.event.save(update_fields=["status"])
        declined = self.assignment(future=True)
        declined.status = EventAssignment.Status.DECLINED
        declined.save(update_fields=["status"])
        other_event = Event.objects.create(team=self.other_team, title="Outro culto", event_type=Event.EventType.SERVICE,
            start_at=future.event.start_at, end_at=future.event.end_at, is_published=True)
        self.other_link.functions.add(self.fn)
        other_assignment = EventAssignment.objects.create(event=other_event, member=self.other_link, function=self.fn)
        self.link.is_active = False
        self.link.save(update_fields=["is_active"])
        old, _ = self.issue()
        self.client.force_login(self.admin)
        confirmation = self.client.get(self.url())
        self.assertContains(confirmation, "Rascunho")
        self.assertContains(confirmation, "Remover integrante e escalações")
        self.assertEqual(confirmation.context["open_count"], 2)
        self.assertEqual(self.client.post(self.url(), {"confirm": "yes"}).status_code, 200)
        self.assertTrue(EventAssignment.objects.filter(pk=future.pk).exists())
        response = self.client.post(self.url(), {"confirm": "yes", "force_remove": "yes"})
        self.assertEqual(response.status_code, 302)
        self.link.refresh_from_db(); old.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.assertIsNotNone(self.link.removed_at)
        self.assertIsNotNone(old.revoked_at)
        self.assertFalse(EventAssignment.objects.filter(pk__in=[future.pk, draft.pk]).exists())
        self.assertEqual(EventAssignment.objects.filter(pk__in=[past.pk, cancelled.pk, declined.pk, other_assignment.pk]).count(), 4)
        self.assertEqual(Event.objects.filter(pk__in=[future.event_id, draft.event_id]).count(), 2)
        self.assertTrue(TeamMember.objects.filter(pk=self.other_link.pk, is_active=True).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.member.pk, is_active=True).exists())
        management = self.client.get(reverse("painel:member_manage", args=[self.member.pk]))
        self.assertEqual([m.pk for m in management.context["memberships"]], [self.other_link.pk])
        self.assertEqual(self.client.get(reverse("painel:member_edit", args=[self.link.pk])).status_code, 404)

    def test_leader_cannot_force_even_with_forged_post(self):
        assignment = self.assignment(future=True)
        self.client.force_login(self.leader)
        self.assertContains(self.client.get(self.url()), "solicite a remoção forçada ao administrador")
        response = self.client.post(self.url(), {"confirm": "yes", "force_remove": "yes"})
        self.assertEqual(response.status_code, 200)
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_active)
        self.assertIsNone(self.link.removed_at)
        self.assertTrue(EventAssignment.objects.filter(pk=assignment.pk).exists())

    def test_leader_can_deactivate_only_team_membership(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("painel:member_edit", args=[self.link.pk]), {
            "user": self.member.pk, "functions": [self.fn.pk],
        })
        self.assertEqual(response.status_code, 302)
        self.link.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.assertIsNone(self.link.removed_at)
        self.assertTrue(TeamMember.objects.filter(pk=self.other_link.pk, is_active=True).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.member.pk, is_active=True).exists())

    def test_force_without_history_deletes_link_but_preserves_event(self):
        assignment = self.assignment(future=True)
        self.client.force_login(self.admin)
        response = self.client.post(self.url(), {"confirm": "yes", "force_remove": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(TeamMember.objects.filter(pk=self.link.pk).exists())
        self.assertTrue(Event.objects.filter(pk=assignment.event_id).exists())
