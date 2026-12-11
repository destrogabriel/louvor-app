"""Regression checks for invitation forms with actual CSRF middleware enabled."""
import re
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from usuarios.models import MemberContact, TeamInvitation
from .invitation_share_views import SHARE_SALT, _sign


@override_settings(DEFAULT_FROM_EMAIL="louvor@example.com", CSRF_TRUSTED_ORIGINS=[])
class InvitationBrowserTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja teste")
        cls.team = Team.objects.create(name="Base X", church=church)
        cls.leader = get_user_model().objects.create_user(username="lider_teste")
        TeamMember.objects.create(
            team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER,
        )

    def invite(self):
        return TeamInvitation.issue(team=self.team, email="novo@example.com", invited_by=self.leader)

    def data(self):
        return {"first_name": "Novo", "last_name": "Integrante", "username": "novo_integrante",
                "whatsapp": "(21) 90000-0001", "password1": "Unrelated-test-pass-872!", "password2": "Unrelated-test-pass-872!"}

    def open_invitation(self):
        invite, token = self.invite()
        client = Client(enforce_csrf_checks=True)
        initial = client.get(reverse("painel:invitation_accept", args=[token]), secure=True)
        self.assertEqual(initial.status_code, 302)
        self.assertEqual(initial.headers["Referrer-Policy"], "no-referrer")
        url = reverse("painel:invitation_register")
        self.assertEqual(initial.url, url)
        form = client.get(url, secure=True)
        self.assertContains(form, "Você foi convidado!")
        self.assertEqual(form.headers["Referrer-Policy"], "strict-origin")
        self.assertIn("no-store", form.headers["Cache-Control"])
        self.assertIn("csrftoken", client.cookies)
        self.assertIsNone(TeamInvitation.objects.get(pk=invite.pk).accepted_at)
        data = {**self.data(), "csrfmiddlewaretoken": client.cookies["csrftoken"].value}
        return client, invite, url, data

    def test_https_registration_with_origin(self):
        client, invite, url, data = self.open_invitation()
        response = client.post(url, data, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(response.status_code, 302)
        invite.refresh_from_db()
        self.assertIsNotNone(invite.accepted_at)
        self.assertEqual(invite.accepted_by.verified_email, invite.email)
        self.assertEqual(MemberContact.objects.get(user=invite.accepted_by).whatsapp_number, "5521900000001")

    def test_https_registration_with_origin_only_referer(self):
        client, invite, url, data = self.open_invitation()
        response = client.post(url, data, secure=True, HTTP_REFERER="https://testserver/")
        self.assertEqual(response.status_code, 302)
        invite.refresh_from_db()
        self.assertIsNotNone(invite.accepted_at)

    def test_invalid_origin_keeps_invitation_unaccepted(self):
        client, invite, url, data = self.open_invitation()
        for origin in ("null", "https://untrusted.example"):
            with self.subTest(origin=origin):
                response = client.post(url, data, secure=True, HTTP_ORIGIN=origin)
                self.assertContains(response, "Não foi possível continuar", status_code=403)
                self.assertNotContains(response, "DEBUG=True", status_code=403)
        invite.refresh_from_db()
        self.assertIsNone(invite.accepted_at)

    def test_missing_csrf_still_rejected(self):
        client, invite, url, data = self.open_invitation()
        data.pop("csrfmiddlewaretoken")
        response = client.post(url, data, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertContains(response, "Não foi possível continuar", status_code=403)
        invite.refresh_from_db()
        self.assertIsNone(invite.accepted_at)

    def test_whatsapp_confirmation_uses_html_and_valid_csrf(self):
        invitation, _ = self.invite()
        code = _sign(invitation, SHARE_SALT)
        url = reverse("painel:invitation_share_request", args=[code])
        client = Client(enforce_csrf_checks=True)
        form = client.get(url, secure=True)
        self.assertContains(form, "Enviar confirmação")
        self.assertEqual(form.headers["Referrer-Policy"], "strict-origin")
        response = client.post(url, {"email": invitation.email, "csrfmiddlewaretoken": client.cookies["csrftoken"].value}, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertContains(response, "Confira seu e-mail")
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, [invitation.email])
        self.assertEqual(msg.alternatives[0][1], "text/html")
        self.assertIn("Confirmar e-mail", msg.alternatives[0][0])
        link = re.search(r"https://testserver/convites/confirmar/[^\s]+", msg.body).group()
        redirect = client.get(urlsplit(link).path, secure=True)
        self.assertEqual(redirect.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(redirect.url, reverse("painel:invitation_register"))
        self.assertContains(client.get(redirect.url, secure=True), "Crie sua conta")

    def test_direct_invitation_email_has_plain_and_html_versions(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("painel:invitation_list"), {"team": self.team.pk, "email": "convidado@example.com"}, secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn("https://testserver/convites/aceitar/", msg.body)
        self.assertEqual(msg.alternatives[0][1], "text/html")
        self.assertIn("Aceitar convite", msg.alternatives[0][0])
        self.assertIn("Igreja teste", msg.alternatives[0][0])


    def test_registration_requires_valid_whatsapp(self):
        client, invite, url, data = self.open_invitation()
        for number in ("", "1234", "+1 212 555 0100"):
            with self.subTest(number=number):
                response = client.post(url, {**data, "whatsapp": number}, secure=True, HTTP_ORIGIN="https://testserver")
                self.assertEqual(response.status_code, 200)
                self.assertIn("whatsapp", response.context["form"].errors)
                invite.refresh_from_db()
                self.assertIsNone(invite.accepted_at)
                self.assertFalse(get_user_model().objects.filter(email=invite.email).exists())
        response = client.post(url, {**data, "whatsapp": "+55 (21) 90000-0001"}, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(response.status_code, 302)
        invite.refresh_from_db()
        self.assertEqual(MemberContact.objects.get(user=invite.accepted_by).whatsapp_number, "5521900000001")
