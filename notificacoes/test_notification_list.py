"""Read history must not bypass permissions or change attendance status."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from .models import AssignmentNoticeRead, EventUpdateNotice, ReminderPreference, PushSubscription
from .test_push import PUBLIC, subscription


class NotificationInboxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.user = users.create_user(username="inbox_member")
        cls.other = users.create_user(username="inbox_other")
        cls.team = Team.objects.create(church=Church.objects.create(name="Igreja inbox"), name="Base")
        member = TeamMember.objects.create(user=cls.user, team=cls.team)
        other_member = TeamMember.objects.create(user=cls.other, team=cls.team)
        fn = MinistryFunction.objects.create(name="Bateria inbox", category=MinistryFunction.Category.INSTRUMENT)
        member.functions.add(fn)
        other_member.functions.add(fn)
        start = timezone.now() + timedelta(days=3)
        cls.event = Event.objects.create(team=cls.team, title="Culto inbox", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start+timedelta(hours=2), is_published=True)
        cls.assignment = EventAssignment.objects.create(event=cls.event, member=member, function=fn)
        cls.other_assignment = EventAssignment.objects.create(event=cls.event, member=other_member, function=fn)
        cls.notice = EventUpdateNotice.objects.create(recipient=cls.user, event=cls.event,
            kind=EventUpdateNotice.Kind.REPERTOIRE, message="Aviso do integrante")
        cls.other_notice = EventUpdateNotice.objects.create(recipient=cls.other, event=cls.event,
            kind=EventUpdateNotice.Kind.REPERTOIRE, message="Aviso privado de outro integrante")

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("painel:notification_list")

    def test_default_only_unread(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["read_filter"], "nao-lidas")
        self.assertEqual(response.context["unread_count"], 2)
        self.assertEqual(list(response.context["page_obj"].object_list), [self.assignment])
        self.assertEqual(list(response.context["update_page"].object_list), [self.notice])
        self.assertNotContains(response, self.other_notice.message)
        self.assertEqual(self.client.get(self.url, {"filtro": "invalid"}).context["read_filter"], "nao-lidas")

    def test_read_update_moves_to_history(self):
        response = self.client.post(reverse("painel:update_notice_read", args=[self.notice.pk]), follow=True)
        self.assertRedirects(response, self.url)
        self.assertEqual(response.context["unread_count"], 1)
        self.assertNotContains(response, self.notice.message)
        history = self.client.get(self.url, {"filtro": "lidas"})
        self.assertContains(history, self.notice.message)
        self.assertEqual(history.context["unread_count"], 1)
        self.assertNotContains(history, "Marcar como lida")
        self.assertEqual(EventUpdateNotice.objects.filter(pk=self.notice.pk, read_at__isnull=False).count(), 1)

    def test_read_assignment_does_not_confirm_attendance(self):
        response = self.client.post(reverse("painel:notification_read", args=[self.assignment.pk]), follow=True)
        self.assertRedirects(response, self.url)
        self.assertEqual(response.context["page_obj"].paginator.count, 0)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertContains(response, "Ver minhas escalas")
        self.assignment.refresh_from_db()
        self.assertEqual(self.assignment.status, EventAssignment.Status.PENDING)
        history = self.client.get(self.url, {"filtro": "lidas"})
        self.assertEqual(list(history.context["page_obj"].object_list), [self.assignment])
        self.assertContains(history, "Responder escala")
        self.assertTrue(AssignmentNoticeRead.objects.filter(assignment=self.assignment).exists())

    def test_empty_inbox_retains_unconfirmed_commitment_and_history(self):
        AssignmentNoticeRead.objects.create(assignment=self.assignment)
        EventUpdateNotice.objects.filter(pk=self.notice.pk).update(read_at=timezone.now())
        response = self.client.get(self.url)
        self.assertContains(response, "Você está em dia!")
        self.assertContains(response, "Consultar avisos lidos")
        self.assertEqual(response.context["unread_count"], 0)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertNotContains(response, 'class="notice-card')

    def test_history_only_visible_to_owner(self):
        AssignmentNoticeRead.objects.create(assignment=self.other_assignment)
        EventUpdateNotice.objects.filter(pk=self.other_notice.pk).update(read_at=timezone.now())
        history = self.client.get(self.url, {"filtro": "lidas"})
        self.assertEqual(history.context["page_obj"].paginator.count, 0)
        self.assertEqual(history.context["update_page"].paginator.count, 0)
        self.assertNotContains(history, self.other_notice.message)
        self.assertEqual(self.client.post(reverse("painel:update_notice_read", args=[self.other_notice.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("painel:notification_read", args=[self.other_assignment.pk])).status_code, 404)

    def test_pagination_preserves_history_filter(self):
        EventUpdateNotice.objects.bulk_create([
            EventUpdateNotice(recipient=self.user, event=self.event, kind=EventUpdateNotice.Kind.EVENT,
                message=f"Histórico {i}", read_at=timezone.now()) for i in range(21)
        ])
        response = self.client.get(self.url, {"filtro": "lidas"})
        self.assertContains(response, 'href="?filtro=lidas&amp;updates_page=2&amp;page=1"')
        self.assertEqual(response.context["update_page"].paginator.count, 21)
        response = self.client.get(self.url, {"filtro": "lidas", "updates_page": 2})
        self.assertEqual(len(response.context["update_page"].object_list), 1)
        self.assertEqual(response.context["unread_count"], 2)

    @override_settings(LOUVOR_PUSH_ENABLED=True, LOUVOR_VAPID_PUBLIC_KEY=PUBLIC)
    def test_settings_follow_summary_tabs_and_inbox_cards(self):
        response = self.client.get(self.url)
        html = response.content.decode("utf-8")
        positions = [html.index(marker) for marker in (
            'class="notice-summary"', 'class="louvor-agenda-tabs notice-tabs"',
            'class="notice-card', 'id="configuracoes-notificacoes"')]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(response, 'id="configuracoes-notificacoes"', count=1)
        self.assertContains(response, 'data-push-enable')
        self.assertContains(response, 'data-push-disable')
        self.assertContains(response, '<details class="louvor-notification-preferences">')
        self.assertContains(response, 'Personalizar notificações')
        self.assertNotContains(response, 'Diagnóstico geral — Administração')

    @override_settings(LOUVOR_PUSH_ENABLED=False)
    def test_default_preferences_are_enabled_and_accessible_without_push(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Personalizar notificações')
        self.assertNotContains(response, 'data-push-enable')
        self.assertTrue(all(response.context['reminder_form'][field].value() for field in (
            'upcoming', 'confirmations', 'substitutions', 'pinned_announcements')))
        self.assertFalse(ReminderPreference.objects.exists())

    def test_inline_preferences_save_preserves_read_tab_and_current_user(self):
        other = ReminderPreference.objects.create(user=self.other)
        response = self.client.post(reverse('painel:reminder_preferences'), {
            'return_to': 'inbox', 'filtro': 'lidas', 'upcoming': 'on', 'user': self.other.pk,
        })
        target = self.url + '?filtro=lidas&preferencias=1#configuracoes-notificacoes'
        self.assertRedirects(response, target, fetch_redirect_response=False)
        page = self.client.get(self.url, {'filtro': 'lidas', 'preferencias': '1'})
        self.assertContains(page, '<details class="louvor-notification-preferences" open>')
        self.assertContains(page, 'Preferências de lembretes salvas.')
        self.assertEqual(page.context['read_filter'], 'lidas')
        self.assertTrue(page.context['reminder_form']['upcoming'].value())
        self.assertFalse(page.context['reminder_form']['confirmations'].value())
        other.refresh_from_db()
        self.assertTrue(other.confirmations)
        self.assertEqual(page.context['pending_count'], 1)

    def test_inline_preferences_require_csrf_and_never_redirect_externally(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        endpoint = reverse('painel:reminder_preferences')
        self.assertEqual(client.post(endpoint, {'return_to': 'inbox'}).status_code, 403)
        client.get(self.url)
        token = client.cookies['csrftoken'].value
        response = client.post(endpoint, {'return_to': 'inbox', 'filtro': 'https://example.com'},
                               HTTP_X_CSRFTOKEN=token)
        self.assertRedirects(response, self.url + '?filtro=nao-lidas&preferencias=1#configuracoes-notificacoes',
                             fetch_redirect_response=False)

    @override_settings(LOUVOR_PUSH_ENABLED=True, LOUVOR_VAPID_PUBLIC_KEY=PUBLIC)
    def test_device_activation_uses_defaults_and_preserves_existing_preferences(self):
        endpoint = reverse('painel:push_device')
        sub = subscription('notification-settings-device')
        enable = {'action': 'enable', 'subscription': sub}
        self.assertEqual(self.client.post(endpoint, enable, content_type='application/json').status_code, 200)
        self.assertFalse(ReminderPreference.objects.filter(user=self.user).exists())
        self.assertTrue(self.client.get(self.url).context['reminder_form']['confirmations'].value())
        ReminderPreference.objects.create(user=self.user, confirmations=False)
        self.assertEqual(self.client.post(endpoint, {'action': 'disable', 'endpoint': sub['endpoint']},
                                          content_type='application/json').status_code, 200)
        self.assertFalse(PushSubscription.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.get(self.url).context['unread_count'], 2)
        self.assertEqual(self.client.post(endpoint, enable, content_type='application/json').status_code, 200)
        self.assertFalse(ReminderPreference.objects.get(user=self.user).confirmations)
