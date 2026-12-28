"""Personal agenda/history boundaries and team authorization."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment
from igrejas.models import Church


class AgendaHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.user = users.create_user(username="history_user")
        cls.leader = users.create_user(username="history_leader")
        cls.other = users.create_user(username="history_other")
        cls.admin = users.create_superuser(username="history_admin", password="test")
        church = Church.objects.create(name="Igreja")
        cls.base = Team.objects.create(church=church, name="Base X")
        cls.vocal = Team.objects.create(church=church, name="Louvor")
        cls.extra = Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Equipe reservada")
        cls.member = TeamMember.objects.create(user=cls.user, team=cls.base)
        cls.old_member = TeamMember.objects.create(user=cls.user, team=cls.vocal, is_active=False)
        cls.other_member = TeamMember.objects.create(user=cls.other, team=cls.extra)
        TeamMember.objects.create(user=cls.leader, team=cls.base, access_level="LEADER")
        cls.fn = MinistryFunction.objects.create(name="Bateria", category="INSTRUMENT")
        cls.fn2 = MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        cls.now = timezone.now()
        def event(title, start, end, member=cls.member, status="PENDING", published=True, cancelled=False):
            e = Event.objects.create(team=member.team, title=title, start_at=cls.now+start, end_at=cls.now+end,
                event_type="SERVICE", is_published=published, status="CANCELLED" if cancelled else "SCHEDULED")
            EventAssignment.objects.create(event=e, member=member, function=cls.fn, status=status)
            return e
        cls.recent = event("Encerrado hoje", -timedelta(hours=2), timedelta(), status="CONFIRMED")
        cls.older = event("Escala antiga", -timedelta(days=40), -timedelta(days=40, hours=-2), cls.old_member, "DECLINED")
        cls.live = event("Culto em andamento", -timedelta(hours=1), timedelta(hours=1))
        cls.future = event("Culto futuro", timedelta(days=1), timedelta(days=1, hours=2))
        cls.draft = event("Rascunho privado", -timedelta(days=3), -timedelta(days=3, hours=-2), published=False)
        cls.other_event = event("Escala de outra pessoa", -timedelta(days=3), -timedelta(days=3, hours=-2), cls.other_member)
        cls.cancelled = event("Culto cancelado", -timedelta(days=5), -timedelta(days=5, hours=-2), cancelled=True)
        EventAssignment.objects.create(event=cls.recent, member=cls.member, function=cls.fn2)

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("painel:agenda_list")
        self.clock = patch("painel.agenda_views.timezone.now", return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def history(self, **kwargs):
        return self.client.get(self.url, {"modo": "historico", **kwargs})

    def test_ended_at_boundary_moves_to_history_and_ongoing_stays(self):
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["events"]), [self.live, self.future])
        response = self.history()
        self.assertEqual(list(response.context["events"]), [self.recent, self.cancelled, self.older])
        self.assertContains(response, "Encerrado")
        self.assertContains(response, "Confirmado")
        self.assertContains(response, "Recusado")
        self.assertContains(response, "Cancelado")
        self.assertContains(response, "Base X · Tenor")
        self.assertNotContains(response, self.other_event.title)
        self.assertNotContains(response, self.draft.title)
        self.assertNotContains(response, "Gerenciar eventos")
        self.assertContains(response, 'aria-current="page">Histórico')

    def test_history_filters_by_month_and_own_team_and_rejects_other_team(self):
        response = self.history(equipe=self.vocal.pk)
        self.assertEqual(list(response.context["events"]), [self.older])
        month = timezone.localtime(self.older.start_at).strftime("%Y-%m")
        response = self.history(mes=month)
        self.assertEqual(list(response.context["events"]), [self.older])
        response = self.history(equipe=self.extra.pk)
        self.assertFalse(response.context["events"].exists())
        self.assertTrue(response.context["history_form"].errors)
        self.assertFalse(self.history(mes="invalid").context["events"].exists())

    def test_leader_legacy_management_redirects_and_history_is_personal(self):
        self.assertFalse(self.client.get(self.url, {"modo":"gerenciar"}).context["management"])
        for actor in (self.leader, self.admin):
            self.client.force_login(actor)
            response = self.client.get(self.url, {"modo":"gerenciar"})
            self.assertRedirects(response, reverse("painel:calendar_view") + "?modo=gerenciar", fetch_redirect_response=False)
            day = timezone.localtime(self.future.start_at).date()
            calendar = self.client.get(reverse("painel:calendar_view"), {"modo":"gerenciar", "mes":day.strftime("%Y-%m"), "dia":day.isoformat()})
            self.assertTrue(calendar.context["management"])
            self.assertContains(calendar, "Escalas da minha equipe")
            self.assertNotContains(calendar, "Gerenciar eventos")
            self.assertIn(self.future, calendar.context["selected_events"])
            self.assertFalse(self.history().context["events"].exists())
        self.assertEqual(Event.objects.count(), 7)

    def test_pagination_preserves_filters_and_calendar_remains_historical(self):
        for i in range(21):
            start = self.now - timedelta(hours=3+i)
            event = Event.objects.create(team=self.base, title=f"Histórico {i}",
                start_at=start, end_at=start+timedelta(hours=1), event_type="SERVICE", is_published=True)
            EventAssignment.objects.create(event=event, member=self.member, function=self.fn)
        response = self.history(equipe=self.base.pk)
        self.assertEqual(len(response.context["events"]), 20)
        self.assertEqual(response.context["page_obj"].paginator.count, 23)
        self.assertContains(response, f"modo=historico&amp;equipe={self.base.pk}&amp;page=2")
        self.assertEqual(len(self.history(equipe=self.base.pk, page=2).context["events"]), 3)
        day = timezone.localtime(self.recent.start_at).date()
        calendar = self.client.get(reverse("painel:calendar_view"), {"mes": day.strftime("%Y-%m"), "dia": day.isoformat()})
        self.assertIn(self.recent, calendar.context["selected_events"])
        self.assertContains(calendar, "Histórico")
