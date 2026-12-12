"""Directory presentation regressions; run with config.test_settings."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from usuarios.models import MemberProfile


class DirectoryStatusLayoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="directory_reader", first_name="Ana")
        cls.peer = users.create_user(username="directory_peer", first_name="Bruno")
        cls.foreign = users.create_user(username="directory_foreign", first_name="Outro")
        cls.admin = users.create_superuser(username="directory_admin", password="Test-only-873!")
        church = Church.objects.create(name="Igreja Norte")
        other = Church.objects.create(name="Igreja Sul")
        base = Team.objects.create(church=church, name="Base Y")
        vocal = Team.objects.create(church=church, name="Louvor")
        foreign_team = Team.objects.create(church=other, name="Equipe Sul")
        TeamMember.objects.create(user=cls.member, team=base)
        TeamMember.objects.create(user=cls.peer, team=base)
        TeamMember.objects.create(user=cls.peer, team=vocal)
        TeamMember.objects.create(user=cls.peer, team=foreign_team)
        TeamMember.objects.create(user=cls.foreign, team=foreign_team)
        MemberProfile.objects.create(user=cls.peer, status="Deus e bom o tempo todo.")
        MemberProfile.objects.create(user=cls.foreign, status="Recado fora do escopo")

    def directory(self, **params):
        return self.client.get(reverse("painel:member_directory"), params)

    def test_status_is_highlighted_only_when_filled_and_escaped(self):
        self.client.force_login(self.member)
        response = self.directory()
        self.assertContains(response, '<div class="ministry-directory-status">', count=1)
        self.assertContains(response, '<p>Deus e bom o tempo todo.</p>', html=True)
        self.assertNotContains(self.directory(q="Ana"), 'class="ministry-directory-status"')
        MemberProfile.objects.filter(user=self.peer).update(status="<script>alert(1)</script>")
        response = self.directory(q="Bruno")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_admin_sees_each_church_once_per_card_with_all_teams(self):
        self.client.force_login(self.admin)
        response = self.directory(q="Bruno")
        self.assertContains(response, '<span class="ministry-directory-church">Igreja Norte</span>', count=1, html=True)
        self.assertContains(response, '<span class="ministry-directory-church">Igreja Sul</span>', count=1, html=True)
        self.assertContains(response, '<p>Base Y · Louvor</p>', html=True)
        self.assertContains(response, '<p>Equipe Sul</p>', html=True)

    def test_common_member_cannot_see_other_churchs_teams_or_statuses(self):
        self.client.force_login(self.member)
        response = self.directory()
        self.assertContains(response, '<p>Base Y · Louvor</p>', html=True)
        self.assertNotContains(response, "Equipe Sul")
        self.assertNotContains(response, "Recado fora do escopo")
        self.assertNotContains(response, 'class="ministry-directory-church"')
