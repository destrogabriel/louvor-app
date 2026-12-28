"""Cloud endpoint tests. No HTTP calls to external push providers."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember, MinistryFunction
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from .models import EventUpdateNotice, PushCronState, PushDelivery, PushSubscription
from .push_config import parse_subscription
from .push_dispatch import PushFailure
from .test_push import PUBLIC, subscription

TOKEN = "a" * 64  # Deliberately fake; only for tests.


@override_settings(LOUVOR_PUSH_CRON_ENABLED=True, LOUVOR_PUSH_CRON_TOKEN=TOKEN,
                   LOUVOR_PUSH_ENABLED=True, LOUVOR_VAPID_PUBLIC_KEY=PUBLIC)
class CloudPushTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="cron_member")
        cls.admin = get_user_model().objects.create_superuser(username="cron_admin", password="test-only")
        cls.church = Church.objects.create(name="Igreja cron")
        cls.team = Team.objects.create(church=cls.church, name="Base")
        cls.member = TeamMember.objects.create(user=cls.user, team=cls.team)
        cls.fn = MinistryFunction.objects.create(name="Bateria cron", category=MinistryFunction.Category.INSTRUMENT)
        cls.member.functions.add(cls.fn)
        cls.event = Event.objects.create(team=cls.team, title="Culto cron", event_type=Event.EventType.SERVICE,
                                         start_at=timezone.now()+timedelta(hours=8),
                                         end_at=timezone.now()+timedelta(hours=10), is_published=True)
        EventAssignment.objects.create(event=cls.event, member=cls.member, function=cls.fn)

    def setUp(self):
        self.url = reverse("painel:push_cron")
        self.client = Client(enforce_csrf_checks=True)

    def invoke(self, token=TOKEN, *, secure=True, client=None):
        headers = {} if token is None else {"HTTP_AUTHORIZATION": "Bearer " + token}
        return (client or self.client).post(self.url, data="{}", content_type="application/json",
                                            secure=secure, **headers)

    def device(self, suffix="cron-device"):
        return PushSubscription.objects.create(user=self.user, **parse_subscription(subscription(suffix)))

    @override_settings(LOUVOR_PUSH_CRON_ENABLED=False)
    def test_disabled_by_default_switch(self):
        self.assertEqual(self.invoke().status_code, 404)
        self.assertFalse(PushCronState.objects.exists())

    @override_settings(LOUVOR_PUSH_CRON_TOKEN="short")
    def test_rejects_weak_configuration(self):
        self.assertEqual(self.invoke("short").status_code, 404)

    def test_requires_post_and_https(self):
        self.assertEqual(self.client.get(self.url, secure=True).status_code, 405)
        self.assertEqual(self.invoke(secure=False).status_code, 403)
        self.assertFalse(PushCronState.objects.exists())

    def test_session_and_missing_or_wrong_token_are_not_enough(self):
        self.client.force_login(self.admin)
        for token in (None, "b"*64, "wrong", TOKEN+"x"):
            with self.subTest(token=token):
                self.assertEqual(self.invoke(token).status_code, 403)
        self.assertFalse(PushCronState.objects.exists())

    @patch("notificacoes.push_cron.sender_available", return_value=False)
    def test_sender_not_configured(self, ready):
        self.assertEqual(self.invoke().status_code, 503)
        self.assertFalse(PushCronState.objects.exists())

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_dispatch.send_payload")
    def test_sends_real_pending_notices_and_throttles_repeats(self, send, ready):
        device = self.device()
        response = self.invoke()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sent"], 1)
        self.assertEqual(PushDelivery.objects.filter(subscription=device).count(), 2)
        self.assertEqual(self.invoke().json()["status"], "busy_or_recent")
        PushCronState.objects.update(lease_until=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.invoke().json()["skipped"], 1)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1]["title"], "Novos avisos e lembrete")
        self.assertNotIn(self.user.username, response.content.decode())
        self.assertNotIn(device.endpoint, response.content.decode())
        self.assertIn("no-store", response["Cache-Control"])

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_dispatch.send_payload")
    def test_decline_reaches_leaders_inbox_and_only_pushes_unread_on_enabled_devices(self, send, ready):
        leaders = []
        for name in ("unread", "already-read", "no-device"):
            leader = get_user_model().objects.create_user(username=name)
            TeamMember.objects.create(user=leader, team=self.team, access_level=TeamMember.AccessLevel.LEADER)
            if name != "no-device":
                PushSubscription.objects.create(user=leader, **parse_subscription(subscription(name)))
            leaders.append(leader)
        self.device()  # The member declining the assignment also has push enabled.
        member = Client()
        member.force_login(self.user)
        slot = self.event.assignments.get()
        answer = reverse("painel:assignment_response", args=[slot.pk])
        self.assertEqual(member.post(answer, {"status": "DECLINED"}).status_code, 302)
        notices = EventUpdateNotice.objects.filter(event=self.event, kind=EventUpdateNotice.Kind.DECLINED)
        self.assertCountEqual(notices.values_list("recipient_id", flat=True), [user.pk for user in leaders])
        notices.filter(recipient=leaders[1]).update(read_at=timezone.now())
        self.assertEqual(self.invoke().json()["sent"], 1)
        send.assert_called_once()
        device, payload = send.call_args.args
        self.assertEqual(device.user_id, leaders[0].pk)
        self.assertEqual(payload["title"], "Escala recusada")
        self.assertNotIn(self.user.username, str(payload))
        self.assertNotIn(self.event.title, str(payload))
        PushCronState.objects.update(lease_until=None)
        self.assertEqual(self.invoke().json()["sent"], 0)
        send.assert_called_once()

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_dispatch.send_payload")
    def test_revoked_link_no_delivery(self, send, ready):
        self.device()
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        self.assertEqual(self.invoke().json()["skipped"], 1)
        send.assert_not_called()

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_dispatch.send_payload", side_effect=PushFailure(503))
    def test_provider_failure_has_safe_summary_and_retry(self, send, ready):
        device = self.device()
        response = self.invoke()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["failed"], 1)
        self.assertFalse(PushDelivery.objects.exists())
        device.refresh_from_db()
        self.assertGreater(device.next_attempt_at, timezone.now())
        self.assertNotIn(device.endpoint, response.content.decode())

    @patch("notificacoes.push_cron.MAX_DEVICES", 2)
    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_cron.dispatch_device", return_value="skipped")
    def test_batch_cursor_rotates_and_wraps(self, dispatch, ready):
        devices = [self.device(f"cron-{i}") for i in range(3)]
        self.assertEqual(self.invoke().json()["checked"], 2)
        PushCronState.objects.update(lease_until=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.invoke().json()["checked"], 2)
        self.assertEqual([call.args[0] for call in dispatch.call_args_list],
                         [devices[0].pk, devices[1].pk, devices[2].pk, devices[0].pk])

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_cron.dispatch_device", return_value="skipped")
    @patch("notificacoes.push_cron.monotonic", side_effect=[0, 1, 11])
    def test_time_budget_persists_progress(self, clock, dispatch, ready):
        first = self.device("first")
        self.device("second")
        response = self.invoke()
        self.assertTrue(response.json()["budget_reached"])
        self.assertEqual(response.json()["checked"], 1)
        self.assertEqual(PushCronState.objects.get(pk=1).last_device_id, first.pk)
        dispatch.assert_called_once_with(first.pk)

    @patch("notificacoes.push_cron.sender_available", return_value=True)
    @patch("notificacoes.push_cron.dispatch_device", side_effect=RuntimeError("private-data"))
    def test_unexpected_failure_not_exposed(self, dispatch, ready):
        self.device()
        response = self.invoke()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private-data", response.content.decode())
