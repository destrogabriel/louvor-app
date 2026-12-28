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
        self.assertNotContains(response, "agenda-drafts")
        self.assertEqual({e.pk for e in response.context["selected_events"]}, {self.event.pk, self.own_event.pk})

    def test_calendar_shows_all_published_church_events_to_leader(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.url("calendar_view"), dict(self.query, modo="gerenciar"))
        self.assertNotContains(response, "agenda-drafts")
        self.assertSetEqual(set(response.context["selected_events"]), {self.own_event, self.event})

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
        self.assertEqual(self.client.get(create_url, {"evento": self.draft.pk}).status_code, 404)
        response = self.client.post(f"{create_url}?evento={self.event.pk}", {"title": "Compartilhada", "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(self.url("repertoire", self.event.pk) + "?q="))
        song = Song.objects.get(title="Compartilhada", team=self.team)
        self.assertFalse(EventSong.objects.filter(event=self.event, song=song).exists())

    def test_leader_can_organize_other_teams_music_without_managing_the_event(self):
        self.client.force_login(self.leader)
        url = self.url("repertoire", self.event.pk)
        response = self.client.get(url)
        self.assertTrue(response.context["can_manage"])
        self.assertEqual(response.context["new_song_team"], self.team)
        for flag in ("management_view", "can_edit_event", "can_reuse_programming", "minister_editor"):
            self.assertFalse(response.context[flag])
        self.assertNotContains(response, self.event.notes)
        self.assertNotContains(response, "Editar evento")
        self.assertNotContains(response, "Você está escalado como ministro")
        self.assertContains(response, self.url("song_create", self.team.pk) + f"?evento={self.event.pk}")

        song = Song.objects.create(team=self.team, title="Outra música")
        response = self.client.post(url, {"song": song.pk, "execution_key": "D"})
        self.assertRedirects(response, url, fetch_redirect_response=False)
        item = EventSong.objects.get(event=self.event, song=song)
        self.assertEqual((item.execution_key, item.position), ("D", 2))
        self.client.post(self.url("repertoire_edit", self.event.pk, item.pk), {"execution_key": "F", "notes": "Final"})
        self.client.post(self.url("repertoire_move", self.event.pk, item.pk), {"direction": "up"})
        item.refresh_from_db()
        self.assertEqual((item.execution_key, item.notes, item.position), ("F", "Final", 1))
        self.client.post(self.url("repertoire_remove", self.event.pk, item.pk))
        self.assertFalse(EventSong.objects.filter(pk=item.pk).exists())
        self.assertTrue(Song.objects.filter(pk=song.pk).exists())
        self.assertEqual(self.client.post(self.url("event_detail", self.event.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url("event_edit", self.event.pk)).status_code, 404)
        self.assertEqual(EventAssignment.objects.get(event=self.event).member, self.vocal_link)

    def test_leader_can_add_from_library_only_to_open_published_events_of_other_teams(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.team, title="Da biblioteca")
        url = self.url("repertoire_add_from_library", song.pk)
        choices = self.client.get(url).context["form"].fields["event"].queryset
        self.assertSetEqual(set(choices), {self.event, self.own_event})
        for event in (self.cancelled, self.draft, self.foreign):
            self.assertEqual(self.client.post(self.url("repertoire", event.pk), {"song": song.pk}).status_code, 404)
        response = self.client.post(url, {"event": self.event.pk})
        self.assertRedirects(response, self.url("repertoire", self.event.pk), fetch_redirect_response=False)
        item = EventSong.objects.get(event=self.event, song=song)
        now = timezone.now()
        Event.objects.filter(pk=self.event.pk).update(start_at=now - timedelta(hours=2), end_at=now)
        self.assertFalse(self.client.get(self.url("repertoire", self.event.pk)).context["can_manage"])
        self.assertEqual(self.client.post(self.url("repertoire_remove", self.event.pk, item.pk)).status_code, 404)
        self.assertTrue(EventSong.objects.filter(pk=item.pk).exists())

    def test_leader_can_edit_active_shared_song_without_archiving_or_transferring_it(self):
        self.client.force_login(self.leader)
        url = self.url("song_edit", self.song.pk)
        self.assertContains(self.client.get(self.url("song_list")), f'href="{url}"')
        self.assertNotIn("is_active", self.client.get(url).context["form"].fields)
        response = self.client.post(url, {
            "title": "Ajustada", "original_key": "F", "is_active": "", "team": self.team.pk,
        })
        self.assertRedirects(response, self.url("song_list"), fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual((self.song.title, self.song.original_key), ("Ajustada", "F"))
        self.assertTrue(self.song.is_active)
        self.assertEqual(self.song.team, self.vocal)
        self.assertEqual(self.client.get(self.url("song_edit", self.archived.pk)).status_code, 404)
        self.assertEqual(EventSong.objects.get(pk=self.item.pk).song, self.song)

    def test_leadership_is_scoped_to_the_church_and_removed_on_demotion(self):
        TeamMember.objects.create(user=self.leader, team=self.other_team)
        self.client.force_login(self.leader)
        url = self.url("song_edit", self.private_song.pk)
        response = self.client.get(self.url("song_list"))
        self.assertContains(response, self.private_song.title)
        self.assertNotContains(response, f'href="{url}"')
        self.assertEqual(self.client.post(url, {"title": "Indevida"}).status_code, 404)
        foreign = self.url("repertoire", self.foreign.pk)
        self.assertFalse(self.client.get(foreign).context["can_manage"])
        self.assertEqual(self.client.post(foreign, {"song": self.private_song.pk}).status_code, 404)
        TeamMember.objects.filter(user=self.leader, team=self.team).update(access_level=TeamMember.AccessLevel.MEMBER)
        self.assertEqual(self.client.post(self.url("song_edit", self.song.pk), {"title": "Indevida"}).status_code, 403)
        self.assertEqual(self.client.post(self.url("repertoire_remove", self.event.pk, self.item.pk)).status_code, 404)
        self.assertTrue(EventSong.objects.filter(pk=self.item.pk).exists())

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

    def test_agenda_has_three_tabs_and_only_managers_with_drafts_get_a_shortcut(self):
        self.draft.additional_teams.add(self.team)
        calendar = self.url("calendar_view")
        agenda = self.url("agenda_list")
        for actor in (self.member, self.leader, self.admin):
            self.client.force_login(actor)
            for url, query, label in ((calendar, self.query, "Calendário"), (agenda, {}, "Meus compromissos"),
                                      (agenda, {"modo": "historico"}, "Histórico")):
                page = self.client.get(url, query)
                self.assertContains(page, f'aria-current="page">{label}')
                self.assertNotContains(page, "Filtrar eventos")
                self.assertNotContains(page, "Todos os eventos")
                self.assertNotContains(page, "Escalas da minha equipe")
                self.assertNotContains(page, self.draft.title)
                if actor == self.member:
                    self.assertNotContains(page, "modo=rascunhos")
                else:
                    self.assertContains(page, "Rascunhos (1)", count=1)
        self.client.force_login(self.leader)
        page = self.client.get(calendar, self.query)
        self.assertSetEqual(set(page.context["selected_events"]), {self.event, self.own_event})
        day = next(d for week in page.context["weeks"] for d in week if d and d["selected"])
        self.assertEqual(day["count"], 2)
        self.assertContains(page, f'modo=rascunhos&amp;mes={self.day:%Y-%m}&amp;dia={self.day}')
        self.draft.is_published = True
        self.draft.save(update_fields=["is_published"])
        page = self.client.get(calendar, self.query)
        self.assertNotContains(page, "agenda-drafts")
        self.assertIn(self.draft, page.context["selected_events"])

    def test_draft_list_is_limited_to_managed_teams_even_for_direct_links(self):
        own = Event.objects.create(team=self.team, title="Meu rascunho", event_type="SERVICE",
            start_at=self.own_event.start_at, end_at=self.own_event.end_at)
        self.client.force_login(self.leader)
        url = self.url("calendar_view")
        query = dict(self.query, modo="rascunhos", equipe=self.vocal.pk)
        drafts = self.client.get(url, query)
        self.assertEqual(list(drafts.context["page_obj"]), [own])
        self.assertNotContains(drafts, self.draft.title)
        self.assertNotContains(drafts, self.own_event.title)
        self.assertContains(drafts, f'{url}?mes={self.day:%Y-%m}&amp;dia={self.day}')
        self.assertContains(drafts, f'{self.url("event_detail", own.pk)}?montagem=rascunhos')
        self.assertEqual(self.client.get(self.url("event_detail", self.draft.pk), {"montagem":"rascunhos"}).status_code, 404)
        for actor in (self.member, self.inactive, self.unlinked):
            self.client.force_login(actor)
            response = self.client.get(url, query)
            self.assertTemplateUsed(response, "painel/calendar.html")
            self.assertNotContains(response, own.title)
            self.assertNotContains(response, "Rascunhos")
            self.assertEqual(self.client.get(self.url("event_detail", own.pk), {"montagem":"rascunhos"}).status_code, 404)

    def test_old_team_filter_cannot_hide_published_events_or_show_drafts(self):
        self.client.force_login(self.leader)
        self.draft.additional_teams.add(self.team)
        for team in (self.team, self.vocal, self.other_team):
            page = self.client.get(self.url("calendar_view"), dict(self.query, modo="escalas", equipe=team.pk))
            self.assertSetEqual(set(page.context["selected_events"]), {self.own_event, self.event})
            self.assertNotContains(page, 'name="equipe"')
            self.assertNotContains(page, "modo=escalas")
            self.assertNotContains(page, self.draft.title)

    def test_drafts_paginate_across_months_with_old_drafts_last(self):
        self.client.force_login(self.leader)
        url = self.url("calendar_view")
        base = self.own_event.start_at
        starts = [base + timedelta(days=3*i) for i in range(21)] + [base - timedelta(days=50)]
        drafts = [Event.objects.create(team=self.team, title=f"Escala {i}", event_type="SERVICE",
                  start_at=start, end_at=start+timedelta(hours=1)) for i, start in enumerate(starts)]
        page = self.client.get(url, {"modo": "rascunhos"})
        self.assertEqual(list(page.context["page_obj"]), drafts[:20])
        self.assertContains(page, "modo=rascunhos&amp;page=2")
        page = self.client.get(url, {"modo": "rascunhos", "page": 2})
        self.assertEqual(list(page.context["page_obj"]), drafts[20:])
        self.assertContains(page, "Encerrado")

    def test_manager_can_resume_draft_publish_and_return_to_empty_list(self):
        self.client.force_login(self.leader)
        draft = Event.objects.create(team=self.team, title="Culto em preparo", event_type="SERVICE",
                                     start_at=self.own_event.start_at, end_at=self.own_event.end_at)
        mode = {"montagem":"rascunhos"}
        detail = self.client.get(self.url("event_detail", draft.pk), mode)
        self.assertContains(detail, "Voltar aos rascunhos")
        self.assertContains(detail, "Gerar sugestão")
        self.assertContains(detail, f'{self.url("event_edit", draft.pk)}?montagem=rascunhos')
        self.assertContains(self.client.get(self.url("event_edit", draft.pk), mode), "modo=rascunhos")
        result = self.client.post(self.url("event_publish", draft.pk), mode, follow=True)
        self.assertContains(result, "Voltar aos rascunhos")
        self.assertContains(self.client.get(self.url("calendar_view"), {"modo":"rascunhos"}), "Nenhum rascunho pendente.")
        calendar = self.client.get(self.url("calendar_view"), self.query)
        self.assertIn(draft, calendar.context["selected_events"])
        self.assertNotContains(calendar, "agenda-drafts")

    def test_removing_a_draft_from_the_list_returns_to_the_list(self):
        self.client.force_login(self.leader)
        draft = Event.objects.create(team=self.team, title="Culto provisório", event_type="SERVICE",
                                     start_at=self.own_event.start_at, end_at=self.own_event.end_at)
        url = self.url("event_remove", draft.pk)
        mode = {"montagem": "rascunhos"}
        confirm = self.client.get(url, mode)
        self.assertContains(confirm, 'name="montagem" value="rascunhos"')
        response = self.client.post(url, dict(mode, operation="delete"), follow=True)
        self.assertRedirects(response, self.url("calendar_view") + "?modo=rascunhos")
        self.assertContains(response, "Nenhum rascunho pendente.")
        self.assertFalse(Event.objects.filter(pk=draft.pk).exists())
        self.assertTrue(Event.objects.filter(pk=self.draft.pk).exists())

    def test_calendar_day_fragment_is_private_and_matches_the_selected_day(self):
        url = self.url("calendar_view")
        options = {"HTTP_X_LOUVOR_CALENDAR": "day"}
        self.assertEqual(self.client.get(url, self.query, **options).status_code, 302)
        self.client.force_login(self.member)
        response = self.client.get(url, self.query, **options)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertContains(response, 'class="calendar-schedule"')
        self.assertContains(response, self.event.title)
        self.assertContains(response, self.own_event.title)
        for private in (self.foreign.title, self.cancelled.title, self.draft.title,
                        self.event.notes, "louvor-mobile-nav", "calendar-grid"):
            self.assertNotContains(response, private)
        other_day = self.day.replace(day=1 if self.day.day != 1 else 2)
        response = self.client.get(url, dict(self.query, dia=other_day.isoformat()), **options)
        self.assertContains(response, "Nenhum evento para esta data.")
        self.assertNotContains(response, self.own_event.title)

    def test_month_fragment_contains_calendar_and_day_without_private_or_management_data(self):
        url = self.url("calendar_view")
        headers = {"HTTP_X_LOUVOR_CALENDAR": "month"}
        self.assertEqual(self.client.get(url, self.query, **headers).status_code, 302)
        self.draft.additional_teams.add(self.team)
        for actor in (self.member, self.leader):
            self.client.force_login(actor)
            response = self.client.get(url, self.query, **headers)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertTemplateUsed(response, "painel/calendar_month.html")
            self.assertTemplateUsed(response, "painel/calendar_day.html")
            self.assertTemplateNotUsed(response, "painel/base.html")
            self.assertContains(response, 'class="calendar-panel"', count=1)
            self.assertContains(response, 'class="calendar-schedule"', count=1)
            self.assertContains(response, f'data-day="{self.day}"', count=2)
            self.assertContains(response, self.event.title)
            self.assertContains(response, self.own_event.title)
            for private in (self.foreign.title, self.cancelled.title, self.draft.title, self.event.notes,
                            "louvor-mobile-nav", "agenda-drafts", "<script"):
                self.assertNotContains(response, private)

    def test_month_navigation_changes_year_and_uses_the_same_default_day_as_full_pages(self):
        self.client.force_login(self.member)
        url = self.url("calendar_view")
        headers = {"HTTP_X_LOUVOR_CALENDAR": "month"}
        today = timezone.localdate()
        response = self.client.get(url, **headers)
        self.assertEqual(response.context["selected_day"], today)
        self.assertContains(response, 'aria-current="date"')
        year = today.year + 1
        for month, adjacent in ((f"{year}-12", f"{year+1}-01"), (f"{year+1}-01", f"{year}-12")):
            query = {"mes": month}
            part = self.client.get(url, query, **headers)
            full = self.client.get(url, query)
            self.assertEqual(part.context["selected_day"], full.context["selected_day"])
            self.assertEqual(part.context["selected_day"].isoformat(), month + "-01")
            self.assertContains(part, f'href="?mes={adjacent}"')
            self.assertIn(part.content.strip(), full.content)
        for month, limit in (("1900-01", "prev"), ("2100-12", "next")):
            response = self.client.get(url, {"mes": month}, **headers)
            self.assertNotContains(response, f'data-calendar-nav="{limit}"')
