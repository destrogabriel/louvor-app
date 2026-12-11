"""Mural regression tests: use isolated config.test_settings; never send real push."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember
from igrejas.models import Church
from notificacoes.announcements import current_recipients, unread_announcements, visible_announcements
from notificacoes.models import Announcement, AnnouncementRead, PushDelivery, PushSubscription
from notificacoes.push_dispatch import dispatch_device
from notificacoes.test_push import subscription
from notificacoes.push_config import parse_subscription


class AnnouncementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="mural_admin", email="admin@example.test", password="unused")
        cls.leader = users.create_user(username="mural_leader")
        cls.member = users.create_user(username="mural_member", first_name="Integrante A")
        cls.other_leader = users.create_user(username="mural_other_leader")
        cls.other_member = users.create_user(username="mural_other_member", first_name="Integrante B")
        cls.foreign_member = users.create_user(username="mural_foreign", first_name="Integrante C")
        cls.unlinked = users.create_user(username="mural_unlinked")
        cls.disabled = users.create_user(username="mural_disabled", is_active=False)
        cls.church = Church.objects.create(name="Igreja A")
        cls.foreign_church = Church.objects.create(name="Igreja B")
        cls.team = Team.objects.create(church=cls.church, name="Louvor A")
        cls.other_team = Team.objects.create(church=cls.church, name="Louvor B")
        cls.foreign_team = Team.objects.create(church=cls.foreign_church, name="Louvor C")
        cls.lead_link = TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        cls.member_link = TeamMember.objects.create(user=cls.member, team=cls.team)
        TeamMember.objects.create(user=cls.other_leader, team=cls.other_team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.other_member, team=cls.other_team)
        TeamMember.objects.create(user=cls.foreign_member, team=cls.foreign_team)
        TeamMember.objects.create(user=cls.disabled, team=cls.team)

    def url(self, name, pk=None):
        return reverse("painel:"+name, args=[pk] if pk is not None else [])

    def notice(self, team=None, church=None, title="Comunicado de teste", **kwargs):
        return Announcement.objects.create(church=church or (team.church if team else self.church),
                                           team=team, author=self.admin, title=title,
                                           body="Texto completo do comunicado.", **kwargs)

    def publish(self, user, audience, **kwargs):
        self.client.force_login(user)
        return self.client.post(self.url("announcement_create"), {
            "audience": audience, "title": "Novo aviso", "body": "Ensaio às 19h.", **kwargs,
        })

    def device(self, user, suffix):
        return PushSubscription.objects.create(user=user, **parse_subscription(subscription(suffix)))

    def test_requires_login_and_csrf_for_writes(self):
        item = self.notice(team=self.team)
        self.assertEqual(self.client.get(self.url("announcement_list")).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        self.assertEqual(client.post(self.url("announcement_read", item.pk)).status_code, 403)
        client.force_login(self.leader)
        self.assertEqual(client.post(self.url("announcement_create"), {}).status_code, 403)
        self.assertEqual(client.post(self.url("announcement_manage", item.pk), {"action": "archive"}).status_code, 403)

    def test_leader_publishes_to_own_team(self):
        response = self.publish(self.leader, f"team:{self.team.pk}", pinned="on")
        item = Announcement.objects.get()
        self.assertRedirects(response, self.url("announcement_detail", item.pk))
        self.assertEqual((item.church_id, item.team_id, item.author_id), (self.church.pk, self.team.pk, self.leader.pk))
        self.assertTrue(item.pinned)

    def test_leader_cannot_publish_to_church_or_other_teams(self):
        for audience in (f"church:{self.church.pk}", f"team:{self.other_team.pk}", f"team:{self.foreign_team.pk}", "invalid:xyz"):
            with self.subTest(audience=audience):
                self.assertEqual(self.publish(self.leader, audience).status_code, 200)
                self.assertFalse(Announcement.objects.exists())

    def test_member_cannot_publish_even_with_forged_audience(self):
        self.assertEqual(self.publish(self.member, f"team:{self.team.pk}").status_code, 403)
        self.assertFalse(Announcement.objects.exists())

    def test_admin_can_publish_to_entire_church(self):
        response = self.publish(self.admin, f"church:{self.church.pk}")
        item = Announcement.objects.get()
        self.assertRedirects(response, self.url("announcement_detail", item.pk))
        self.assertIsNone(item.team_id)
        self.assertEqual(item.church_id, self.church.pk)
        self.assertTrue(visible_announcements(self.other_member).filter(pk=item.pk).exists())
        self.assertFalse(visible_announcements(self.foreign_member).filter(pk=item.pk).exists())

    def test_form_rejects_empty_and_oversized_text(self):
        for data in ({"body": "   "}, {"title": "x"*121}, {"body": "x"*4001}):
            with self.subTest(data=data.keys()):
                response = self.publish(self.leader, f"team:{self.team.pk}", **data)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Announcement.objects.exists())

    def test_scoped_list_detail_and_notifications(self):
        own = self.notice(team=self.team, title="Aviso somente A")
        church = self.notice(title="Aviso geral A")
        other = self.notice(team=self.other_team, title="Segredo equipe B")
        foreign = self.notice(team=self.foreign_team, title="Segredo igreja B")
        self.client.force_login(self.member)
        for name in ("announcement_list", "notification_list"):
            response = self.client.get(self.url(name))
            self.assertContains(response, own.title)
            self.assertContains(response, church.title)
            self.assertNotContains(response, other.title)
            self.assertNotContains(response, foreign.title)

        # The home page intentionally previews only the highest-priority notice.
        dashboard = self.client.get(self.url("dashboard"))
        self.assertEqual([item.pk for item in dashboard.context["dashboard_announcements"]], [church.pk])
        self.assertContains(dashboard, church.title)
        self.assertNotContains(dashboard, own.title)
        self.assertNotContains(dashboard, other.title)
        self.assertNotContains(dashboard, foreign.title)
        self.assertContains(dashboard, f'href="{self.url("announcement_list")}"')
        self.assertEqual(self.client.get(self.url("announcement_detail", other.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url("announcement_detail", foreign.pk)).status_code, 404)

    def test_revoked_and_unlinked_access(self):
        item = self.notice(team=self.team)
        general = self.notice()
        self.client.force_login(self.member)
        TeamMember.objects.filter(pk=self.member_link.pk).update(is_active=False, removed_at=timezone.now())
        for user in (self.member, self.unlinked):
            self.client.force_login(user)
            for notice in (item, general):
                self.assertEqual(self.client.get(self.url("announcement_detail", notice.pk)).status_code, 404)
                self.assertEqual(self.client.post(self.url("announcement_read", notice.pk)).status_code, 404)
        self.assertFalse(AnnouncementRead.objects.exists())
        self.assertFalse(visible_announcements(self.disabled).exists())
        TeamMember.objects.filter(pk=self.member_link.pk).update(is_active=True)
        self.assertFalse(visible_announcements(self.member).exists())
        TeamMember.objects.filter(pk=self.member_link.pk).update(removed_at=None)
        self.assertTrue(visible_announcements(self.member).exists())
        Team.objects.filter(pk=self.team.pk).update(is_active=False)
        self.assertFalse(visible_announcements(self.member).exists())

    def test_pinned_first_and_dashboard_limited(self):
        pinned = self.notice(team=self.team, title="Aviso fixado", pinned=True)
        for i in range(4):
            self.notice(team=self.team, title=f"Comunicado recente {i}")
        self.client.force_login(self.member)
        listing = self.client.get(self.url("announcement_list"))
        self.assertEqual(listing.context["page_obj"][0].pk, pinned.pk)
        dashboard = self.client.get(self.url("dashboard"))
        items = list(dashboard.context["dashboard_announcements"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].pk, pinned.pk)

    def test_confirmation_explicit_idempotent_and_per_user(self):
        item = self.notice(team=self.team)
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.url("announcement_detail", item.pk)), "Confirmar leitura")
        self.assertFalse(AnnouncementRead.objects.exists())
        self.assertEqual(self.client.get(self.url("announcement_read", item.pk)).status_code, 405)
        for _ in range(2):
            self.assertRedirects(self.client.post(self.url("announcement_read", item.pk)), self.url("announcement_detail", item.pk))
        self.assertEqual(AnnouncementRead.objects.filter(announcement=item, user=self.member).count(), 1)
        self.assertFalse(unread_announcements(self.member).exists())
        self.assertTrue(unread_announcements(self.leader).filter(pk=item.pk).exists())

    def test_confirmation_updates_inbox_and_shell_count(self):
        item = self.notice(team=self.team)
        self.client.force_login(self.member)
        response = self.client.get(self.url("notification_list"))
        self.assertEqual(response.context["unread_count"], 1)
        self.assertEqual(response.context["louvor_unread_count"], 1)
        self.client.post(self.url("announcement_read", item.pk))
        response = self.client.get(self.url("notification_list"))
        self.assertEqual(response.context["unread_count"], 0)
        self.assertNotContains(response, item.title)
        history = self.client.get(self.url("notification_list"), {"filtro": "lidas"})
        self.assertContains(history, item.title)
        self.assertEqual(history.context["announcement_page"].paginator.count, 1)

    def test_receipts_only_for_managers_of_audience(self):
        item = self.notice(team=self.team)
        AnnouncementRead.objects.create(announcement=item, user=self.member)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.url("announcement_detail", item.pk)), "Confirmações de leitura")
        self.client.force_login(self.leader)
        response = self.client.get(self.url("announcement_detail", item.pk))
        self.assertEqual(response.context["read_count"], 1)
        self.assertEqual(response.context["recipient_count"], 2)
        self.assertNotContains(response, self.foreign_member.first_name)
        self.client.force_login(self.other_leader)
        self.assertEqual(self.client.get(self.url("announcement_detail", item.pk)).status_code, 404)
        self.client.force_login(self.leader)
        general = self.notice()
        self.assertNotContains(self.client.get(self.url("announcement_detail", general.pk)), "Confirmações de leitura")

    def test_church_receipt_roster_deduplicated_and_live(self):
        item = self.notice()
        TeamMember.objects.create(user=self.member, team=self.other_team)
        AnnouncementRead.objects.create(announcement=item, user=self.member)
        self.assertEqual(current_recipients(item).count(), 4)
        self.assertEqual(current_recipients(item).filter(announcement_read_at__isnull=False).count(), 1)
        TeamMember.objects.filter(user=self.member).update(is_active=False)
        self.assertEqual(current_recipients(item).count(), 3)
        self.assertEqual(current_recipients(item).filter(announcement_read_at__isnull=False).count(), 0)
        self.assertTrue(AnnouncementRead.objects.filter(announcement=item, user=self.member).exists())

    def test_pin_unpin_authorization_and_post_only(self):
        item = self.notice(team=self.team)
        url = self.url("announcement_manage", item.pk)
        for user in (self.member, self.other_leader, self.foreign_member):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, {"action": "pin"}).status_code, 404)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"action": "invalid"}).status_code, 400)
        self.client.post(url, {"action": "pin"})
        item.refresh_from_db()
        self.assertTrue(item.pinned)
        self.client.post(url, {"action": "unpin"})
        item.refresh_from_db()
        self.assertFalse(item.pinned)

    def test_archive_hides_content_and_preserves_receipts(self):
        item = self.notice(team=self.team, pinned=True)
        AnnouncementRead.objects.create(announcement=item, user=self.member)
        self.client.force_login(self.leader)
        self.assertRedirects(self.client.post(self.url("announcement_manage", item.pk), {"action": "archive"}), self.url("announcement_list"))
        item.refresh_from_db()
        self.assertIsNotNone(item.archived_at)
        self.assertFalse(item.pinned)
        self.assertContains(self.client.get(self.url("announcement_list"), {"filtro": "arquivados"}), item.title)
        self.assertContains(self.client.get(self.url("announcement_detail", item.pk)), "Confirmações de leitura")
        self.assertEqual(self.client.post(self.url("announcement_manage", item.pk), {"action": "pin"}).status_code, 404)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.url("announcement_list")), item.title)
        self.assertEqual(self.client.get(self.url("announcement_list"), {"filtro": "arquivados"}).status_code, 403)
        self.assertEqual(self.client.get(self.url("announcement_detail", item.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("announcement_read", item.pk)).status_code, 404)
        self.assertTrue(AnnouncementRead.objects.filter(announcement=item, user=self.member).exists())

    def test_leader_cannot_manage_churchwide_notice(self):
        item = self.notice()
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url("announcement_manage", item.pk), {"action": "archive"}).status_code, 404)
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.post(self.url("announcement_manage", item.pk), {"action": "archive"}), self.url("announcement_list"))

    def test_mismatched_church_team_never_visible(self):
        item = self.notice(team=self.team, church=self.foreign_church)
        with self.assertRaises(ValidationError):
            item.clean()
        for user in (self.admin, self.member, self.foreign_member):
            self.assertFalse(visible_announcements(user).filter(pk=item.pk).exists())

    def test_content_is_escaped(self):
        item = self.notice(team=self.team, title="<script>unsafe()</script>")
        item.body = '<img src=x onerror="unsafe()">'
        item.save(update_fields=["body"])
        self.client.force_login(self.member)
        response = self.client.get(self.url("announcement_detail", item.pk))
        self.assertContains(response, "&lt;script&gt;unsafe()&lt;/script&gt;")
        self.assertNotContains(response, "<script>unsafe()</script>")
        self.assertNotContains(response, item.body)

    def test_pagination(self):
        for i in range(21):
            self.notice(team=self.team, title=f"Aviso paginado {i}")
        self.client.force_login(self.member)
        self.assertEqual(len(self.client.get(self.url("announcement_list"), {"page": 2}).context["page_obj"]), 6)
        inbox = self.client.get(self.url("notification_list"), {"announcements_page": 2})
        self.assertEqual(len(inbox.context["announcement_page"]), 1)
        self.assertEqual(inbox.context["unread_count"], 21)

    @patch("notificacoes.push_dispatch.send_payload")
    def test_push_only_eligible_users_and_deduplicates(self, send):
        device = self.device(self.member, "mural-member")
        other = self.device(self.other_member, "mural-other")
        item = self.notice(team=self.team, title="Detalhe privado")
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Novo comunicado")
        self.assertNotIn(item.title, str(send.call_args.args[1]))
        self.assertNotIn(item.body, str(send.call_args.args[1]))
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertEqual(dispatch_device(other.pk), "skipped")
        self.assertTrue(PushDelivery.objects.filter(subscription=device, notice_key=f"b:{item.pk}").exists())
        send.assert_called_once()

    @patch("notificacoes.push_dispatch.send_payload")
    def test_push_skips_old_read_archived_and_revoked_notices(self, send):
        self.notice(team=self.team, title="Anterior ao dispositivo")
        device = self.device(self.member, "mural-skip")
        read = self.notice(team=self.team, title="Já lido")
        AnnouncementRead.objects.create(announcement=read, user=self.member)
        self.notice(team=self.team, archived_at=timezone.now())
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.notice(team=self.team, title="Vínculo revogado")
        TeamMember.objects.filter(pk=self.member_link.pk).update(is_active=False)
        self.assertEqual(dispatch_device(device.pk), "skipped")
        send.assert_not_called()
