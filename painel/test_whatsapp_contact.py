"""Private contact editing and visibility; use config.test_settings."""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from usuarios.models import MemberContact


class WhatsAppContactTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="contact_member", first_name="Ana")
        cls.peer = users.create_user(username="contact_peer", first_name="Bruno")
        team = Team.objects.create(name="Base teste", church=Church.objects.create(name="Igreja teste"))
        TeamMember.objects.create(user=cls.member, team=team)
        TeamMember.objects.create(user=cls.peer, team=team)
        MemberContact.objects.create(user=cls.peer, whatsapp_number="5521900000002")

    def test_optional_contact_normalized_edited_and_removed(self):
        self.client.force_login(self.member)
        url = reverse("painel:account")
        self.assertContains(self.client.get(url), "WhatsApp (opcional)")
        for value, normalized in (("(21) 90000-0001", "5521900000001"), ("+55 (21) 90000-0003", "5521900000003"), ("21 2000-0001", "552120000001")):
            r = self.client.post(url, {"first_name": "Ana", "whatsapp": value, "user": self.peer.pk})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(MemberContact.objects.get(user=self.member).whatsapp_number, normalized)
            self.assertContains(self.client.get(url), "+" + normalized)
            self.assertEqual(MemberContact.objects.get(user=self.peer).whatsapp_number, "5521900000002")
        self.client.post(url, {"first_name": "Ana"})
        self.assertTrue(MemberContact.objects.filter(user=self.member).exists())
        self.client.post(url, {"first_name": "Ana", "whatsapp": ""})
        self.assertFalse(MemberContact.objects.filter(user=self.member).exists())

    def test_invalid_contact_is_rejected(self):
        self.client.force_login(self.member)
        url = reverse("painel:account")
        for value in ("12345", "+1 212 555 0100", "21 80000-0001", "(21) 90000-0001 x2", "https://example.com", "０００００００００００", "00 21 90000-0001"):
            r = self.client.post(url, {"first_name": "Ana", "whatsapp": value})
            self.assertEqual(r.status_code, 200)
            self.assertIn("whatsapp", r.context["form"].errors)
            self.assertFalse(MemberContact.objects.filter(user=self.member).exists())

    def test_contact_not_visible_in_directory_or_peer_profile(self):
        self.client.force_login(self.member)
        for url in (reverse("painel:member_directory"), reverse("painel:member_public_profile", args=[self.peer.pk]), reverse("painel:account")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, "5521900000002")

    def test_requires_login_and_csrf(self):
        url = reverse("painel:account")
        self.assertEqual(self.client.get(url).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        self.assertEqual(client.post(url, {"whatsapp": "21900000001"}).status_code, 403)
        self.assertFalse(MemberContact.objects.filter(user=self.member).exists())


    def test_dashboard_reminds_existing_users_and_has_both_install_controls(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("painel:dashboard"))
        self.assertContains(response, "Complete seu cadastro")
        self.assertContains(response, 'id="louvor-install-help"', count=1)
        self.assertContains(response, 'id="louvor-install-help-home"', count=1)
        self.assertContains(response, "Agora não")
        self.client.force_login(self.peer)
        self.assertNotContains(self.client.get(reverse("painel:dashboard")), "Complete seu cadastro")
