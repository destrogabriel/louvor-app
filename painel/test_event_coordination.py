"""Coordination and sharing; run against config.test_settings only."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song
from usuarios.models import MemberContact


class EventCoordinationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        church = Church.objects.create(name="Igreja teste")
        other = Church.objects.create(name="Igreja externa")
        cls.base = Team.objects.create(name="Base X", church=church)
        cls.vocal = Team.objects.create(name="Grupo Vocal", church=church)
        cls.other_team = Team.objects.create(name="Outra base", church=church)
        cls.foreign_team = Team.objects.create(name="Equipe externa", church=other)
        cls.leader = users.create_user(username="coord_leader")
        cls.vocal_leader = users.create_user(username="coord_vocal_leader")
        cls.other_leader = users.create_user(username="coord_other_leader")
        cls.foreign_leader = users.create_user(username="coord_foreign_leader")
        cls.admin = users.create_superuser(username="coord_admin", password="test-only-321!")
        for user, team in ((cls.leader, cls.base), (cls.vocal_leader, cls.vocal),
                           (cls.other_leader, cls.other_team), (cls.foreign_leader, cls.foreign_team)):
            TeamMember.objects.create(user=user, team=team, access_level=TeamMember.AccessLevel.LEADER)
        cls.member = users.create_user(username="private_confirmed", first_name="Ana Confirmada", email="private@example.test")
        pending = users.create_user(username="private_pending", first_name="Bruno Pendente")
        declined = users.create_user(username="private_declined", first_name="Carlos Recusado")
        inactive = users.create_user(username="private_inactive", first_name="Dora Inativa")
        unnamed = users.create_user(username="private_unnamed")
        cls.links = [TeamMember.objects.create(user=user, team=team, is_active=active)
                     for user, team, active in ((cls.member, cls.base, True), (pending, cls.vocal, True),
                                                (declined, cls.base, True), (inactive, cls.base, False),
                                                (unnamed, cls.vocal, True))]
        cls.function = MinistryFunction.objects.create(name="Bateria teste", category=MinistryFunction.Category.INSTRUMENT)
        voice = MinistryFunction.objects.create(name="Tenor teste", category=MinistryFunction.Category.VOCAL)
        for link in cls.links:
            link.functions.add(cls.function, voice)
        start = timezone.now() + timedelta(days=4)
        def event(team, title, published=True, status=Event.Status.SCHEDULED):
            return Event.objects.create(team=team, title=title, event_type=Event.EventType.SERVICE,
                start_at=start, end_at=start+timedelta(hours=2), status=status, is_published=published,
                notes="Observação interna secreta")
        cls.event = event(cls.base, "Culto integrado teste")
        cls.event.additional_teams.add(cls.vocal)
        cls.draft = event(cls.base, "Rascunho", False)
        cls.cancelled = event(cls.base, "Cancelado", status=Event.Status.CANCELLED)
        cls.foreign = event(cls.foreign_team, "Culto externo")
        for link, status in zip(cls.links, (EventAssignment.Status.CONFIRMED, EventAssignment.Status.PENDING,
                                            EventAssignment.Status.DECLINED, EventAssignment.Status.PENDING,
                                            EventAssignment.Status.PENDING)):
            EventAssignment.objects.create(event=cls.event, member=link, function=cls.function,
                                           status=status, notes="Nota particular da escala")
        EventAssignment.objects.create(event=cls.event, member=cls.links[0], function=voice,
                                       status=EventAssignment.Status.PENDING)
        foreign_member = TeamMember.objects.create(user=users.create_user(username="private_external", first_name="Externo indevido"), team=cls.foreign_team)
        EventAssignment.objects.create(event=cls.event, member=foreign_member, function=cls.function)
        song = Song.objects.create(team=cls.vocal, title="Musica compartilhada", original_key="C", notes="Nota privada de música")
        second = Song.objects.create(team=cls.base, title="Outra musica", original_key="D")
        foreign_song = Song.objects.create(team=cls.foreign_team, title="Musica externa indevida")
        EventSong.objects.create(event=cls.event, song=song, position=1, execution_key="G", notes="Nota privada repertório")
        EventSong.objects.create(event=cls.event, song=second, position=2)
        EventSong.objects.create(event=cls.event, song=foreign_song, position=3)

    def url(self, view, event=None):
        return reverse("painel:" + view, args=[(event or self.event).pk])

    def test_counts_are_functions_and_exclude_inactive_and_invalid_links(self):
        self.client.force_login(self.leader)
        r = self.client.get(self.url("event_detail"))
        panel = r.context["coordination"]
        self.assertEqual((panel["total"], panel["confirmed"], panel["pending"], panel["declined"], panel["excluded"], panel["percentage"]), (5, 1, 3, 1, 1, 20))
        self.assertContains(r, "Confirmações da escala")
        self.assertContains(r, self.url("event_share"))
        self.assertNotContains(r, "Externo indevido")

    def test_filters_keep_totals_and_scope(self):
        self.client.force_login(self.leader)
        for key, status, count in (("confirmados", "CONFIRMED", 1), ("pendentes", "PENDING", 3), ("recusados", "DECLINED", 1)):
            r = self.client.get(self.url("event_detail"), {"situacao": key})
            rows = [a for g in r.context["groups"] for a in g["assignments"]]
            self.assertEqual(len(rows), count)
            self.assertTrue(all(a.status == status and a.member.is_active for a in rows))
            self.assertEqual(r.context["coordination"]["total"], 5)
            self.assertContains(r, "Limpar filtro")
        r = self.client.get(self.url("event_detail"), {"situacao": "invalido"})
        self.assertEqual(r.context["coordination"]["selected"], "todos")

    def test_member_and_unrelated_leaders_cannot_export_roster(self):
        for user in (self.member, self.other_leader, self.foreign_leader):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url("event_share")).status_code, 404)
        self.client.force_login(self.member)
        r = self.client.get(self.url("event_detail"), {"situacao": "recusados"})
        self.assertFalse(r.context["coordination"])
        self.assertNotContains(r, "Confirmações da escala")
        self.assertNotContains(r, "Carlos Recusado")
        self.assertNotContains(r, "Compartilhar escala")
        self.client.logout()
        self.assertEqual(self.client.get(self.url("event_share")).status_code, 302)

    def test_share_only_published_scheduled_events(self):
        self.client.force_login(self.leader)
        for event in (self.draft, self.cancelled, self.foreign):
            self.assertEqual(self.client.get(self.url("event_share", event)).status_code, 404)
        self.assertFalse(self.client.get(self.url("event_detail", self.draft)).context["coordination"])
        self.assertEqual(self.client.post(self.url("event_share")).status_code, 405)

    def test_share_works_for_primary_additional_leaders_and_admin(self):
        for user in (self.leader, self.vocal_leader, self.admin):
            self.client.force_login(user)
            r = self.client.get(self.url("event_share"))
            self.assertEqual(r.status_code, 200)
            self.assertIn("no-store", r["Cache-Control"])
            self.assertEqual(r["Referrer-Policy"], "no-referrer")
            message = r.context["share_message"]
            self.assertIn("Base X", message)
            self.assertIn("Grupo Vocal", message)
            self.assertIn("Ana Confirmada", message)
            self.assertIn("Bruno Pendente", message)
            self.assertIn("Integrante", message)
            self.assertIn("1. Musica compartilhada — Tom: G", message)
            self.assertIn("2. Outra musica — Tom: D", message)
            self.assertIn(self.url("event_detail"), message)
            self.assertEqual(parse_qs(urlsplit(r.context["whatsapp_url"]).query)["text"], [message])
            for private in ("private_", "private@example.test", "Carlos Recusado", "Dora Inativa", "Externo indevido", "Musica externa indevida", "Observação interna secreta", "Nota particular", "Nota privada"):
                self.assertNotIn(private, message)

    def test_long_message_keeps_full_preview_without_oversized_link(self):
        for position in range(4, 35):
            song = Song.objects.create(team=self.base, title=f"Faixa {position} " + "é" * 180)
            EventSong.objects.create(event=self.event, song=song, position=position)
        self.client.force_login(self.leader)
        r = self.client.get(self.url("event_share"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["whatsapp_url"], "")
        self.assertIn("Faixa 34", r.context["share_message"])
        self.assertContains(r, "Copiar mensagem")

    def test_empty_published_event_has_zero_and_share_preview(self):
        self.draft.is_published = True
        self.draft.save(update_fields=["is_published"])
        self.client.force_login(self.leader)
        r = self.client.get(self.url("event_detail", self.draft))
        self.assertEqual(r.context["coordination"]["total"], 0)
        self.assertContains(r, "Nenhuma função ativa escalada ainda.")
        message = self.client.get(self.url("event_share", self.draft)).context["share_message"]
        self.assertIn("Escala em preparação.", message)
        self.assertIn("Repertório em preparação.", message)


    def test_individual_whatsapp_respects_team_scope_and_deduplicates_people(self):
        for i, link in enumerate(self.links, 1):
            MemberContact.objects.create(user=link.user, whatsapp_number=f"552190000000{i}")
        MemberContact.objects.create(user=get_user_model().objects.get(username="private_external"), whatsapp_number="5521900000006")
        for actor, expected in ((self.leader, {"5521900000001"}),
                                (self.vocal_leader, {"5521900000002", "5521900000005"}),
                                (self.admin, {"5521900000001", "5521900000002", "5521900000005"})):
            self.client.force_login(actor)
            r = self.client.get(self.url("event_share"))
            rows = r.context["direct"]["rows"]
            numbers = [urlsplit(row["url"]).path.lstrip("/") for row in rows]
            self.assertEqual(set(numbers), expected)
            self.assertEqual(len(numbers), len(expected))
            self.assertNotContains(r, "5521900000003")
            self.assertNotContains(r, "5521900000004")
            self.assertNotContains(r, "5521900000006")
            self.assertNotIn("552190000000", r.context["share_message"])
            for row in rows:
                self.assertEqual(urlsplit(row["url"]).netloc, "wa.me")
                self.assertEqual(parse_qs(urlsplit(row["url"]).query)["text"], [row["message"]])
                self.assertIn(self.url("event_detail"), row["message"])
                self.assertNotIn("Nota particular", row["message"])
            if actor == self.leader:
                self.assertNotContains(r, "5521900000002")
                self.assertEqual(len(rows[0]["roles"]), 2)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url("event_share")).status_code, 404)

    def test_pending_filter_and_confirmed_message(self):
        MemberContact.objects.create(user=self.member, whatsapp_number="5521900000001")
        self.client.force_login(self.leader)
        r = self.client.get(self.url("event_share"), {"destinatarios": "pendentes"})
        self.assertEqual(r.context["direct"]["pending"], 1)
        self.assertIn("confirme", r.context["direct"]["rows"][0]["message"])
        EventAssignment.objects.filter(event=self.event, member=self.links[0]).update(status=EventAssignment.Status.CONFIRMED)
        r = self.client.get(self.url("event_share"), {"destinatarios": "pendentes"})
        self.assertEqual(r.context["direct"]["rows"], [])
        r = self.client.get(self.url("event_share"), {"destinatarios": "invalido"})
        self.assertEqual(r.context["direct"]["selected"], "todos")
        self.assertIn("Sua participação está confirmada", r.context["direct"]["rows"][0]["message"])

    def test_missing_or_invalid_contact_never_creates_a_link(self):
        self.client.force_login(self.leader)
        r = self.client.get(self.url("event_share"))
        self.assertEqual(r.context["direct"]["available"], 0)
        self.assertContains(r, "WhatsApp não disponível")
        MemberContact.objects.create(user=self.member, whatsapp_number="bad/number")
        r = self.client.get(self.url("event_share"))
        self.assertEqual(r.context["direct"]["rows"][0]["url"], "")
        self.assertNotContains(r, "bad/number")
