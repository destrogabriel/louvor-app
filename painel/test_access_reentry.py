"""Public access regression tests. Use config.test_settings only."""
import re
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from usuarios.models import TeamInvitation


@override_settings(DEFAULT_FROM_EMAIL="louvor-test@example.com")
class AccessReentryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.church = Church.objects.create(name="Igreja teste")
        cls.team = Team.objects.create(church=cls.church, name="Base X")
        cls.leader = users.create_user(username="leader_return")
        cls.member = users.create_user(username="member_return", email="member@example.com", verified_email="member@example.com", password="Previous-long-832!")
        TeamMember.objects.create(team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)

    def invite(self):
        _, token = TeamInvitation.issue(team=self.team, email=self.member.email, invited_by=self.leader)
        return reverse("painel:invitation_accept", args=[token])

    def test_login_brand_and_reset_link(self):
        response = self.client.get(reverse("painel:login"))
        self.assertContains(response, '<div class="brand">Louvor <span>APP</span></div>', html=True)
        self.assertContains(response, reverse("painel:password_reset"))
        self.assertContains(response, "Esqueci minha senha")

    def test_existing_account_invite_has_password_reset_link(self):
        response = self.client.get(self.invite(), follow=True)
        self.assertContains(response, "Este e-mail já possui uma conta")
        self.assertContains(response, reverse("painel:password_reset"))
        self.assertContains(response, "Entrar na minha conta")
        self.assertNotContains(response, "Gestão ministerial")

    def test_reset_and_accept_new_invite_using_existing_account(self):
        self.client.get(self.invite(), follow=True)
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        response = self.client.get(response.url)
        self.assertContains(response, "Voltar ao convite")
        reset_path = urlsplit(re.search(r"http://testserver/redefinir-senha/[^\s]+", mail.outbox[0].body).group()).path
        response = self.client.get(reset_path, follow=True)
        self.assertContains(response, "Crie uma nova senha")
        response = self.client.post(response.redirect_chain[-1][0], {"new_password1": "New-long-pass-853!", "new_password2": "New-long-pass-853!"})
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response.url), "Voltar ao convite")
        response = self.client.get(reverse("painel:invitation_register"))
        self.assertContains(response, "Entrar na minha conta")
        self.assertTrue(self.client.login(username=self.member.username, password="New-long-pass-853!"))
        response = self.client.post(reverse("painel:invitation_register"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(TeamMember.objects.filter(team=self.team, user=self.member, is_active=True).exists())
        self.assertEqual(get_user_model().objects.filter(email=self.member.email).count(), 1)

    def test_reset_without_verified_email_sends_no_message(self):
        self.member.verified_email = ""
        self.member.save(update_fields=["verified_email"])
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)
