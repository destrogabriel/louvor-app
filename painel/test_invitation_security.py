"""Invitation regression tests. Run with config.test_settings (SQLite, locmem mail)."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from igrejas.models import Church
from usuarios.models import TeamInvitation
from .invitation_share_views import SHARE_SALT, _sign
from .account_views import SafePasswordResetForm


@override_settings(DEFAULT_FROM_EMAIL="louvor-test@example.com")
class InvitationSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja A")
        other_church = Church.objects.create(name="Igreja B")
        cls.team = Team.objects.create(church=church, name="Base X")
        cls.other_team = Team.objects.create(church=other_church, name="Louvor B")
        users = get_user_model().objects
        cls.leader = users.create_user(username="leader_a")
        cls.other_leader = users.create_user(username="leader_b")
        cls.member = users.create_user(username="member_a", email="member@example.com", password="Long-test-pass-198!")
        cls.fn = MinistryFunction.objects.create(name="Bateria", category=MinistryFunction.Category.INSTRUMENT)
        TeamMember.objects.create(team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(team=cls.other_team, user=cls.other_leader, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(team=cls.team, user=cls.member).functions.add(cls.fn)

    def invite(self, email="guest@example.com", other=False):
        invitation, token = TeamInvitation.issue(
            team=self.other_team if other else self.team,
            email=email,
            invited_by=self.other_leader if other else self.leader,
        )
        invitation.functions.add(self.fn)
        return invitation, token

    def test_list_empty_and_private(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("painel:invitation_list"))
        self.assertContains(response, "Nenhum convite pendente")
        self.assertFalse(response.context["form"].fields["functions"].required)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_pending_and_history_are_scoped(self):
        self.invite("pending@example.com")
        expired, _ = self.invite("expired@example.com")
        expired.expires_at = timezone.now() - timedelta(seconds=1)
        expired.save(update_fields=["expires_at"])
        self.invite("private@example.com", other=True)
        self.client.force_login(self.leader)
        url = reverse("painel:invitation_list")
        response = self.client.get(url)
        self.assertContains(response, "pending@example.com")
        self.assertNotContains(response, "expired@example.com")
        self.assertNotContains(response, "private@example.com")
        history = self.client.get(url, {"historico": "1"})
        self.assertContains(history, "expired@example.com")
        self.assertNotContains(history, "pending@example.com")
        self.assertNotContains(history, "private@example.com")

    def test_member_cannot_manage_invitations(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("painel:invitation_list")).status_code, 403)

    def test_cannot_revoke_or_share_other_church_invitation(self):
        invitation, _ = self.invite(other=True)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(reverse("painel:invitation_revoke", args=[invitation.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("painel:invitation_share", args=[invitation.pk])).status_code, 404)
        invitation.refresh_from_db()
        self.assertIsNone(invitation.revoked_at)

    def test_revoke_requires_post_and_csrf(self):
        invitation, _ = self.invite()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.leader)
        url = reverse("painel:invitation_revoke", args=[invitation.pk])
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        invitation.refresh_from_db()
        self.assertIsNone(invitation.revoked_at)

    def test_cannot_issue_invitation_for_other_church(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("painel:invitation_list"), {"team": self.other_team.pk, "email": "guest@example.com", "functions": [self.fn.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TeamInvitation.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_issue_and_duplicate_pending(self):
        self.client.force_login(self.leader)
        url = reverse("painel:invitation_list")
        data = {"team": self.team.pk, "email": "guest@example.com", "functions": [self.fn.pk]}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        invitation = TeamInvitation.objects.get()
        self.assertEqual(invitation.invited_by, self.leader)
        self.assertEqual(list(invitation.functions.all()), [self.fn])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["guest@example.com"])
        data["email"] = "GUEST@example.com"
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(TeamInvitation.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_email_failure_revokes_invitation(self):
        self.client.force_login(self.leader)
        with patch("painel.invitation_views.send_mail", side_effect=RuntimeError("test mail failure")):
            response = self.client.post(reverse("painel:invitation_list"), {"team": self.team.pk, "email": "guest@example.com"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(TeamInvitation.objects.get().revoked_at)

    def test_revoked_token_cannot_register(self):
        invitation, token = self.invite()
        self.client.force_login(self.leader)
        self.client.post(reverse("painel:invitation_revoke", args=[invitation.pk]))
        self.client.logout()
        response = self.client.get(reverse("painel:invitation_accept", args=[token]), follow=True)
        self.assertContains(response, "Convite indisponível")

    def test_wrong_account_cannot_accept(self):
        invitation, token = self.invite()
        self.client.force_login(self.member)
        self.client.get(reverse("painel:invitation_accept", args=[token]))
        response = self.client.post(reverse("painel:invitation_register"))
        self.assertContains(response, "Você está conectado com outra conta.")
        invitation.refresh_from_db()
        self.assertIsNone(invitation.accepted_at)

    def test_new_account_accepts_only_once(self):
        invitation, token = self.invite()
        accept_url = reverse("painel:invitation_accept", args=[token])
        self.client.get(accept_url)
        response = self.client.post(reverse("painel:invitation_register"), {
            "first_name": "Novo", "last_name": "Integrante", "username": "new_guest",
            "whatsapp": "(21) 90000-0001",
            "password1": "Long-test-pass-873!", "password2": "Long-test-pass-873!",
        })
        self.assertEqual(response.status_code, 302)
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.accepted_at)
        user = invitation.accepted_by
        self.assertEqual(user.verified_email, "guest@example.com")
        membership = TeamMember.objects.get(team=self.team, user=user)
        self.assertEqual(membership.access_level, TeamMember.AccessLevel.MEMBER)
        self.assertEqual(list(membership.functions.all()), [self.fn])
        self.assertContains(self.client.get(accept_url, follow=True), "Convite indisponível")

    def test_share_requires_email_and_respects_cooldown(self):
        invitation, _ = self.invite()
        code = _sign(invitation, SHARE_SALT)
        url = reverse("painel:invitation_share_request", args=[code])
        self.assertContains(self.client.post(url, {"email": "wrong@example.com"}), "Confira seu e-mail")
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(self.client.post(url, {"email": invitation.email}), "Confira seu e-mail")
        self.assertEqual(len(mail.outbox), 1)
        self.client.post(url, {"email": invitation.email})
        self.assertEqual(len(mail.outbox), 1)
        invitation.refresh_from_db()
        self.assertEqual(invitation.share_send_count, 1)

    def test_reset_requires_verified_email(self):
        form = SafePasswordResetForm()
        self.assertEqual(list(form.get_users(self.member.email)), [])
        self.member.verified_email = self.member.email
        self.member.save(update_fields=["verified_email"])
        self.assertEqual(list(form.get_users(self.member.email)), [self.member])

    def test_independent_team_only_offers_active_roles_used_in_that_team(self):
        self.client.force_login(self.leader)
        url = reverse("painel:invitation_list")
        unrelated = MinistryFunction.objects.create(name="Mesa", category="TECHNICAL")
        TeamMember.objects.get(team=self.other_team, user=self.other_leader).functions.add(unrelated)
        choices = self.client.get(url).context["form"].roles_by_team
        self.assertEqual(choices, {str(self.team.pk): [(str(self.fn.pk), self.fn.name)]})
        response = self.client.post(url, {"email":"teste@example.com", "team":self.team.pk, "functions":[unrelated.pk]})
        self.assertIn("functions", response.context["form"].errors)
        self.assertFalse(TeamInvitation.objects.exists())
        self.assertFalse(mail.outbox)
