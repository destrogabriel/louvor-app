"""Member experience: run only with config.test_settings."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song


class MemberExperienceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="member_experience")
        cls.leader = users.create_user(username="leader_experience")
        cls.unlinked = users.create_user(username="unlinked_experience")
        cls.inactive = users.create_user(username="inactive_experience")
        cls.other = users.create_user(username="private_roster_member", first_name="Bruno", last_name="Vocal", email="bruno@example.test")
        cls.admin = users.create_superuser(username="admin_experience", password="Test-only-873!")
        church = Church.objects.create(name="Igreja de teste")
        other_church = Church.objects.create(name="Igreja privada")
        cls.team = Team.objects.create(church=church, name="Base X")
        cls.vocal = Team.objects.create(church=church, name="Louvor")
        cls.other_team = Team.objects.create(church=other_church, name="Outra equipe")
        cls.link = TeamMember.objects.create(user=cls.member, team=cls.team)
        TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.inactive, team=cls.team, is_active=False)
        cls.vocal_link = TeamMember.objects.create(user=cls.other, team=cls.vocal)
        fn = MinistryFunction.objects.create(name="Tenor teste", category=MinistryFunction.Category.VOCAL)
        cls.vocal_link.functions.add(fn)
        # Use an afternoon local time, safely within the selected day.
        cls.day = timezone.localdate() + timedelta(days=5)
        start = timezone.now() + timedelta(days=5)
        start = timezone.localtime(start).replace(hour=14, minute=0, second=0, microsecond=0)
        cls.query = {"mes": cls.day.strftime("%Y-%m"), "dia": cls.day.isoformat()}
        def event(team, title, published=True, status=Event.Status.SCHEDULED):
            return Event.objects.create(team=team, title=title, event_type=Event.EventType.SERVICE,
                start_at=start, end_at=start + timedelta(hours=2), is_published=published, status=status)
        cls.event = event(cls.vocal, "Culto sem escala pessoal")
        cls.own_event = event(cls.team, "Culto Base X")
        cls.draft = event(cls.vocal, "Rascunho privado", False)
        cls.cancelled = event(cls.vocal, "Culto cancelado", status=Event.Status.CANCELLED)
        cls.foreign = event(cls.other_team, "Culto outra igreja")
        cls.event.notes = "Observacao interna reservada"
        cls.event.save(update_fields=["notes"])
        EventAssignment.objects.create(event=cls.event, member=cls.vocal_link, function=fn)
        cls.song = Song.objects.create(team=cls.vocal, title="Musica vocal compartilhada")
        cls.archived = Song.objects.create(team=cls.vocal, title="Musica arquivada", is_active=False)
        cls.private_song = Song.objects.create(team=cls.other_team, title="Musica privada")
        cls.item = EventSong.objects.create(event=cls.event, song=cls.song, position=1)

    def url(self, name, *args):
        return reverse("painel:" + name, args=args)

    def test_member_menu_hides_management_and_leader_menu_keeps_it(self):
        for user, visible in ((self.member, False), (self.unlinked, False), (self.inactive, False), (self.leader, True), (self.admin, True)):
            self.client.force_login(user)
            response = self.client.get(self.url("dashboard"))
            if visible:
                self.assertContains(response, 'class="side-heading">' + ('ADMINISTRAÇÃO' if user.is_superuser else 'GESTÃO MINISTERIAL'))
                self.assertContains(response, f'href="{self.url("member_list")}"')
            else:
                self.assertNotContains(response, 'class="side-heading">GESTÃO MINISTERIAL')
                self.assertNotContains(response, 'class="side-heading">ADMINISTRAÇÃO')
                self.assertNotContains(response, f'href="{self.url("member_list")}"')
                self.assertNotContains(response, f'href="{self.url("team_list")}"')

    def test_calendar_general_but_agenda_personal(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("calendar_view"), self.query)
        self.assertEqual({e.pk for e in response.context["selected_events"]}, {self.event.pk, self.own_event.pk})
        self.assertFalse(self.client.get(self.url("agenda_list")).context["events"].exists())
        response = self.client.get(self.url("calendar_view"), dict(self.query, modo="gerenciar"))
        self.assertFalse(response.context["management"])
        self.assertEqual({e.pk for e in response.context["selected_events"]}, {self.event.pk, self.own_event.pk})

    def test_calendar_management_still_team_scoped(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.url("calendar_view"), dict(self.query, modo="gerenciar"))
        self.assertTrue(response.context["management"])
        self.assertEqual([e.pk for e in response.context["selected_events"]], [self.own_event.pk])

    def test_other_team_published_event_details_and_repertoire_are_read_only(self):
        self.client.force_login(self.member)
        url = self.url("event_detail", self.event.pk)
        response = self.client.get(url)
        self.assertContains(response, self.event.title)
        self.assertTrue(response.context["can_view_scale"])
        self.assertFalse(response.context["management_view"])
        self.assertContains(response, "Bruno Vocal")
        self.assertContains(response, "louvor-role-icon--voice")
        self.assertContains(response, self.song.title)
        self.assertNotContains(response, "Programação publicada")
        self.assertNotContains(response, "Adicionar integrante")
        self.assertNotContains(response, "Coordenação:")
        self.assertNotContains(response, self.other.email)
        self.assertNotContains(response, "assignment-status")
        self.assertNotContains(response, self.other.username)
        self.assertNotContains(response, self.event.notes)
        self.assertEqual(self.client.post(url).status_code, 404)
        response = self.client.get(self.url("repertoire", self.event.pk))
        self.assertContains(response, self.song.title)
        self.assertFalse(response.context["can_manage"])
        self.assertTrue(response.context["can_view_scale"])
        self.assertEqual(self.client.post(self.url("repertoire_remove", self.event.pk, self.item.pk)).status_code, 404)
        self.assertTrue(EventSong.objects.filter(pk=self.item.pk).exists())
        for event in (self.draft, self.foreign, self.cancelled):
            self.assertEqual(self.client.get(self.url("event_detail", event.pk)).status_code, 404)
            self.assertEqual(self.client.get(self.url("repertoire", event.pk)).status_code, 404)

    def test_member_can_read_active_library_and_not_edit(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("song_list"))
        self.assertContains(response, self.song.title)
        self.assertNotContains(response, self.archived.title)
        self.assertNotContains(response, self.private_song.title)
        self.assertNotContains(response, "+ Adicionar ao repertório")
        self.assertEqual(self.client.get(self.url("song_edit", self.song.pk)).status_code, 403)

    def test_member_can_register_availability(self):
        self.client.force_login(self.member)
        url = self.url("availability_list")
        response = self.client.get(url)
        self.assertTrue(response.context["has_membership"])
        self.assertContains(response, "Registrar indisponibilidade")
        response = self.client.post(url, {"member": self.link.pk, "start_date": self.day.isoformat(), "end_date": self.day.isoformat()})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Unavailability.objects.filter(member=self.link, start_date=self.day).exists())

    def test_accounts_without_active_membership_do_not_receive_church_data(self):
        for user in (self.unlinked, self.inactive):
            self.client.force_login(user)
            response = self.client.get(self.url("availability_list"))
            self.assertFalse(response.context["has_membership"])
            self.assertContains(response, "Sua conta ainda não está vinculada")
            self.assertFalse(self.client.get(self.url("calendar_view"), self.query).context["selected_events"])
            self.assertNotContains(self.client.get(self.url("song_list")), self.song.title)
            self.assertEqual(self.client.get(self.url("event_detail", self.event.pk)).status_code, 404)
            self.assertContains(self.client.get(self.url("dashboard")), "Você ainda não está vinculado")

    def test_read_only_roster_hides_declines_and_invalid_church_links(self):
        from usuarios.models import MemberProfilePhoto
        fn = MinistryFunction.objects.create(name="Bateria leitura", category=MinistryFunction.Category.INSTRUMENT)
        declined = get_user_model().objects.create_user(username="declined_hidden", first_name="Pessoa recusada")
        declined_link = TeamMember.objects.create(user=declined, team=self.vocal)
        declined_link.functions.add(fn)
        EventAssignment.objects.create(event=self.event, member=declined_link, function=fn, status=EventAssignment.Status.DECLINED)
        foreign = get_user_model().objects.create_user(username="foreign_hidden", first_name="Pessoa de outra igreja")
        foreign_link = TeamMember.objects.create(user=foreign, team=self.other_team)
        foreign_link.functions.add(fn)
        # Legacy invalid write; model full_clean is intentionally bypassed here.
        EventAssignment.objects.create(event=self.event, member=foreign_link, function=fn)
        EventSong.objects.create(event=self.event, song=self.private_song, position=2)
        MemberProfilePhoto.objects.create(user=self.other, image=b"fake-photo-for-presence-test")
        self.client.force_login(self.member)
        response = self.client.get(self.url("event_detail", self.event.pk))
        self.assertContains(response, "Bruno Vocal")
        self.assertContains(response, self.url("member_profile_photo", self.other.pk))
        self.assertNotContains(response, "Pessoa recusada")
        self.assertNotContains(response, "Pessoa de outra igreja")
        self.assertNotContains(response, self.private_song.title)
        self.assertIn("no-store", response["Cache-Control"])

    def test_empty_event_has_clear_preparation_message(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("event_detail", self.own_event.pk))
        self.assertContains(response, "Escala em preparação.")
        self.assertContains(response, "Repertório em preparação.")
        self.assertFalse(response.context["management_view"])

    def test_manager_keeps_edit_controls_only_on_managed_event(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.url("event_detail", self.own_event.pk))
        self.assertTrue(response.context["management_view"])
        self.assertContains(response, "Adicionar integrante")
        self.assertContains(response, "Editar evento")
        response = self.client.get(self.url("event_detail", self.event.pk))
        self.assertFalse(response.context["management_view"])
        self.assertNotContains(response, "Adicionar integrante")
        self.assertEqual(self.client.post(self.url("event_detail", self.event.pk)).status_code, 404)

    def test_role_icons_respect_category_and_normalized_names(self):
        from types import SimpleNamespace
        from painel.event_presentation import role_icon
        for name, category, expected in (
            ("Bateria", "INSTRUMENT", "drums"), ("Violão", "INSTRUMENT", "acoustic"),
            ("Contra Baixo", "INSTRUMENT", "bass"), ("Guitarra", "INSTRUMENT", "electric"),
            ("Órgão", "INSTRUMENT", "keys"), ("Tenor", "VOCAL", "voice"),
            ("Ministro", "MINISTRY", "minister"), ("Som", "TECHNICAL", "technical"),
            ("Flauta", "INSTRUMENT", "instrument"), ("Apoio", "OTHER", "other"),
        ):
            self.assertEqual(role_icon(SimpleNamespace(name=name, category=category)), expected)

    def test_calendar_is_the_default_navigation_entry(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("dashboard"))
        self.assertContains(response, f'href="{self.url("calendar_view")}"')
        response = self.client.get(self.url("calendar_view"), self.query)
        self.assertContains(response, "Meus compromissos")
        self.assertNotContains(response, "Gerenciar eventos")
        self.assertContains(response, 'aria-current="page">Calendário')

    def test_profile_no_longer_shows_skills_disclaimer(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("member_public_profile", self.other.pk))
        self.assertContains(response, "Bruno Vocal")
        self.assertNotContains(response, "Habilidades informadas pelo próprio integrante")

    def test_team_specific_assignment_form_is_scoped(self):
        self.own_event.additional_teams.add(self.vocal)
        self.client.force_login(self.leader)
        url = self.url("event_detail", self.own_event.pk)
        response = self.client.get(url, {"equipe": self.team.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_assignment_team"], self.team)
        self.assertTrue(all(m.team_id == self.team.pk for m in response.context["form"].fields["member"].queryset))
        self.assertEqual(self.client.get(url, {"equipe": self.vocal.pk}).status_code, 404)
        self.assertEqual(self.client.get(url, {"equipe": self.other_team.pk}).status_code, 404)
        self.assertEqual(self.client.post(f"{url}?equipe={self.vocal.pk}").status_code, 404)

    def test_repertoire_search_only_offers_eligible_library_songs(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.vocal, title="Busca alvo", artist="Artista teste", original_key="D")
        Song.objects.create(team=self.other_team, title="Busca alvo outra igreja")
        Song.objects.create(team=self.team, title="Busca alvo arquivada", is_active=False)
        url = self.url("repertoire", self.own_event.pk)
        response = self.client.get(url, {"q": "Artista teste"})
        self.assertEqual(list(response.context["form"].fields["song"].queryset), [song])
        response = self.client.get(url, {"q": "Busca alvo"})
        self.assertEqual(list(response.context["form"].fields["song"].queryset), [song])
        response = self.client.post(url, {"song": song.pk, "execution_key": "", "notes": ""})
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.assertEqual(EventSong.objects.get(event=self.own_event, song=song).execution_key, "D")
        self.assertFalse(self.client.get(url, {"q": "Busca alvo"}).context["available_songs"])

    def test_new_song_returns_to_authorized_event_without_auto_linking(self):
        self.client.force_login(self.leader)
        create_url = self.url("song_create", self.team.pk)
        repertoire_url = self.url("repertoire", self.own_event.pk)
        response = self.client.get(create_url, {"evento": self.own_event.pk})
        self.assertEqual(response.context["return_event"], self.own_event)
        self.assertContains(response, repertoire_url)
        response = self.client.post(f"{create_url}?evento={self.own_event.pk}", {"title": "Nova musica", "artist": "", "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(repertoire_url + "?q="))
        song = Song.objects.get(title="Nova musica", team=self.team)
        self.assertFalse(EventSong.objects.filter(event=self.own_event, song=song).exists())
        self.assertEqual(self.client.get(create_url, {"evento": self.foreign.pk}).status_code, 404)
        self.assertEqual(self.client.get(create_url, {"evento": self.event.pk}).status_code, 404)

    def test_event_hub_read_only_does_not_show_management_actions(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("event_detail", self.event.pk))
        self.assertContains(response, 'aria-label="Seções do evento"')
        self.assertNotContains(response, "Editar evento")
        self.assertNotContains(response, "Publicar programação")
        response = self.client.get(self.url("repertoire", self.event.pk))
        self.assertNotContains(response, "Adicionar música")
        self.assertNotContains(response, "Cadastrar nova música")
        self.assertNotContains(response, "Mais opções</summary>")

    def test_assignment_form_only_inside_selected_team_card(self):
        self.own_event.additional_teams.add(self.vocal)
        self.client.force_login(self.admin)
        url = self.url("event_detail", self.own_event.pk)
        response = self.client.get(url)
        self.assertNotContains(response, 'id="louvor-assignment-form"')
        self.assertContains(response, "Adicionar integrante", count=2)
        response = self.client.get(url, {"equipe": self.vocal.pk})
        self.assertContains(response, 'id="louvor-assignment-form"', count=1)
        self.assertEqual(response.context["form_group_id"], self.vocal.pk)
        groups = response.context["groups"]
        self.assertEqual([g["team"].pk for g in groups if g["show_add_form"]], [self.vocal.pk])
        self.assertTrue(all(m.team_id == self.vocal.pk for m in response.context["form"].fields["member"].queryset))
        response = self.client.post(f"{url}?equipe={self.vocal.pk}", {"member": self.link.pk, "function": "", "notes": ""})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="louvor-assignment-form"', count=1)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(response.context["form_group_id"], self.vocal.pk)
        self.assertFalse(EventAssignment.objects.filter(event=self.own_event, member=self.link).exists())

    def test_assignment_form_legacy_invalid_post_keeps_errors_visible(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.url("event_detail", self.own_event.pk), {})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertContains(response, 'id="louvor-assignment-form"', count=1)
        self.assertEqual(response.context["form_group_id"], self.team.pk)

    def test_more_options_uses_shared_dropdown_in_both_tabs(self):
        self.client.force_login(self.leader)
        for view in ("event_detail", "repertoire"):
            response = self.client.get(self.url(view, self.own_event.pk))
            self.assertContains(response, 'class="louvor-hub-more-menu"', count=1)

    def test_calendar_filters_show_only_authorized_drafts(self):
        own_draft = Event.objects.create(team=self.team, title="Rascunho autorizado", event_type=Event.EventType.SERVICE,
            start_at=self.own_event.start_at, end_at=self.own_event.end_at)
        url = self.url("calendar_view")
        self.client.force_login(self.leader)
        page = self.client.get(url, self.query)
        self.assertSetEqual(set(page.context["selected_events"]), {self.event, self.own_event, own_draft})
        self.assertContains(page, "Todos os eventos")
        self.assertContains(page, "Escalas da minha equipe")
        self.assertNotContains(page, "Gerenciar eventos")
        self.assertContains(page, 'aria-current="page">Calendário')
        managed = self.client.get(url, dict(self.query, modo="gerenciar"))
        self.assertSetEqual(set(managed.context["selected_events"]), {self.own_event, own_draft})
        drafts = self.client.get(url, dict(self.query, modo="rascunhos"))
        self.assertEqual(drafts.context["selected_events"], [own_draft])
        self.assertContains(drafts, "modo=rascunhos")
        self.assertContains(drafts, 'aria-current="page">Calendário')
        self.client.force_login(self.member)
        for mode in ("gerenciar", "rascunhos"):
            page = self.client.get(url, dict(self.query, modo=mode))
            self.assertSetEqual(set(page.context["selected_events"]), {self.event, self.own_event})
            self.assertNotContains(page, "Filtrar eventos")
            self.assertNotContains(page, own_draft.title)

    def test_calendar_team_scale_requires_a_real_assignment_and_filters_the_grid(self):
        self.client.force_login(self.leader)
        url = self.url("calendar_view")
        query = dict(self.query, modo="escalas")
        # Just including the base as an additional team does not create its scale.
        self.event.additional_teams.add(self.team)
        self.assertFalse(self.client.get(url, query).context["selected_events"])
        fn = MinistryFunction.objects.create(name="Baixo teste", category="INSTRUMENT")
        self.link.functions.add(fn)
        assignment = EventAssignment.objects.create(event=self.event, member=self.link, function=fn)
        page = self.client.get(url, query)
        self.assertEqual(page.context["selected_events"], [self.event])
        self.assertNotContains(page, self.own_event.title)
        day = next(d for week in page.context["weeks"] for d in week if d and d["selected"])
        self.assertEqual(day["count"], 1)
        self.assertEqual(day["kinds"], ["service"])
        assignment.status = "DECLINED"
        assignment.save()
        self.assertEqual(self.client.get(url, query).context["selected_events"], [])
        self.assertIn(self.own_event, self.client.get(url, self.query).context["selected_events"])

    def test_scale_picker_restricts_team_ids_and_retains_selection(self):
        self.client.force_login(self.leader)
        url = self.url("calendar_view")
        query = dict(self.query, modo="escalas", equipe=self.vocal.pk)
        self.assertContains(self.client.get(url, query), "Equipe indisponível")
        TeamMember.objects.create(user=self.leader, team=self.vocal, access_level="LEADER")
        page = self.client.get(url, query)
        self.assertEqual(page.context["selected_events"], [self.event])
        self.assertContains(page, f'modo=escalas&amp;equipe={self.vocal.pk}')
        self.assertEqual(self.client.get(url, dict(query, equipe=self.team.pk)).context["selected_events"], [])
        self.assertEqual(self.client.get(url, dict(query, equipe=self.other_team.pk)).context["selected_events"], [])
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(url, query), "Filtrar eventos")
