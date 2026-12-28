"""Run with config.test_settings. No external push requests are made."""
import base64
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember, MinistryFunction
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from .models import EventUpdateNotice, PushSubscription, PushDelivery
from .push_config import parse_subscription, validate_endpoint
from .push_dispatch import dispatch_device, PushFailure


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


PUBLIC = b64(b"\x04" + b"x"*64)
AUTH = b64(b"a"*16)


def subscription(suffix="test-token"):
    return {"endpoint": "https://fcm.googleapis.com/fcm/send/" + suffix,
            "keys": {"p256dh": PUBLIC, "auth": AUTH}}


@override_settings(LOUVOR_PUSH_ENABLED=True, LOUVOR_VAPID_PUBLIC_KEY=PUBLIC)
class PushTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.user = users.create_user(username="push_member")
        cls.other = users.create_user(username="push_other")
        cls.unlinked = users.create_user(username="push_unlinked")
        church = Church.objects.create(name="Igreja push")
        cls.team = Team.objects.create(church=church, name="Base")
        cls.member = TeamMember.objects.create(user=cls.user, team=cls.team)
        TeamMember.objects.create(user=cls.other, team=cls.team)
        cls.fn = MinistryFunction.objects.create(name="Bateria push", category=MinistryFunction.Category.INSTRUMENT)
        cls.member.functions.add(cls.fn)
        cls.event = Event.objects.create(team=cls.team, title="Culto push", event_type=Event.EventType.SERVICE,
            start_at=timezone.now()+timedelta(hours=12), end_at=timezone.now()+timedelta(hours=14), is_published=True)
        cls.assignment = EventAssignment.objects.create(event=cls.event, member=cls.member, function=cls.fn)

    def setUp(self):
        self.url = reverse("painel:push_device")
        self.client.force_login(self.user)

    def post(self, data):
        return self.client.post(self.url, data=json.dumps(data), content_type="application/json")

    def device(self, suffix="test-token"):
        return PushSubscription.objects.create(user=self.user, **parse_subscription(subscription(suffix)))

    def test_requires_login_and_post(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 302)

    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, data=json.dumps({"action":"enable", "subscription":subscription()}), content_type="application/json").status_code, 403)

    @override_settings(LOUVOR_PUSH_ENABLED=False)
    def test_disabled_does_not_enroll(self):
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 503)
        self.assertFalse(PushSubscription.objects.exists())

    def test_enroll_status_and_disable(self):
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 200)
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 200)
        self.assertEqual(PushSubscription.objects.count(), 1)
        self.assertTrue(self.post({"action":"status", "endpoint":subscription()["endpoint"]}).json()["enabled"])
        self.assertEqual(self.post({"action":"disable", "endpoint":subscription()["endpoint"]}).status_code, 200)
        self.assertFalse(PushSubscription.objects.exists())

    def test_cannot_claim_or_disable_another_users_endpoint(self):
        device = self.device()
        self.client.force_login(self.other)
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 409)
        self.assertFalse(self.post({"action":"status", "endpoint":device.endpoint}).json()["enabled"])
        self.post({"action":"disable", "endpoint":device.endpoint})
        self.assertTrue(PushSubscription.objects.filter(pk=device.pk,user=self.user).exists())

    def test_logout_only_revokes_current_device(self):
        second = self.device("second-device")
        self.post({"action":"enable", "subscription":subscription()})
        self.client.logout()
        self.assertEqual(list(PushSubscription.objects.values_list("pk",flat=True)), [second.pk])

    def test_no_active_team(self):
        self.client.force_login(self.unlinked)
        self.assertEqual(self.post({"action":"enable", "subscription":subscription()}).status_code, 403)

    def test_invalid_endpoint(self):
        for endpoint in ("http://fcm.googleapis.com/fcm/send/x", "https://localhost/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.evil.test/fcm/send/x", "https://fcm.googleapis.com@evil.test/x", "https://fcm.googleapis.com:443/fcm/send/x", "https://fcm.googleapis.com/fcm/send/../x"):
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(ValueError):
                    validate_endpoint(endpoint)

    @patch("notificacoes.push_dispatch.send_payload")
    def test_delivery_deduplicates_new_assignment_and_24h_reminder(self, send):
        device = self.device()
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(PushDelivery.objects.filter(subscription=device).count(), 2)
        self.assertEqual(dispatch_device(device.pk), "skipped")
        send.assert_called_once()
        self.assertNotIn(self.user.username, str(send.call_args.args[1]))
        self.assertNotIn(self.event.title, str(send.call_args.args[1]))

    @patch("notificacoes.push_dispatch.send_payload")
    def test_drafts_and_declines_do_not_notify(self, send):
        device = self.device()
        self.event.is_published = False
        self.event.save(update_fields=["is_published"])
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.event.is_published = True
        self.event.save(update_fields=["is_published"])
        self.assignment.status = EventAssignment.Status.DECLINED
        self.assignment.save(update_fields=["status"])
        self.assertEqual(dispatch_device(device.pk), "skipped")
        send.assert_not_called()

    @patch("notificacoes.push_dispatch.send_payload")
    def test_revoked_membership_does_not_notify(self, send):
        device = self.device()
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        self.assertEqual(dispatch_device(device.pk), "skipped")
        send.assert_not_called()

    @patch("notificacoes.push_dispatch.send_payload", side_effect=PushFailure(410))
    def test_expired_subscription_removed(self, send):
        device = self.device()
        self.assertEqual(dispatch_device(device.pk), "expired")
        self.assertFalse(PushSubscription.objects.filter(pk=device.pk).exists())

    @patch("notificacoes.push_dispatch.send_payload", side_effect=PushFailure(503))
    def test_temporary_failure_retries_later_without_marking_delivered(self, send):
        device = self.device()
        self.assertEqual(dispatch_device(device.pk), "failed")
        self.assertFalse(PushDelivery.objects.exists())
        self.assertEqual(dispatch_device(device.pk), "skipped")
        send.assert_called_once()

    @patch("notificacoes.push_dispatch.send_payload")
    def test_update_after_subscription_is_sent_once(self, send):
        device = self.device()
        dispatch_device(device.pk)
        EventUpdateNotice.objects.create(recipient=self.user, event=self.event, kind=EventUpdateNotice.Kind.REPERTOIRE, message="Atualização")
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertEqual(send.call_count, 2)

    @patch("notificacoes.push_dispatch.send_payload")
    def test_assignment_only_has_specific_title(self, send):
        device = self.device()
        Event.objects.filter(pk=self.event.pk).update(
            start_at=timezone.now()+timedelta(hours=48),
            end_at=timezone.now()+timedelta(hours=50),
        )
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Você foi escalado no Louvor APP")
        self.assertEqual(PushDelivery.objects.filter(subscription=device).count(), 1)

    @patch("notificacoes.push_dispatch.send_payload")
    def test_updates_have_specific_titles_without_private_details(self, send):
        device = self.device()
        dispatch_device(device.pk)
        for kind, title in [(EventUpdateNotice.Kind.REPERTOIRE, "Repertório atualizado"),
                            (EventUpdateNotice.Kind.EVENT, "Programação alterada"),
                            (EventUpdateNotice.Kind.DECLINED, "Escala recusada"),
                            (EventUpdateNotice.Kind.REMOVED, "Escala alterada")]:
            with self.subTest(kind=kind):
                EventUpdateNotice.objects.create(recipient=self.user, event=self.event,
                    kind=kind, message="private-test-detail")
                self.assertEqual(dispatch_device(device.pk), "sent")
                payload = send.call_args.args[1]
                self.assertEqual(payload["title"], title)
                self.assertNotIn("private-test-detail", str(payload))
                self.assertNotIn(self.event.title, str(payload))
        self.assertEqual(dispatch_device(device.pk), "skipped")

    @patch("notificacoes.push_dispatch.send_payload")
    def test_mixed_updates_group_into_one_generic_push(self, send):
        device = self.device()
        dispatch_device(device.pk)
        for kind in (EventUpdateNotice.Kind.EVENT, EventUpdateNotice.Kind.REPERTOIRE):
            EventUpdateNotice.objects.create(recipient=self.user, event=self.event,
                kind=kind, message="Atualização")
        self.assertEqual(dispatch_device(device.pk), "sent")
        self.assertEqual(send.call_args.args[1]["title"], "Atualização importante no Louvor APP")
        self.assertEqual(dispatch_device(device.pk), "skipped")
        self.assertEqual(send.call_count, 2)
