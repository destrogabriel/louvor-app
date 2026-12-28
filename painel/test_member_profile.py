"""Run with config.test_settings; uses only the isolated SQLite test database."""
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from equipe.models import MinistryFunction, Team, TeamMember
from igrejas.models import Church
from usuarios.models import MemberProfile, MemberProfilePhoto


class MemberProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="private_member_login", first_name="Ana", last_name="Silva", email="ana@example.com")
        cls.peer = users.create_user(username="private_peer_login", first_name="Bruno", last_name="Lima", email="bruno@example.com")
        cls.leader = users.create_user(username="leader_profile", first_name="Carlos")
        cls.admin = users.create_superuser(username="admin_profile", password="Test-only-873!")
        cls.foreign = users.create_user(username="foreign_profile", first_name="Pessoa estrangeira")
        cls.inactive = users.create_user(username="inactive_profile", first_name="Pessoa inativa")
        cls.unlinked = users.create_user(username="unlinked_profile", first_name="Pessoa sem equipe")
        church = Church.objects.create(name="Igreja A")
        other_church = Church.objects.create(name="Igreja B")
        cls.team = Team.objects.create(church=church, name="Base X")
        cls.vocal = Team.objects.create(church=church, name="Louvor")
        cls.other = Team.objects.create(church=other_church, name="Equipe reservada")
        cls.link = TeamMember.objects.create(user=cls.member, team=cls.team)
        TeamMember.objects.create(user=cls.peer, team=cls.team)
        TeamMember.objects.create(user=cls.peer, team=cls.vocal)
        TeamMember.objects.create(user=cls.peer, team=cls.other)
        TeamMember.objects.create(user=cls.foreign, team=cls.other)
        TeamMember.objects.create(user=cls.inactive, team=cls.team, is_active=False)
        TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.leader, team=cls.vocal)
        cls.drums = MinistryFunction.objects.create(name="Bateria teste", category=MinistryFunction.Category.INSTRUMENT)
        cls.guitar = MinistryFunction.objects.create(name="Guitarra teste", category=MinistryFunction.Category.INSTRUMENT)
        cls.tenor = MinistryFunction.objects.create(name="Tenor teste", category=MinistryFunction.Category.VOCAL)
        cls.technical = MinistryFunction.objects.create(name="Audio teste", category=MinistryFunction.Category.TECHNICAL)
        cls.retired = MinistryFunction.objects.create(name="Instrumento inativo", category=MinistryFunction.Category.INSTRUMENT, is_active=False)
        cls.link.functions.add(cls.drums)
        profile = MemberProfile.objects.create(user=cls.peer)
        profile.skills.add(cls.guitar, cls.tenor)
        data = BytesIO()
        Image.new("RGB", (320, 320), "blue").save(data, "JPEG")
        cls.jpeg = data.getvalue()
        MemberProfilePhoto.objects.create(user=cls.peer, image=cls.jpeg)
        MemberProfilePhoto.objects.create(user=cls.foreign, image=cls.jpeg)
        MemberProfilePhoto.objects.create(user=cls.inactive, image=cls.jpeg)

    def url(self, name, *args):
        return reverse("painel:" + name, args=args)

    def test_directory_lists_each_active_member_once_and_hides_private_fields(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("member_directory"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual({p.pk for p in response.context["people"]}, {self.member.pk, self.peer.pk, self.leader.pk})
        self.assertContains(response, "Bruno Lima", count=1)
        self.assertContains(response, self.guitar.name)
        self.assertNotContains(response, self.peer.username)
        self.assertNotContains(response, self.peer.email)
        self.assertNotContains(response, self.other.name)
        self.assertNotContains(response, self.inactive.first_name)

    def test_directory_filters_search_and_skill_and_team(self):
        self.client.force_login(self.member)
        for params in ({"q": "Bruno Lima"}, {"skill": self.tenor.pk}):
            response = self.client.get(self.url("member_directory"), params)
            self.assertEqual([p.pk for p in response.context["people"]], [self.peer.pk])
        response = self.client.get(self.url("member_directory"), {"team": self.vocal.pk})
        self.assertEqual({p.pk for p in response.context["people"]}, {self.peer.pk, self.leader.pk})
        for params in ({"team": self.other.pk}, {"team": "99999999999999999999999999999"}, {"q": self.peer.email}):
            self.assertEqual(self.client.get(self.url("member_directory"), params).context["page_obj"].paginator.count, 0)

    def test_profile_details_scope_and_anonymous_access(self):
        url = self.url("member_public_profile", self.peer.pk)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.member)
        response = self.client.get(url)
        self.assertContains(response, "Bruno Lima")
        self.assertNotContains(response, self.peer.email)
        self.assertNotContains(response, self.peer.username)
        self.assertNotContains(response, self.other.name)
        for person in (self.foreign, self.inactive, self.unlinked):
            self.assertEqual(self.client.get(self.url("member_public_profile", person.pk)).status_code, 404)

    def test_photos_are_private_and_not_cacheable(self):
        url = self.url("member_profile_photo", self.peer.pk)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.member)
        response = self.client.get(url)
        self.assertEqual(response.content, self.jpeg)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])
        for person in (self.foreign, self.inactive):
            self.assertEqual(self.client.get(self.url("member_profile_photo", person.pk)).status_code, 404)

    def test_profile_edit_never_grants_scheduling_permissions(self):
        self.client.force_login(self.member)
        response = self.client.post(self.url("personal_profile_edit"), {"instruments": [self.guitar.pk], "voices": [self.tenor.pk], "user": self.peer.pk, "access_level": "LEADER"})
        self.assertRedirects(response, self.url("account"))
        self.assertEqual(set(MemberProfile.objects.get(user=self.member).skills.all()), {self.guitar, self.tenor})
        self.link.refresh_from_db()
        self.assertEqual(set(self.link.functions.all()), {self.drums})
        self.assertEqual(self.link.access_level, TeamMember.AccessLevel.MEMBER)
        self.assertContains(self.client.get(self.url("account")), self.guitar.name)
        self.assertEqual(set(MemberProfile.objects.get(user=self.peer).skills.all()), {self.guitar, self.tenor})

    def test_rejects_wrong_category_and_inactive_skill(self):
        self.client.force_login(self.member)
        for skill in (self.technical, self.tenor, self.retired):
            response = self.client.post(self.url("personal_profile_edit"), {"instruments": [skill.pk]})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(MemberProfile.objects.filter(user=self.member).exists())

    def test_upload_reencodes_and_removes_metadata(self):
        self.client.force_login(self.member)
        data = BytesIO()
        image = Image.new("RGB", (900, 600), "purple")
        exif = Image.Exif()
        exif[270] = "Private metadata"
        image.save(data, "JPEG", exif=exif)
        upload = SimpleUploadedFile("portrait.jpg", data.getvalue(), content_type="image/jpeg")
        response = self.client.post(self.url("personal_profile_edit"), {"photo": upload})
        self.assertRedirects(response, self.url("account"))
        photo = MemberProfilePhoto.objects.get(user=self.member)
        with Image.open(BytesIO(bytes(photo.image))) as result:
            self.assertEqual(result.size, (320, 320))
            self.assertEqual(result.format, "JPEG")
            self.assertFalse(result.getexif())
        self.assertNotIn(b"Private metadata", bytes(photo.image))
        self.assertEqual(self.client.get(self.url("member_profile_photo", self.member.pk)).status_code, 200)

    def test_upload_rejects_invalid_or_oversized_photo(self):
        self.client.force_login(self.member)
        for data in (b"not an image", b"x" * (5 * 1024 * 1024 + 1)):
            response = self.client.post(self.url("personal_profile_edit"), {"photo": SimpleUploadedFile("bad.jpg", data, content_type="image/jpeg")})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(MemberProfilePhoto.objects.filter(user=self.member).exists())

    def test_remove_photo_does_not_remove_profile(self):
        self.client.force_login(self.peer)
        response = self.client.post(self.url("personal_profile_edit"), {"instruments": [self.guitar.pk], "voices": [self.tenor.pk], "remove_photo": "on"})
        self.assertRedirects(response, self.url("account"))
        self.assertFalse(MemberProfilePhoto.objects.filter(user=self.peer).exists())
        self.assertEqual(MemberProfile.objects.get(user=self.peer).skills.count(), 2)

    def test_unlinked_account_has_no_directory_access(self):
        self.client.force_login(self.unlinked)
        response = self.client.get(self.url("member_directory"))
        self.assertEqual(response.context["page_obj"].paginator.count, 0)
        self.assertContains(response, "Você ainda não está vinculado")
        self.assertEqual(self.client.get(self.url("member_profile_photo", self.peer.pk)).status_code, 404)

    def test_role_menus_and_direct_management_access(self):
        for actor, section in ((self.member, None), (self.leader, "GESTÃO MINISTERIAL"), (self.admin, "ADMINISTRAÇÃO")):
            with self.subTest(actor=actor.username):
                self.client.force_login(actor)
                response = self.client.get(self.url("dashboard"))
                self.assertContains(response, 'href="' + self.url("member_directory") + '"')
                if section:
                    self.assertContains(response, 'class="side-heading">' + section)
                else:
                    self.assertNotContains(response, "Gerenciar integrantes")
                    self.assertRedirects(self.client.get(self.url("member_list")), self.url("member_directory"))
                    self.assertEqual(self.client.get(self.url("member_manage", self.peer.pk)).status_code, 404)
                if actor == self.leader:
                    self.assertNotContains(response, 'class="side-heading">ADMINISTRAÇÃO')
                    self.assertEqual(self.client.get(self.url("church_list")).status_code, 403)
                    self.assertEqual(self.client.get(self.url("team_list")).status_code, 403)
                    self.assertNotContains(response, f'href="{self.url("team_list")}"')
                    memberships = self.client.get(self.url("member_manage", self.peer.pk)).context["memberships"]
                    self.assertEqual([m.team_id for m in memberships], [self.team.pk])

    def test_navigation_groups_and_team_management_permissions(self):
        for actor in (self.member, self.leader, self.admin):
            with self.subTest(actor=actor.username):
                self.client.force_login(actor)
                response = self.client.get(self.url("dashboard"))
                nav = response.content.decode().split('aria-label="Menu principal">', 1)[1].split("</nav>", 1)[0]
                for name in ("dashboard", "calendar_view", "my_assignments", "notification_list"):
                    self.assertIn(f'href="{self.url(name)}" data-bottom-shortcut', nav)
                self.assertEqual(nav.count("<a "), 9 + (10 if actor == self.admin else 2 if actor == self.leader else 0))
                for name in ("invitation_list", "member_list"):
                    self.assertEqual(f'href="{self.url(name)}"' in nav, actor != self.member)
                for name in ("team_list", "ministry_reports", "rotation_settings", "audit_history"):
                    self.assertEqual(f'href="{self.url(name)}"' in nav, actor == self.admin)
                for name in ("team_list", "team_create"):
                    self.assertEqual(self.client.get(self.url(name)).status_code, 200 if actor == self.admin else 403)
                if actor == self.admin:
                    self.assertLess(nav.index(self.url("invitation_list")), nav.index(self.url("team_list")))
                    self.assertEqual(nav.count('<details class="side-group">'), 2)
                    self.assertContains(self.client.get(self.url("function_list")), '<details class="side-group" open>', count=1)
                else:
                    self.assertNotIn('class="side-group"', nav)
                    self.assertEqual(self.client.post(self.url("team_edit", self.team.pk), {"name":"A"}).status_code, 403)

    def test_profile_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        self.assertEqual(client.post(self.url("personal_profile_edit"), {"instruments": [self.guitar.pk]}).status_code, 403)
        self.assertFalse(MemberProfile.objects.filter(user=self.member).exists())

    def test_member_sidebar_has_compact_footer_only_for_ordinary_members(self):
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.url("member_directory")), 'class="sidebar sidebar--member"')
        for user in (self.leader, self.admin):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(self.url("member_directory")), 'class="sidebar sidebar--member"')


    def test_status_is_optional_and_only_owner_can_change_it(self):
        self.client.force_login(self.member)
        status = "Tudo para a glória de Deus!"
        edit_url = self.url("personal_profile_edit")
        response = self.client.post(edit_url, {"status": status, "user": self.peer.pk})
        self.assertRedirects(response, self.url("account"))
        self.assertEqual(MemberProfile.objects.get(user=self.member).status, status)
        self.assertEqual(MemberProfile.objects.get(user=self.peer).status, "")
        self.assertContains(self.client.get(self.url("account")), status)
        self.assertContains(self.client.get(edit_url), status)
        response = self.client.post(edit_url, {"status": "x" * 151})
        self.assertEqual(response.status_code, 200)
        self.assertIn("status", response.context["form"].errors)
        self.assertEqual(MemberProfile.objects.get(user=self.member).status, status)
        self.client.force_login(self.peer)
        self.assertContains(self.client.get(self.url("member_public_profile", self.member.pk)), status)
        self.assertContains(self.client.get(self.url("member_directory")), status)
        self.client.force_login(self.foreign)
        self.assertEqual(self.client.get(self.url("member_public_profile", self.member.pk)).status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(edit_url, {"status": ""}).status_code, 302)
        self.assertEqual(MemberProfile.objects.get(user=self.member).status, "")

    def test_status_is_escaped_and_missing_field_preserves_it(self):
        self.client.force_login(self.member)
        edit_url = self.url("personal_profile_edit")
        status = "<script>alert(1)</script>"
        self.client.post(edit_url, {"status": status})
        self.client.post(edit_url, {})
        self.assertEqual(MemberProfile.objects.get(user=self.member).status, status)
        response = self.client.get(self.url("account"))
        self.assertNotContains(response, status)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")


    def test_status_has_own_panel_and_is_hidden_when_empty(self):
        self.client.force_login(self.member)
        url = self.url("member_public_profile", self.peer.pk)
        self.assertNotContains(self.client.get(url), 'class="ministry-profile-status"')
        MemberProfile.objects.filter(user=self.peer).update(status="Deus é bom o tempo todo.")
        response = self.client.get(url)
        self.assertContains(response, 'class="ministry-profile-status"', count=1)
        self.assertContains(response, 'class="ministry-profile-status-label">Status</span>')
        self.assertContains(response, "Deus é bom o tempo todo.")
        self.client.force_login(self.peer)
        self.assertContains(self.client.get(self.url("account")), 'class="ministry-profile-status"', count=1)
