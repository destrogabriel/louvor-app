"""Smart reminder regression tests. All push providers are mocked."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment, SubstitutionRequest
from igrejas.models import Church
from .models import (Announcement, AnnouncementRead, AssignmentNoticeRead,
                     PushCronState, PushDelivery, PushSubscription, ReminderPreference)
from .push_config import parse_subscription
from .push_dispatch import dispatch_device, pending_keys, PushFailure
from .reminders import preferences_for
from .test_push import PUBLIC, subscription


class ReminderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.user = users.create_user(username="reminder_member")
        cls.leader = users.create_user(username="reminder_leader")
        cls.other_leader = users.create_user(username="reminder_other_leader")
        cls.foreign = users.create_user(username="reminder_foreign")
        cls.admin = users.create_superuser(username="reminder_admin", password="test-only")
        cls.church = Church.objects.create(name="Igreja lembretes")
        cls.foreign_church = Church.objects.create(name="Igreja externa")
        cls.team = Team.objects.create(church=cls.church, name="Louvor")
        cls.other_team = Team.objects.create(church=cls.church, name="Vocal")
        cls.foreign_team = Team.objects.create(church=cls.foreign_church, name="Externa")
        cls.member = TeamMember.objects.create(user=cls.user, team=cls.team)
        cls.lead_link = TeamMember.objects.create(user=cls.leader, team=cls.team,
                                                access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.other_leader, team=cls.other_team,
                                  access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.foreign, team=cls.foreign_team,
                                  access_level=TeamMember.AccessLevel.LEADER)
        cls.fn = MinistryFunction.objects.create(name="Bateria lembretes", category=MinistryFunction.Category.INSTRUMENT)
        cls.member.functions.add(cls.fn)
        start = timezone.now() + timedelta(days=4)
        cls.event = Event.objects.create(team=cls.team, title="Evento privado de teste", event_type=Event.EventType.SERVICE,
                                         start_at=start, end_at=start+timedelta(hours=2), is_published=True)
        cls.assignment = EventAssignment.objects.create(event=cls.event, member=cls.member, function=cls.fn)

    def setUp(self):
        self.now = timezone.now()
        self.url = reverse("painel:reminder_preferences")

    def device(self, user=None, suffix="reminder-device", age=timedelta(days=3)):
        device = PushSubscription.objects.create(user=user or self.user, **parse_subscription(subscription(suffix)))
        PushSubscription.objects.filter(pk=device.pk).update(created_at=self.now-age)
        device.refresh_from_db()
        return device

    def move_event(self, hours):
        start = self.now+timedelta(hours=hours)
        Event.objects.filter(pk=self.event.pk).update(start_at=start, end_at=start+timedelta(hours=2))
        self.event.refresh_from_db()

    def event_key(self, prefix):
        return f"{prefix}:{self.event.pk}:{int(self.event.start_at.timestamp())}"

    def bulletin(self, *, age=timedelta(hours=25), pinned=True, team=None, church=None, **kwargs):
        item = Announcement.objects.create(church=church or self.church, team=team, author=self.admin,
            title="Título privado do comunicado", body="Corpo privado do comunicado", pinned=pinned, **kwargs)
        Announcement.objects.filter(pk=item.pk).update(created_at=self.now-age)
        item.refresh_from_db()
        return item

    def swap(self, *, age=timedelta(hours=13)):
        EventAssignment.objects.filter(pk=self.assignment.pk).update(status=EventAssignment.Status.CONFIRMED)
        item = SubstitutionRequest.objects.create(assignment=self.assignment, event=self.event,
            team=self.team, requester=self.user, function=self.fn, reason="Motivo privado do pedido")
        SubstitutionRequest.objects.filter(pk=item.pk).update(created_at=self.now-age)
        return item

    def reminders(self, device, now=None):
        return pending_keys(device, now or self.now)[1]

    def test_preferences_default_enabled_without_writing(self):
        defaults = preferences_for(self.user)
        self.assertTrue(all(getattr(defaults, field) for field in (
            "upcoming", "confirmations", "substitutions", "pinned_announcements")))
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), "Preferências de lembretes")
        self.assertFalse(ReminderPreference.objects.exists())
        self.assertContains(self.client.get(reverse("painel:notification_list")), self.url)

    def test_save_preferences_only_changes_current_user(self):
        other = ReminderPreference.objects.create(user=self.leader, confirmations=True)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(self.url, {"upcoming": "on", "substitutions": "on",
            "user": self.leader.pk, "id": other.pk, "is_superuser": "on"}), self.url)
        current = ReminderPreference.objects.get(user=self.user)
        self.assertTrue(current.upcoming)
        self.assertTrue(current.substitutions)
        self.assertFalse(current.confirmations)
        self.assertFalse(current.pinned_announcements)
        other.refresh_from_db()
        self.assertTrue(other.confirmations)
        self.client.post(self.url, {})
        self.assertEqual(ReminderPreference.objects.filter(user=self.user).count(), 1)
        self.assertFalse(ReminderPreference.objects.get(user=self.user).upcoming)

    def test_preferences_require_login_csrf_and_allowed_method(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, {}).status_code, 403)
        self.assertEqual(client.put(self.url, {}).status_code, 403)
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        csrf_token = client.cookies["csrftoken"].value
        self.assertEqual(client.put(self.url, {}, HTTP_X_CSRFTOKEN=csrf_token).status_code, 405)
        self.assertFalse(ReminderPreference.objects.exists())

    @patch("notificacoes.push_dispatch.send_payload")
    def test_pending_confirmation_followup_after_24h_reminder(self, send):
        device = self.device()
        self.move_event(12)
        AssignmentNoticeRead.objects.create(assignment=self.assignment)
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Lembrete de compromisso")
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(hours=7)):
            self.assertEqual(dispatch_device(device.pk), "sent")
            self.assertEqual(send.call_args.args[1]["title"], "Confirmação pendente")
            self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertEqual(set(device.deliveries.values_list("notice_key", flat=True)),
                         {self.event_key("r"), self.event_key("c")})
        self.assertNotIn(self.event.title, str(send.call_args.args[1]))
        self.assignment.refresh_from_db()
        self.assertEqual(self.assignment.status, EventAssignment.Status.PENDING)
        self.assertEqual(send.call_count, 2)

    def test_confirmed_and_declined_do_not_generate_confirmation_reminder(self):
        device = self.device()
        self.move_event(4)
        for status, expected in ((EventAssignment.Status.CONFIRMED, {self.event_key("r")}),
                                 (EventAssignment.Status.DECLINED, set())):
            with self.subTest(status=status):
                EventAssignment.objects.filter(pk=self.assignment.pk).update(status=status)
                self.assertEqual(self.reminders(device), expected)

    def test_draft_cancelled_past_and_removed_assignments_do_not_remind(self):
        device = self.device()
        self.move_event(4)
        Event.objects.filter(pk=self.event.pk).update(is_published=False)
        self.assertFalse(self.reminders(device))
        Event.objects.filter(pk=self.event.pk).update(is_published=True, status=Event.Status.CANCELLED)
        self.assertFalse(self.reminders(device))
        Event.objects.filter(pk=self.event.pk).update(status=Event.Status.SCHEDULED)
        self.move_event(-3)
        self.assertFalse(self.reminders(device))
        self.move_event(4)
        TeamMember.objects.filter(pk=self.member.pk).update(is_active=False, removed_at=self.now)
        self.assertFalse(self.reminders(device))

    @patch("notificacoes.push_dispatch.send_payload")
    def test_opt_out_never_disables_new_notices(self, send):
        device = self.device()
        self.move_event(4)
        item = self.bulletin()
        ReminderPreference.objects.create(user=self.user, upcoming=False, confirmations=False,
            substitutions=False, pinned_announcements=False)
        self.assertEqual(pending_keys(device, self.now), ({f"a:{self.assignment.pk}", f"b:{item.pk}"}, set()))
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(device.deliveries.count(), 2)

    def test_upcoming_and_confirmation_preferences_are_independent(self):
        device = self.device()
        self.move_event(4)
        pref = ReminderPreference.objects.create(user=self.user, upcoming=False)
        self.assertEqual(self.reminders(device), {self.event_key("c")})
        ReminderPreference.objects.filter(pk=pref.pk).update(upcoming=True, confirmations=False)
        self.assertEqual(self.reminders(device), {self.event_key("r")})

    @patch("notificacoes.push_dispatch.send_payload")
    def test_changed_event_time_gets_new_reminder_keys(self, send):
        device = self.device()
        self.move_event(4)
        self.assertEqual(dispatch_device(device.pk), "sent")
        first = self.event_key("c")
        self.move_event(5)
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertNotEqual(first, self.event_key("c"))
        self.assertTrue(device.deliveries.filter(notice_key=first).exists())
        self.assertTrue(device.deliveries.filter(notice_key=self.event_key("c")).exists())
        self.assertEqual(dispatch_device(device.pk), "skipped")

    def test_multiple_functions_same_event_share_reminder_keys(self):
        device = self.device()
        self.move_event(4)
        vocal = MinistryFunction.objects.create(name="Vocal lembretes", category=MinistryFunction.Category.VOCAL)
        self.member.functions.add(vocal)
        EventAssignment.objects.create(event=self.event, member=self.member, function=vocal)
        self.assertEqual(self.reminders(device), {self.event_key("c"), self.event_key("r")})

    @patch("notificacoes.push_dispatch.send_payload")
    def test_substitution_only_reminds_managing_leader_and_admin(self, send):
        item = self.swap()
        leader_device = self.device(self.leader, "leader")
        for user, suffix, expected in ((self.user, "member", set()),
            (self.other_leader, "other-leader", set()), (self.foreign, "foreign", set()),
            (self.admin, "admin", {f"s:{item.pk}"})):
            with self.subTest(user=user.username):
                self.assertEqual(self.reminders(self.device(user, suffix)), expected)
        self.assertEqual(dispatch_device(leader_device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Substituições pendentes")
        self.assertNotIn(item.reason, str(send.call_args.args[1]))
        self.assertEqual(dispatch_device(leader_device.pk), "skipped")
        self.assertTrue(leader_device.deliveries.filter(notice_key=f"s:{item.pk}").exists())

    def test_substitution_wait_threshold_and_closed_request(self):
        device = self.device(self.leader)
        item = self.swap(age=timedelta(hours=11))
        self.assertFalse(self.reminders(device))
        SubstitutionRequest.objects.filter(pk=item.pk).update(created_at=self.now-timedelta(hours=13))
        self.assertEqual(self.reminders(device), {f"s:{item.pk}"})
        for status in (SubstitutionRequest.Status.APPROVED, SubstitutionRequest.Status.REJECTED,
                       SubstitutionRequest.Status.CANCELLED):
            SubstitutionRequest.objects.filter(pk=item.pk).update(status=status)
            self.assertFalse(self.reminders(device))

    def test_substitution_original_slot_must_remain_valid(self):
        device = self.device(self.leader)
        item = self.swap()
        self.assertEqual(self.reminders(device), {f"s:{item.pk}"})
        EventAssignment.objects.filter(pk=self.assignment.pk).update(status=EventAssignment.Status.DECLINED)
        self.assertFalse(self.reminders(device))
        EventAssignment.objects.filter(pk=self.assignment.pk).update(status=EventAssignment.Status.CONFIRMED)
        Event.objects.filter(pk=self.event.pk).update(is_published=False)
        self.assertFalse(self.reminders(device))
        Event.objects.filter(pk=self.event.pk).update(is_published=True)
        TeamMember.objects.filter(pk=self.lead_link.pk).update(access_level=TeamMember.AccessLevel.MEMBER)
        self.assertFalse(self.reminders(device))

    def test_substitution_opt_out(self):
        device = self.device(self.leader)
        item = self.swap()
        self.assertEqual(self.reminders(device), {f"s:{item.pk}"})
        ReminderPreference.objects.create(user=self.leader, substitutions=False)
        self.assertFalse(self.reminders(device))

    @patch("notificacoes.push_dispatch.send_payload")
    def test_important_bulletin_followup_deduplicates(self, send):
        device = self.device(self.leader)
        item = self.bulletin(team=self.team, age=timedelta(hours=1))
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Novo comunicado")
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(hours=24)):
            self.assertEqual(dispatch_device(device.pk), "sent")
            self.assertEqual(send.call_args.args[1]["title"], "Comunicado importante")
            self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertNotIn(item.title, str(send.call_args.args[1]))
        self.assertNotIn(item.body, str(send.call_args.args[1]))
        self.assertEqual(set(device.deliveries.values_list("notice_key", flat=True)), {f"b:{item.pk}", f"p:{item.pk}"})

    def test_pinned_reminders_ignore_read_archived_old_and_wrong_audience(self):
        device = self.device(self.leader, age=timedelta(days=10))
        read = self.bulletin(team=self.team)
        AnnouncementRead.objects.create(announcement=read, user=self.leader)
        self.bulletin(team=self.team, archived_at=self.now)
        self.bulletin(team=self.team, pinned=False)
        self.bulletin(team=self.team, age=timedelta(days=8))
        self.bulletin(team=self.other_team)
        self.bulletin(church=self.foreign_church)
        self.bulletin(team=self.team, age=timedelta(hours=23))
        valid = self.bulletin(team=self.team)
        self.assertEqual(self.reminders(device), {f"p:{valid.pk}"})
        TeamMember.objects.filter(pk=self.lead_link.pk).update(is_active=False, removed_at=self.now)
        self.assertFalse(self.reminders(device))

    def test_pinned_reminder_does_not_replay_older_than_subscription(self):
        self.bulletin(team=self.team, age=timedelta(days=2))
        device = self.device(self.leader, age=timedelta(hours=1))
        self.assertFalse(self.reminders(device))

    def test_pinned_opt_out_does_not_hide_new_bulletin(self):
        device = self.device(self.leader)
        item = self.bulletin(team=self.team)
        ReminderPreference.objects.create(user=self.leader, pinned_announcements=False)
        self.assertEqual(pending_keys(device, self.now), ({f"b:{item.pk}"}, set()))

    @patch("notificacoes.push_dispatch.send_payload")
    def test_nonurgent_cooldown_groups_and_defers_new_reminders(self, send):
        device = self.device(self.leader)
        first = self.bulletin(team=self.team)
        PushDelivery.objects.create(subscription=device, notice_key=f"b:{first.pk}")
        self.assertEqual(dispatch_device(device.pk), "sent")
        second = self.bulletin(team=self.team)
        PushDelivery.objects.create(subscription=device, notice_key=f"b:{second.pk}")
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertFalse(device.deliveries.filter(notice_key=f"p:{second.pk}").exists())
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(hours=13)):
            self.assertEqual(dispatch_device(device.pk), "sent")
            self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertTrue(device.deliveries.filter(notice_key=f"p:{second.pk}").exists())
        self.assertEqual(send.call_count, 2)

    def test_urgent_confirmation_bypasses_nonurgent_cooldown(self):
        device = self.device()
        self.move_event(4)
        PushDelivery.objects.create(subscription=device, notice_key="p:1234")
        self.assertEqual(self.reminders(device), {self.event_key("r"), self.event_key("c")})

    @patch("notificacoes.push_dispatch.send_payload", side_effect=PushFailure(503))
    def test_failed_reminder_rechecks_action_before_retry(self, send):
        device = self.device()
        self.move_event(4)
        AssignmentNoticeRead.objects.create(assignment=self.assignment)
        ReminderPreference.objects.create(user=self.user, upcoming=False)
        self.assertEqual(dispatch_device(device.pk), "failed")
        self.assertFalse(device.deliveries.exists())
        EventAssignment.objects.filter(pk=self.assignment.pk).update(status=EventAssignment.Status.CONFIRMED)
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(minutes=16)):
            self.assertEqual(dispatch_device(device.pk), "skipped")
        device.refresh_from_db()
        self.assertIsNone(device.next_attempt_at)
        self.assertEqual(send.call_count, 1)

    def test_diagnostics_are_exclusive_to_global_admin(self):
        own = self.device(self.user, "own-private-endpoint")
        other = self.device(self.foreign, "foreign-private-endpoint")
        PushDelivery.objects.create(subscription=own, notice_key="p:1234")
        PushDelivery.objects.create(subscription=other, notice_key="p:5678")
        PushSubscription.objects.filter(pk=own.pk).update(next_attempt_at=self.now+timedelta(minutes=15))
        diagnostics_url = reverse("painel:notification_diagnostics")
        staff = get_user_model().objects.create_user(username="reminder_staff", is_staff=True)
        for user in (self.user, self.leader, self.foreign, staff):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                with patch("notificacoes.preference_views.delivery_summary") as summary:
                    response = self.client.get(self.url)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn("diagnostics", response.context)
                    self.assertNotIn("admin_diagnostics", response.context)
                    self.assertNotContains(response, "Diagnóstico de notificações")
                    self.assertNotContains(response, diagnostics_url)
                    self.assertNotContains(response, own.endpoint)
                    self.assertNotContains(response, other.endpoint)
                    self.assertEqual(self.client.get(diagnostics_url).status_code, 403)
                    summary.assert_not_called()
                inbox = self.client.get(reverse("painel:notification_list"))
                self.assertContains(inbox, "Personalizar notificações")
                self.assertNotContains(inbox, diagnostics_url)
        self.client.force_login(self.admin)
        response = self.client.get(diagnostics_url)
        self.assertEqual(response.context["admin_diagnostics"]["registered"], 2)
        self.assertEqual(response.context["admin_diagnostics"]["recent_keys"], 2)
        self.assertEqual(response.context["admin_diagnostics"]["retry_pending"], 1)
        self.assertContains(response, "Diagnóstico geral — Administração")
        self.assertNotContains(response, own.endpoint)
        self.assertNotContains(response, other.endpoint)
        self.assertIn("no-store", response["Cache-Control"])
        inbox = self.client.get(reverse("painel:notification_list"))
        self.assertContains(inbox, 'href="' + diagnostics_url + '"', count=1)
        self.assertNotContains(inbox, 'class="louvor-notification-diagnostics"')
        preferences = self.client.get(self.url)
        self.assertNotIn("admin_diagnostics", preferences.context)
        self.assertNotContains(preferences, "Diagnóstico geral — Administração")

    def test_diagnostics_require_login_and_are_read_only(self):
        diagnostics_url = reverse("painel:notification_diagnostics")
        self.assertEqual(self.client.get(diagnostics_url).status_code, 302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(diagnostics_url).status_code, 200)
        self.assertEqual(self.client.head(diagnostics_url).status_code, 200)
        self.assertEqual(self.client.post(diagnostics_url, {}).status_code, 405)
        self.assertEqual(self.client.put(diagnostics_url, {}).status_code, 405)

    def test_dashboard_greeting_without_redundant_eyebrow(self):
        for user in (self.user, self.leader, self.admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("painel:dashboard"))
                self.assertContains(response, "Olá,")
                self.assertContains(response, "Acompanhe a programação da sua equipe.")
                self.assertNotContains(response, "PAINEL DO MINISTÉRIO")

    @override_settings(LOUVOR_PUSH_CRON_ENABLED=True, LOUVOR_PUSH_CRON_TOKEN="a"*64,
                       LOUVOR_PUSH_ENABLED=True, LOUVOR_VAPID_PUBLIC_KEY=PUBLIC)
    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_cron.dispatch_device", return_value="failed")
    def test_cron_persists_last_batch_summary_for_admin(self, dispatch, ready):
        device = self.device()
        response = self.client.post(reverse("painel:push_cron"), data="{}", content_type="application/json",
            secure=True, HTTP_AUTHORIZATION="Bearer "+"a"*64)
        self.assertEqual(response.status_code, 502)
        state = PushCronState.objects.get(pk=1)
        self.assertIsNotNone(state.last_run_at)
        self.assertEqual(state.last_run_summary["checked"], 1)
        self.assertEqual(state.last_run_summary["failed"], 1)
        self.assertNotIn(device.endpoint, str(state.last_run_summary))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("painel:notification_diagnostics")), "Último lote automático concluído")
