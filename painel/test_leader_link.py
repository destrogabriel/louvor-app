"""Regression: administrator may link a leader to both bases."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from equipe.models import MinistryFunction, Team, TeamMember
from equipe.permissions import teams_for
from igrejas.models import Church


class LeaderLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(username="admin_link", password="test")
        cls.leader = User.objects.create_user(username="lider_base")
        cls.other_leader = User.objects.create_user(username="outro_lider")
        church = Church.objects.create(name="Igreja")
        cls.base_x = Team.objects.create(church=church, name="Base X")
        cls.base_y = Team.objects.create(church=church, name="Base Y")
        cls.foreign = Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Base Z")
        cls.source = TeamMember.objects.create(user=cls.leader, team=cls.base_x, access_level=TeamMember.AccessLevel.LEADER)
        cls.function = MinistryFunction.objects.create(name="Teclado", category=MinistryFunction.Category.INSTRUMENT)
        cls.source.functions.add(cls.function)
        TeamMember.objects.create(user=cls.other_leader, team=cls.base_x, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.other_leader, team=cls.base_y, access_level=TeamMember.AccessLevel.LEADER)

    def url(self, action="member_link"):
        return reverse("painel:" + action, args=[self.source.pk])

    def post(self, dest):
        return self.client.post(self.url(), {"destination": dest.pk, "confirm": "on"})

    def test_admin_links_leader_without_removing_source(self):
        self.client.force_login(self.admin)
        manage = reverse("painel:member_manage", args=[self.leader.pk])
        self.assertContains(self.client.get(manage), "Vincular como líder a outra equipe")
        self.assertContains(self.client.get(self.url()), "Confirmar vínculo de líder")
        self.assertRedirects(self.post(self.base_y), manage)
        self.source.refresh_from_db()
        self.assertTrue(self.source.is_active)
        self.assertEqual(self.source.access_level, TeamMember.AccessLevel.LEADER)
        dest = TeamMember.objects.get(user=self.leader, team=self.base_y)
        self.assertEqual(dest.access_level, TeamMember.AccessLevel.LEADER)
        self.assertTrue(dest.is_active)
        self.assertSetEqual(set(dest.functions.all()), {self.function})
        self.assertSetEqual(set(teams_for(self.leader, leaders_only=True)), {self.base_x, self.base_y})
        self.assertEqual(self.post(self.base_y).status_code, 200)
        self.assertEqual(TeamMember.objects.filter(user=self.leader).count(), 2)

    def test_non_admin_cannot_grant_leadership_even_if_managing_both(self):
        for actor in (self.leader, self.other_leader):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(self.url()).status_code, 404)
            self.assertEqual(self.post(self.base_y).status_code, 404)
        self.assertFalse(TeamMember.objects.filter(user=self.leader, team=self.base_y).exists())

    def test_admin_cannot_transfer_leader_or_link_to_other_church(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url("member_transfer")).status_code, 404)
        self.assertEqual(self.client.post(self.url("member_transfer"), {"destination":self.base_y.pk,"confirm":"on"}).status_code, 404)
        self.assertEqual(self.post(self.foreign).status_code, 200)
        self.assertFalse(TeamMember.objects.filter(user=self.leader, team=self.foreign).exists())
        self.assertTrue(TeamMember.objects.get(pk=self.source.pk).is_active)

    def test_existing_destination_is_not_promoted_implicitly(self):
        dest = TeamMember.objects.create(user=self.leader, team=self.base_y)
        self.client.force_login(self.admin)
        self.assertEqual(self.post(self.base_y).status_code, 200)
        dest.refresh_from_db()
        self.assertEqual(dest.access_level, TeamMember.AccessLevel.MEMBER)
        self.assertTrue(dest.is_active)

    def test_ordinary_member_link_remains_ordinary(self):
        member = get_user_model().objects.create_user(username="musico")
        source = TeamMember.objects.create(user=member, team=self.base_x)
        self.client.force_login(self.other_leader)
        url = reverse("painel:member_link", args=[source.pk])
        # An untrusted POST field must not create leader privileges.
        result = self.client.post(url, {"destination": self.base_y.pk, "confirm":"on", "access_level":"LEADER"})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(TeamMember.objects.get(user=member, team=self.base_y).access_level, TeamMember.AccessLevel.MEMBER)
