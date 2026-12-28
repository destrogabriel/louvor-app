"""Authorization and counting regressions for the read-only ministry reports."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song


class MinistryReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.church = Church.objects.create(name="Igreja relatórios A")
        cls.foreign_church = Church.objects.create(name="Igreja relatórios B")
        cls.base = Team.objects.create(name="Instrumental relatório", church=cls.church)
        cls.vocal = Team.objects.create(name="Vocal relatório", church=cls.church)
        cls.other = Team.objects.create(name="Outra equipe relatório", church=cls.church)
        cls.foreign_team = Team.objects.create(name="Externa relatório", church=cls.foreign_church)
        cls.leader = users.create_user(username="report_leader", first_name="Líder relatório")
        cls.vocal_leader = users.create_user(username="report_vocal_leader", first_name="Líder vocal")
        cls.admin = users.create_superuser(username="report_admin", password="test-only-password")
        for user, team in ((cls.leader, cls.base), (cls.vocal_leader, cls.vocal)):
            TeamMember.objects.create(user=user, team=team, access_level=TeamMember.AccessLevel.LEADER)
        cls.instrument = MinistryFunction.objects.create(name="Bateria relatório", category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name="Tenor relatório", category=MinistryFunction.Category.VOCAL)

        def link(username, name, team, user=None, active=True):
            user = user or users.create_user(username=username, first_name=name)
            item = TeamMember.objects.create(user=user, team=team, is_active=active)
            item.functions.add(cls.instrument, cls.voice)
            return item

        cls.ana = link("report_ana", "Ana relatório", cls.base)
        cls.ana_vocal = link("unused", "", cls.vocal, user=cls.ana.user)
        cls.zero = link("report_zero", "Sem escala relatório", cls.base)
        cls.inactive = link("report_inactive", "Histórico inativo relatório", cls.base, active=False)
        cls.vocal_member = link("report_vocal", "Pessoa vocal relatório", cls.vocal)
        cls.unmanaged = link("report_unmanaged", "Pessoa de outra equipe", cls.other)
        cls.foreign = link("report_foreign", "Pessoa de igreja externa", cls.foreign_team)
        now = timezone.now()
        cls.today = timezone.localdate()
        def event(team, title, days, published=True, status=Event.Status.SCHEDULED):
            start = now + timedelta(days=days)
            return Event.objects.create(team=team, title=title, event_type=Event.EventType.SERVICE,
                start_at=start, end_at=start + timedelta(hours=1), is_published=published, status=status)
        cls.old = event(cls.base, "Culto encerrado relatório", -4)
        cls.old.additional_teams.add(cls.vocal)
        cls.second = event(cls.base, "Segundo culto relatório", -10)
        cls.draft = event(cls.base, "Rascunho privado relatório", -5, False)
        cls.cancelled = event(cls.base, "Cancelado relatório", -6, True, Event.Status.CANCELLED)
        cls.future = event(cls.base, "Futuro relatório", 3)
        cls.outside = event(cls.base, "Fora do período relatório", -60)
        cls.other_event = event(cls.other, "Evento não gerenciado", -4)
        cls.foreign_event = event(cls.foreign_team, "Evento igreja externa", -4)

        def assignment(event, member, function=cls.instrument, status=EventAssignment.Status.CONFIRMED):
            return EventAssignment.objects.create(event=event, member=member, function=function, status=status)
        assignment(cls.old, cls.ana)
        assignment(cls.second, cls.ana, cls.voice, EventAssignment.Status.PENDING)
        assignment(cls.old, cls.ana_vocal, cls.voice)
        assignment(cls.old, cls.vocal_member, cls.voice)
        assignment(cls.second, cls.ana, status=EventAssignment.Status.DECLINED)
        assignment(cls.second, cls.inactive)
        # Legacy invalid assignment links must never leak into the reports.
        assignment(cls.old, cls.unmanaged)
        assignment(cls.old, cls.foreign)
        for evt in (cls.draft, cls.cancelled, cls.future, cls.outside):
            assignment(evt, cls.ana)
        assignment(cls.other_event, cls.unmanaged)
        assignment(cls.foreign_event, cls.foreign)
        cls.song = Song.objects.create(team=cls.vocal, title="Música compartilhada relatório", artist="Artista teste")
        cls.archived = Song.objects.create(team=cls.base, title="Música arquivada relatório", is_active=False)
        cls.foreign_song = Song.objects.create(team=cls.foreign_team, title="Música externa relatório")
        EventSong.objects.create(event=cls.old, song=cls.song, position=1)
        EventSong.objects.create(event=cls.second, song=cls.song, position=1)
        EventSong.objects.create(event=cls.old, song=cls.archived, position=2)
        EventSong.objects.create(event=cls.old, song=cls.foreign_song, position=3)
        EventSong.objects.create(event=cls.foreign_event, song=cls.foreign_song, position=1)
        EventSong.objects.create(event=cls.draft, song=cls.song, position=1)
        EventSong.objects.create(event=cls.cancelled, song=cls.song, position=1)
        EventSong.objects.create(event=cls.future, song=cls.song, position=1)
        EventSong.objects.create(event=cls.outside, song=cls.song, position=1)

    def get(self, **params):
        return self.client.get(reverse("painel:ministry_reports"), params)

    def test_login_required_and_common_member_denied(self):
        self.assertEqual(self.get().status_code, 302)
        self.client.force_login(self.ana.user)
        self.assertEqual(self.get().status_code, 403)
        dashboard = self.client.get(reverse("painel:dashboard"))
        self.assertNotContains(dashboard, 'href="' + reverse("painel:ministry_reports") + '"')

    def test_active_leaders_cannot_open_reports_even_for_their_own_team(self):
        url = reverse("painel:ministry_reports")
        self.leader.is_staff = True
        self.leader.save(update_fields=["is_staff"])
        for user, team in ((self.leader, self.base), (self.vocal_leader, self.vocal)):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(reverse("painel:dashboard")), f'href="{url}"')
            self.assertEqual(self.get().status_code, 403)
            self.assertEqual(self.client.head(url).status_code, 403)
            for tab in ("resumo", "historico", "integrantes", "musicas"):
                with self.subTest(user=user, tab=tab):
                    self.assertEqual(self.get(equipe=team.pk, aba=tab).status_code, 403)

    def test_admin_menu_and_default_period_summary(self):
        self.client.force_login(self.admin)
        r = self.get(equipe=self.base.pk)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'href="' + reverse("painel:ministry_reports") + '"')
        self.assertEqual(r.context["period_start"], self.today - timedelta(days=29))
        self.assertEqual(r.context["counts"], {"events": 2, "people": 2, "total": 4,
            "confirmed": 2, "pending": 1, "declined": 1, "rate": 50, "decline_rate": 25})
        self.assertContains(r, "Outra equipe relatório")
        self.assertContains(r, "Externa relatório")
        functions = {x["function_id"]: x for x in r.context["functions"]}
        self.assertEqual(functions[self.instrument.pk]["total"], 3)
        self.assertEqual(functions[self.voice.pk]["pending"], 1)

    def test_inactive_team_and_invalid_filter_rejected(self):
        self.client.force_login(self.admin)
        Team.objects.filter(pk=self.other.pk).update(is_active=False)
        Church.objects.filter(pk=self.foreign_church.pk).update(is_active=False)
        for team in (self.other.pk, self.foreign_team.pk, "99999999999999999999999", "invalid"):
            r = self.get(equipe=team)
            self.assertEqual(r.status_code, 400)
            self.assertFalse(r.context["has_results"])
            self.assertNotContains(r, "Resumo do período", status_code=400)

    def test_members_are_deduplicated_and_historical_links_preserved(self):
        self.client.force_login(self.admin)
        r = self.get(aba="integrantes", equipe=self.base.pk)
        rows = {row["user_id"]: row for row in r.context["member_rows"]}
        self.assertEqual(rows[self.ana.user_id]["events"], 2)
        self.assertEqual(rows[self.ana.user_id]["total"], 3)
        self.assertEqual(rows[self.ana.user_id]["declined"], 1)
        self.assertEqual(rows[self.zero.user_id]["events"], 0)
        self.assertFalse(rows[self.inactive.user_id]["active"])
        self.assertEqual(rows[self.inactive.user_id]["events"], 1)
        self.assertNotIn(self.vocal_member.user_id, rows)
        self.assertNotIn(self.unmanaged.user_id, rows)
        self.assertNotIn(self.foreign.user_id, rows)
        self.assertNotContains(r, self.ana.user.username)

    def test_admin_counts_person_once_across_teams(self):
        self.client.force_login(self.admin)
        r = self.get(aba="integrantes")
        rows = {row["user_id"]: row for row in r.context["member_rows"]}
        self.assertEqual(rows[self.ana.user_id]["events"], 2)
        self.assertEqual(rows[self.ana.user_id]["total"], 4)
        self.assertEqual(rows[self.ana.user_id]["confirmed"], 2)
        self.assertIn(self.foreign.user_id, rows)
        self.assertEqual(r.context["counts"]["events"], 4)
        self.assertEqual(r.context["counts"]["total"], 8)

    def test_admin_secondary_team_filter_gets_only_its_assignments(self):
        self.client.force_login(self.admin)
        r = self.get(aba="historico", equipe=self.vocal.pk)
        self.assertEqual(r.context["counts"]["events"], 1)
        self.assertEqual(r.context["counts"]["total"], 2)
        self.assertEqual(r.context["event_rows"][0]["stats"]["total"], 2)
        self.assertEqual(r.context["event_rows"][0]["event"].pk, self.old.pk)

    def test_history_excludes_future_cancelled_draft_outside_and_other_teams(self):
        self.client.force_login(self.admin)
        r = self.get(aba="historico", equipe=self.base.pk)
        rows = r.context["event_rows"]
        self.assertEqual([row["event"].pk for row in rows], [self.old.pk, self.second.pk])
        self.assertEqual(rows[0]["stats"]["total"], 1)
        self.assertEqual(rows[1]["stats"]["total"], 3)
        self.assertContains(r, reverse("painel:event_detail", args=[self.old.pk]))
        for event in (self.draft, self.cancelled, self.future, self.outside, self.other_event, self.foreign_event):
            self.assertNotContains(r, event.title)

    def test_shared_repertoire_counts_distinct_events_and_archived_songs(self):
        self.client.force_login(self.admin)
        r = self.get(aba="musicas", equipe=self.base.pk)
        rows = list(r.context["song_rows"])
        self.assertEqual([(row["song_id"], row["uses"]) for row in rows], [(self.song.pk, 2), (self.archived.pk, 1)])
        self.assertNotContains(r, self.foreign_song.title)
        self.assertEqual(list(self.get(aba="musicas", equipe=self.vocal.pk).context["song_rows"])[0]["uses"], 1)

    def test_dates_and_sort_validation(self):
        self.client.force_login(self.admin)
        for params in ({"inicio": "2020-01-01"}, {"inicio": "invalid"},
            {"inicio": self.today.isoformat(), "fim": (self.today-timedelta(days=1)).isoformat()},
            {"fim": (self.today+timedelta(days=1)).isoformat()}, {"ordem": "invalid"}):
            self.assertEqual(self.get(**params).status_code, 400)
        day = timezone.localtime(self.old.start_at).date().isoformat()
        r = self.get(inicio=day, fim=day, aba="historico")
        self.assertEqual(r.context["counts"]["events"], 3)
        r = self.get(inicio=day, fim=day, aba="historico", equipe=self.base.pk)
        self.assertEqual(r.context["counts"]["events"], 1)
        self.assertEqual(r.context["event_rows"][0]["event"].pk, self.old.pk)

    def test_sort_zero_first_and_preserve_filters_in_tabs(self):
        self.client.force_login(self.admin)
        r = self.get(aba="integrantes", ordem="menos", equipe=self.base.pk)
        self.assertEqual(r.context["member_rows"][0]["events"], 0)
        for tab in r.context["tabs"]:
            self.assertIn(f"equipe={self.base.pk}", tab["query"])
            self.assertIn("ordem=menos", tab["query"])
        self.assertIn("aba=integrantes", r.context["pagination_query"])

    def test_empty_period_has_zero_summary_and_no_division_error(self):
        self.client.force_login(self.admin)
        r = self.get(inicio=self.today.isoformat(), fim=self.today.isoformat())
        self.assertEqual(r.context["counts"]["total"], 0)
        self.assertEqual(r.context["counts"]["rate"], 0)
        self.assertContains(r, "Nenhuma escalação registrada")

    def test_read_only_and_no_cache(self):
        self.client.force_login(self.admin)
        url = reverse("painel:ministry_reports")
        self.assertEqual(self.client.post(url, {}).status_code, 405)
        r = self.get()
        self.assertIn("no-store", r.headers["Cache-Control"])

    def test_admin_filter_restricts_all_counts_to_selected_team(self):
        self.client.force_login(self.admin)
        r = self.get(equipe=self.vocal.pk, aba="integrantes")
        self.assertEqual(r.context["counts"]["events"], 1)
        self.assertEqual(r.context["counts"]["total"], 2)
        self.assertNotContains(r, self.inactive.user.first_name)
        self.assertNotContains(r, self.foreign.user.first_name)

    def test_ongoing_events_do_not_appear_in_history(self):
        now = timezone.now()
        Event.objects.create(team=self.base, title="Ainda em andamento",
            event_type=Event.EventType.SERVICE, start_at=now-timedelta(minutes=10),
            end_at=now+timedelta(hours=1), is_published=True)
        self.client.force_login(self.admin)
        r = self.get(aba="historico", equipe=self.base.pk)
        self.assertEqual(r.context["counts"]["events"], 2)
        self.assertNotContains(r, "Ainda em andamento")

    def test_leader_loses_report_access_after_membership_inactivated(self):
        TeamMember.objects.filter(user=self.leader, team=self.base).update(is_active=False)
        self.client.force_login(self.leader)
        self.assertEqual(self.get().status_code, 403)

    def test_history_pagination_preserves_scope_and_filters(self):
        start = timezone.now() - timedelta(days=2)
        Event.objects.bulk_create([Event(team=self.base, title=f"Evento adicional {i}",
            event_type=Event.EventType.SERVICE, start_at=start, end_at=start+timedelta(hours=1),
            is_published=True) for i in range(16)])
        self.client.force_login(self.admin)
        r = self.get(aba="historico", equipe=self.base.pk, page=2)
        self.assertEqual(r.context["page_obj"].paginator.count, 18)
        self.assertEqual(r.context["page_obj"].number, 2)
        self.assertEqual(len(r.context["event_rows"]), 3)
        self.assertIn(f"equipe={self.base.pk}", r.context["pagination_query"])
        self.assertIn("aba=historico", r.context["pagination_query"])
