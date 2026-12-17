"""Management list, navigation and diagnostics regressions."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember
from igrejas.models import Church
from usuarios.models import MemberProfilePhoto


class MemberManagement215Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.leader = users.create_user(username="gestor215")
        cls.admin = users.create_superuser(username="admin215", password="test-only")
        church = Church.objects.create(name="Igreja 215")
        cls.team = Team.objects.create(church=church, name="Base 215")
        cls.other = Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Privada")
        cls.leader_link = TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        cls.person = users.create_user(username="pessoa215")
        cls.link = TeamMember.objects.create(user=cls.person, team=cls.team)
        cls.inactive = TeamMember.objects.create(user=users.create_user(username="inativo215"), team=cls.team, is_active=False)
        cls.disabled = TeamMember.objects.create(user=users.create_user(username="conta215", is_active=False), team=cls.team)
        cls.archived = TeamMember.objects.create(user=users.create_user(username="arquivado215"), team=cls.team, is_active=False, removed_at=timezone.now())
        cls.foreign = TeamMember.objects.create(user=users.create_user(username="privado215"), team=cls.other, is_active=False)

    def setUp(self):
        self.client.force_login(self.leader)
        self.url = reverse("painel:member_list")

    def ids(self, response):
        self.assertEqual(response.status_code, 200)
        return {member.pk for member in response.context["members"]}

    def test_active_by_default_and_all_statuses(self):
        self.assertEqual(self.ids(self.client.get(self.url)), {self.link.pk, self.leader_link.pk})
        self.assertEqual(self.ids(self.client.get(self.url, {"status": "inactive"})), {self.inactive.pk, self.disabled.pk})
        self.assertEqual(self.ids(self.client.get(self.url, {"status": "all"})), {self.link.pk, self.leader_link.pk, self.inactive.pk, self.disabled.pk})
        self.assertContains(self.client.get(self.url, {"status":"inactive"}), "Conta desativada")

    def test_scope_and_removed_history_not_exposed(self):
        self.assertEqual(self.ids(self.client.get(self.url, {"status":"all", "team": self.other.pk})), set())
        self.assertEqual(self.client.get(reverse("painel:member_manage", args=[self.foreign.user_id])).status_code, 404)
        self.assertTrue(TeamMember.objects.filter(pk=self.archived.pk, removed_at__isnull=False).exists())
        self.client.force_login(self.person)
        self.assertRedirects(self.client.get(self.url), reverse("painel:member_directory"))

    def test_search_and_group_pagination(self):
        for i in range(14):
            TeamMember.objects.create(user=get_user_model().objects.create_user(username=f"teste215_{i:02}"), team=self.team)
        first = self.client.get(self.url, {"q":"teste215", "status":"active"})
        second = self.client.get(self.url, {"q":"teste215", "status":"active", "page":2})
        self.assertEqual(len(self.ids(first)), 12)
        self.assertEqual(len(self.ids(second)), 2)
        self.assertFalse(self.ids(first) & self.ids(second))
        self.assertContains(first, "Próxima")
        self.assertIn("status=active", first.context["pagination_query"])

    def test_edit_returns_to_filter_without_external_redirect(self):
        edit = reverse("painel:member_edit", args=[self.inactive.pk]) + "?status=inactive&q=inativo215&next=https://example.org"
        response = self.client.get(edit)
        self.assertContains(response, "status=inactive&amp;q=inativo215")
        response = self.client.post(edit, {"is_active":"on"})
        self.assertRedirects(response, self.url + "?status=inactive&q=inativo215")
        self.inactive.refresh_from_db()
        self.assertTrue(self.inactive.is_active)

    def test_multiple_memberships_keep_scope_independently(self):
        managed = Team.objects.create(church=self.team.church, name="Outra base")
        TeamMember.objects.create(user=self.leader, team=managed, access_level=TeamMember.AccessLevel.LEADER)
        disabled = TeamMember.objects.create(user=self.person, team=managed, is_active=False)
        self.assertIn(self.link.pk, self.ids(self.client.get(self.url)))
        self.assertNotIn(disabled.pk, self.ids(self.client.get(self.url)))
        self.assertIn(disabled.pk, self.ids(self.client.get(self.url, {"status":"inactive"})))
        self.assertNotIn(self.link.pk, self.ids(self.client.get(self.url, {"status":"inactive"})))

    def test_photos_only_for_active_authorized_memberships(self):
        for person_id in (self.person.pk, self.inactive.user_id, self.foreign.user_id):
            MemberProfilePhoto.objects.create(user_id=person_id, image=b"test")
        active_url = reverse("painel:member_profile_photo", args=[self.person.pk])
        inactive_url = reverse("painel:member_profile_photo", args=[self.inactive.user_id])
        foreign_url = reverse("painel:member_profile_photo", args=[self.foreign.user_id])
        response = self.client.get(self.url, {"status": "all"})
        self.assertContains(response, f'src="{active_url}"')
        self.assertNotContains(response, f'src="{inactive_url}"')
        self.assertNotContains(response, f'src="{foreign_url}"')
        self.assertEqual(self.client.get(active_url).status_code, 200)
        self.assertEqual(self.client.get(foreign_url).status_code, 404)

    @override_settings(LOUVOR_SLOW_REQUEST_MS=0)
    def test_server_timing_header(self):
        response = self.client.get(self.url)
        self.assertRegex(response["Server-Timing"], r"louvor;dur=\d+\.\d")

    def test_compact_row_preserves_management_and_membership_status(self):
        response = self.client.get(self.url, {"status": "all"})
        self.assertContains(response, 'class="louvor-member-list-row"', count=4)
        manage = reverse("painel:member_manage", args=[self.person.pk])
        self.assertContains(response, f'href="{manage}?status=all"')
        self.assertContains(response, "Ativo")
        self.assertContains(response, "Inativo")
        self.assertNotContains(response, "Opções do vínculo")
        self.assertNotContains(response, 'id="louvor-request-feedback"')
        self.assertContains(self.client.get(manage), "Editar vínculo")

    def test_create_picker_with_multiple_teams_and_preserved_filter(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {"status": "all"})
        self.assertContains(response, 'class="louvor-team-picker-option"', count=2)
        create = reverse("painel:member_create", args=[self.other.pk])
        self.assertContains(response, f'href="{create}?status=all"')
        self.assertContains(response, "Outra igreja")
        self.assertEqual(self.client.get(create + "?status=all").status_code, 200)
        response = self.client.post(create + "?status=all", {
            "user": self.person.pk, "access_level": TeamMember.AccessLevel.MEMBER,
            "is_active": "on",
        })
        self.assertRedirects(response, self.url + "?status=all")
        self.assertTrue(TeamMember.objects.filter(user=self.person, team=self.other, is_active=True).exists())
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(create).status_code, 404)
