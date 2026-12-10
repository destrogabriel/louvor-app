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
        self.assertContains(response, "Esqueci meu usuário ou senha")
        self.assertContains(response, "Nome de usuário")

    def test_existing_account_invite_has_password_reset_link(self):
        response = self.client.get(self.invite(), follow=True)
        self.assertContains(response, "Este e-mail já possui uma conta")
        self.assertContains(response, reverse("painel:password_reset"))
        self.assertContains(response, "Entrar na minha conta")
        self.assertNotContains(response, "Gestão ministerial")
        self.assertNotContains(response, "Voltar para o login")
        self.assertContains(response, "Esqueci meu usuário ou senha")

    def test_reset_and_accept_new_invite_using_existing_account(self):
        invite_url = self.invite()
        self.client.get(invite_url, follow=True)
        response = self.client.get(reverse("painel:password_reset"))
        self.assertNotContains(response, "Voltar ao convite")
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        response = self.client.get(response.url)
        self.assertNotContains(response, "Voltar ao convite")
        self.assertContains(response, "Voltar para o login")
        reset_path = urlsplit(re.search(r"http://testserver/redefinir-senha/[^\s]+", mail.outbox[0].body).group()).path
        response = self.client.get(reset_path, follow=True)
        self.assertContains(response, "Crie uma nova senha")
        self.assertNotContains(response, "Voltar ao convite")
        response = self.client.post(response.redirect_chain[-1][0], {"new_password1": "New-long-pass-853!", "new_password2": "New-long-pass-853!"})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(response.url)
        self.assertNotContains(response, "Voltar ao convite")
        self.assertContains(response, "Voltar para o login")
        self.assertContains(response, "abra novamente o link original recebido")
        login_url = reverse("painel:login")
        invite_register_url = reverse("painel:invitation_register")
        self.assertContains(response, f'<a href="{login_url}?next={invite_register_url}">Voltar para o login</a>', html=True)
        response = self.client.get(f"{login_url}?next={invite_register_url}")
        self.assertContains(response, f'<input type="hidden" name="next" value="{invite_register_url}">', html=True)
        response = self.client.post(login_url, {
            "username": self.member.username,
            "password": "New-long-pass-853!",
            "next": invite_register_url,
        })
        self.assertRedirects(response, invite_register_url)
        self.assertContains(self.client.get(invite_register_url), "Aceitar convite")
        response = self.client.post(invite_register_url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(TeamMember.objects.filter(team=self.team, user=self.member, is_active=True).exists())
        self.assertEqual(get_user_model().objects.filter(email=self.member.email).count(), 1)

    def test_reset_without_verified_email_sends_no_message(self):
        self.member.verified_email = ""
        self.member.save(update_fields=["verified_email"])
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

    def test_reset_email_has_username_and_matching_html_and_text_links(self):
        response = self.client.post(reverse("painel:password_reset"), {"email": self.member.email}, secure=True)
        self.assertRedirects(response, reverse("painel:password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.member.email])
        self.assertEqual(email.subject, "Louvor APP - Recuperação de acesso")
        self.assertIn(self.member.get_username(), email.body)
        reset_url = re.search(r"https://testserver/redefinir-senha/[^\s]+", email.body).group()
        html = [part[0] for part in email.alternatives if part[1] == "text/html"]
        self.assertEqual(len(html), 1)
        self.assertIn(self.member.get_username(), html[0])
        self.assertIn("Redefinir minha senha", html[0])
        self.assertIn(f'href="{reset_url}"', html[0])
        response = self.client.get(response.url, secure=True)
        self.assertNotContains(response, self.member.get_username())
        self.assertNotContains(response, "Voltar ao convite")

    def test_unknown_and_inactive_accounts_keep_generic_response(self):
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        for address in ("unknown@example.com", self.member.email):
            with self.subTest(address=address):
                response = self.client.post(reverse("painel:password_reset"), {"email": address})
                self.assertRedirects(response, reverse("painel:password_reset_done"))
                self.assertEqual(len(mail.outbox), 0)
                self.assertNotContains(self.client.get(response.url), self.member.get_username())

    def test_my_account_displays_login_username(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("painel:account"))
        self.assertContains(response, "Nome de usuário para login:")
        self.assertContains(response, self.member.get_username())

    def test_new_account_invite_has_no_redundant_login_link(self):
        _, token = TeamInvitation.issue(team=self.team, email="new@example.com", invited_by=self.leader)
        response = self.client.get(reverse("painel:invitation_accept", args=[token]), follow=True)
        self.assertContains(response, "Criar minha conta")
        self.assertNotContains(response, "Voltar para o login")

    def test_recovery_without_invitation_returns_to_regular_login(self):
        login_url = reverse("painel:login")
        for name in ("password_reset", "password_reset_done", "password_reset_complete"):
            with self.subTest(name=name):
                response = self.client.get(reverse(f"painel:{name}"))
                self.assertContains(response, f'<a href="{login_url}">Voltar para o login</a>', html=True)
                self.assertNotContains(response, "Voltar ao convite")
                self.assertNotContains(response, "?next=")
