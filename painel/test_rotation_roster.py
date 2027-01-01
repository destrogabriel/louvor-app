"""Regression checks for the administrator's weekly rotation and roster preview."""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment, WeeklyRotation
from escalas.rotation_logic import week_start
from escalas.rotation_roster import plan_rotation
from igrejas.models import Church
from painel.models import AuditEntry


class RotationRosterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.church = Church.objects.create(name="Igreja rodízio")
        cls.worship = Team.objects.create(church=cls.church, name="Louvor")
        cls.base_x = Team.objects.create(church=cls.church, name="Base X")
        cls.base_y = Team.objects.create(church=cls.church, name="Base Y")
        cls.special = Team.objects.create(church=cls.church, name="Congresso")
        cls.foreign = Team.objects.create(church=Church.objects.create(name="Outra igreja rodízio"), name="Outra")
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="rotation_admin", password="test-only")
        cls.leader = users.create_user(username="rotation_leader")
        TeamMember.objects.create(team=cls.worship, user=cls.leader, access_level="LEADER")
        fields = {}
        for name, label, category, aliases in WeeklyRotation.ROLE_SPECS:
            fields[name] = MinistryFunction.objects.create(name=label + " teste rodízio", category=category)
        cls.roles = fields
        cls.month = (timezone.localdate().replace(day=1) + timedelta(days=32)).replace(day=1)
        # Choose the first whole Friday/Sunday weekend of the next month.
        cls.friday = cls.month + timedelta(days=(4-cls.month.weekday()) % 7)
        if cls.friday + timedelta(days=2) >= (cls.month + timedelta(days=32)).replace(day=1):
            raise AssertionError("Expected a weekend in the next month")
        cls.sunday = cls.friday + timedelta(days=2)
        cls.rule = WeeklyRotation.objects.create(church=cls.church, worship_team=cls.worship,
            first_base=cls.base_x, second_base=cls.base_y, anchor_monday=week_start(cls.friday), **fields)
        cls.x_members, cls.y_members, cls.vocal_members = {}, {}, {}
        for team, target, prefix, names in (
            (cls.base_x, cls.x_members, "x", ("guitar", "drums", "keys", "bass")),
            (cls.base_y, cls.y_members, "y", ("guitar", "drums", "keys", "bass")),
            (cls.worship, cls.vocal_members, "v", ("soprano", "contralto", "tenor", "minister")),
        ):
            for role in names:
                member = TeamMember.objects.create(team=team, user=users.create_user(username=f"rotation_{prefix}_{role}"))
                member.functions.add(fields[role]); target[role] = member
        # Same person is able to play drums and sing tenor. There is also a
        # dedicated tenor, so the dual member should stay in the base.
        cls.dual = TeamMember.objects.create(team=cls.worship, user=cls.x_members["drums"].user)
        cls.dual.functions.add(fields["tenor"])
        cls.friday_event = cls.event(cls.friday, 19, cls.worship)
        cls.ebd = cls.event(cls.sunday, 9, cls.worship)
        cls.evening = cls.event(cls.sunday, 18, cls.worship)
        cls.next_sunday = cls.event(cls.sunday+timedelta(days=7), 18, cls.worship)

    @classmethod
    def event(cls, day, hour, team, **kwargs):
        start = timezone.make_aware(datetime.combine(day, time(hour)))
        return Event.objects.create(team=team, title=kwargs.pop("title", f"Culto {day} {hour}"),
                                    event_type=kwargs.pop("event_type", "SERVICE"), start_at=start,
                                    end_at=start+timedelta(hours=2), **kwargs)

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self):
        return reverse("painel:rotation_month") + "?" + urlencode({"church": self.church.pk, "month": self.month.strftime("%Y-%m")})

    def preview(self, events=None, acoustic=True):
        data = {"action": "preview", "events": [e.pk for e in (events if events is not None else [self.friday_event, self.ebd, self.evening])]}
        if acoustic:
            data["include_acoustic"] = "on"
        return self.client.post(self.url(), data)

    def test_admin_only(self):
        client = Client()
        self.assertEqual(client.get(self.url()).status_code, 302)
        client.force_login(self.leader)
        self.assertEqual(client.get(self.url()).status_code, 200)
        route = reverse("painel:rotation_settings")
        self.assertEqual(client.get(route).status_code, 403)
        self.assertEqual(client.post(route, {"action": "preview"}).status_code, 403)
        client.force_login(self.vocal_members["tenor"].user)
        self.assertEqual(client.get(self.url()).status_code, 403)

    def test_configuration_cannot_use_other_church_or_duplicate_teams(self):
        self.rule.first_base = self.foreign
        with self.assertRaises(ValidationError):
            self.rule.full_clean()
        self.rule.first_base = self.worship
        with self.assertRaises(ValidationError):
            self.rule.full_clean()

    def test_configuration_requires_monday_and_correct_categories(self):
        self.rule.anchor_monday += timedelta(days=1)
        self.rule.tenor = self.roles["drums"]
        with self.assertRaises(ValidationError) as caught:
            self.rule.full_clean()
        self.assertIn("anchor_monday", caught.exception.message_dict)
        self.assertIn("tenor", caught.exception.message_dict)

    def test_configuration_save_is_audited_without_changing_events(self):
        data = {"worship_team": self.worship.pk, "first_base": self.base_y.pk, "second_base": self.base_x.pk,
                "anchor_monday": self.rule.anchor_monday.isoformat(), **{name: fn.pk for name, fn in self.roles.items()}}
        response = self.client.post(reverse("painel:rotation_settings") + f"?church={self.church.pk}", data)
        self.assertEqual(response.status_code, 302)
        self.rule.refresh_from_db(); self.friday_event.refresh_from_db()
        self.assertEqual(self.rule.first_base_id, self.base_y.pk)
        self.assertEqual(self.friday_event.team_id, self.worship.pk)
        self.assertTrue(AuditEntry.objects.filter(target_type="escalas.weeklyrotation", target_id=self.rule.pk).exists())

    def test_friday_base_only_sunday_both_and_alternate_next_week(self):
        result = plan_rotation(self.rule, [self.friday_event, self.ebd, self.next_sunday])
        formations = [i["formation"]["team_ids"] for i in result["events"]]
        self.assertEqual(formations, [(self.base_x.pk,), (self.worship.pk, self.base_x.pk), (self.worship.pk, self.base_y.pk)])
        self.assertEqual(result["additions"], 20)
        self.assertEqual(result["missing"], 0)
        self.assertFalse(EventAssignment.objects.exists())

    def test_dual_member_never_suggested_in_both_teams_same_day(self):
        result = plan_rotation(self.rule, [self.ebd, self.evening])
        rows = [r for item in result["events"] for r in item["rows"] if r["member"].user_id == self.dual.user_id]
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["member"].team_id for r in rows}, {self.base_x.pk})
        self.assertEqual(result["missing"], 0)

    def test_same_day_existing_vocal_assignment_blocks_base(self):
        EventAssignment.objects.create(event=self.ebd, member=self.dual, function=self.roles["tenor"])
        result = plan_rotation(self.rule, [self.evening])
        self.assertFalse(any(r["member"].pk == self.x_members["drums"].pk for r in result["events"][0]["rows"]))
        self.assertEqual(result["missing"], 1)

    def test_unavailability_on_either_membership_and_mandatory_gap(self):
        Unavailability.objects.create(member=self.dual, start_date=self.sunday, end_date=self.sunday)
        result = plan_rotation(self.rule, [self.ebd])
        self.assertEqual(result["missing"], 1)
        self.assertFalse(any(r["member"].user_id == self.dual.user_id for r in result["events"][0]["rows"]))

    def test_optional_acoustic_does_not_count_as_missing_or_steal_required(self):
        self.x_members["guitar"].functions.add(self.roles["acoustic"])
        result = plan_rotation(self.rule, [self.ebd])
        self.assertEqual(result["missing"], 0)
        self.assertEqual(result["additions"], 8)
        optional = [r for r in result["events"][0]["summary"] if r["optional"]]
        self.assertEqual(len(optional), 1); self.assertTrue(optional[0]["missing"])

    def test_optional_acoustic_can_be_disabled_per_batch(self):
        extra = TeamMember.objects.create(team=self.base_x, user=get_user_model().objects.create_user(username="rotation_acoustic"))
        extra.functions.add(self.roles["acoustic"])
        self.assertEqual(plan_rotation(self.rule, [self.ebd])["additions"], 9)
        self.assertEqual(plan_rotation(self.rule, [self.ebd], include_acoustic=False)["additions"], 8)

    def test_preserves_special_teams_and_populated_incompatible_drafts(self):
        self.ebd.additional_teams.add(self.special)
        EventAssignment.objects.create(event=self.friday_event, member=self.vocal_members["tenor"], function=self.roles["tenor"])
        result = plan_rotation(self.rule, [self.ebd, self.friday_event])
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["additions"], 0)
        self.assertEqual(self.preview([self.ebd]).status_code, 200)
        self.assertTrue(self.ebd.additional_teams.filter(pk=self.special.pk).exists())

    def test_special_and_published_events_are_not_selectable(self):
        special = self.event(self.sunday, 12, self.worship, event_type="SPECIAL")
        published = self.event(self.sunday, 13, self.worship, is_published=True)
        foreign = self.event(self.sunday, 15, self.foreign)
        for event in (special, published, foreign):
            response = self.preview([event])
            self.assertFalse(response.context.get("token"))
        self.assertFalse(EventAssignment.objects.exists())

    def test_preview_and_apply_only_create_pending_drafts(self):
        response = self.preview()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result"]["additions"], 20)
        self.assertFalse(EventAssignment.objects.exists())
        token = response.context["token"]
        applied = self.client.post(self.url(), {"action": "apply", "token": token})
        self.assertEqual(applied.status_code, 302)
        self.assertEqual(EventAssignment.objects.filter(status=EventAssignment.Status.PENDING).count(), 20)
        self.friday_event.refresh_from_db(); self.ebd.refresh_from_db()
        self.assertEqual(self.friday_event.team_id, self.base_x.pk)
        self.assertTrue(self.ebd.includes_team(self.base_x.pk)); self.assertFalse(self.ebd.is_published)
        # A stale token cannot duplicate assignments or overwrite the result.
        self.client.post(self.url(), {"action": "apply", "token": token})
        self.assertEqual(EventAssignment.objects.count(), 20)

    def test_availability_change_requires_new_preview(self):
        response = self.preview([self.ebd]); token = response.context["token"]
        Unavailability.objects.create(member=self.x_members["drums"], start_date=self.sunday, end_date=self.sunday)
        applied = self.client.post(self.url(), {"action": "apply", "token": token})
        self.assertEqual(applied.status_code, 200)
        self.assertIn("mudou", applied.context["error"])
        self.assertFalse(EventAssignment.objects.exists())
        self.assertFalse(self.ebd.additional_teams.exists())

    def test_forged_token_cannot_apply(self):
        self.assertEqual(self.client.post(self.url(), {"action": "apply", "token": "forged"}).status_code, 400)
        self.assertFalse(EventAssignment.objects.exists())

    def test_leader_can_apply_only_own_rotation_team(self):
        self.ebd.additional_teams.add(self.base_x)
        self.client.force_login(self.leader)
        response = self.preview([self.ebd])
        self.assertEqual(response.context["result"]["additions"], 4)
        self.assertTrue(all(row["member"].team_id == self.worship.pk for row in response.context["result"]["events"][0]["rows"]))
        self.assertEqual(self.client.post(self.url(), {"action": "apply", "token": response.context["token"]}).status_code, 302)
        self.assertEqual(EventAssignment.objects.filter(event=self.ebd, member__team=self.worship).count(), 4)
        self.assertFalse(EventAssignment.objects.filter(event=self.ebd, member__team=self.base_x).exists())
        base_leader = self.x_members["drums"]
        base_leader.access_level = "LEADER"; base_leader.save()
        self.client.force_login(base_leader.user)
        response = self.preview([self.ebd])
        self.assertEqual(response.context["result"]["additions"], 4)
        self.assertEqual(self.client.post(self.url(), {"action": "apply", "token": response.context["token"]}).status_code, 302)
        self.assertEqual(EventAssignment.objects.filter(event=self.ebd).count(), 8)

    def test_leader_cannot_reconfigure_incompatible_formation(self):
        self.client.force_login(self.leader)
        self.assertFalse(self.preview([self.ebd]).context.get("token"))
        self.assertFalse(EventAssignment.objects.exists())
        self.assertFalse(self.ebd.additional_teams.exists())

    def test_rehearsal_conflict_blocks_suggestions(self):
        from escalas.smart_roster import eligible_members
        self.ebd.additional_teams.add(self.base_x)
        self.ebd.rehearsal_start_at = self.ebd.start_at - timedelta(hours=1)
        self.ebd.save()
        early = self.event(self.sunday, 7, self.base_x, event_type="SPECIAL")
        EventAssignment.objects.create(event=early, member=self.x_members["drums"], function=self.roles["drums"])
        self.assertFalse(eligible_members(self.ebd, self.base_x).filter(pk=self.x_members["drums"].pk).exists())

    def program_url(self):
        return reverse("painel:regular_program") + "?" + urlencode({"church": self.church.pk, "month": self.month.strftime("%Y-%m")})

    def program_data(self):
        from escalas.regular_program import DEFAULTS
        return {"action": "preview", **{k: v if isinstance(v, int) else v.strftime("%H:%M") for k, v in DEFAULTS.items()}}

    def test_regular_program_leader_preview_and_create_preserves_existing_events(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.program_url(), self.program_data())
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.context["count"], 0)
        self.assertFalse(Event.objects.exclude(regular_key="").exists())
        count = response.context["count"]
        token = response.context["token"]
        self.assertEqual(self.client.post(self.program_url(), {"action": "apply", "token": token}).status_code, 302)
        self.assertEqual(Event.objects.exclude(regular_key="").count(), count)
        self.assertTrue(Event.objects.filter(pk=self.ebd.pk).exists())
        self.assertFalse(Event.objects.exclude(regular_key="").filter(is_published=True).exists())
        self.client.post(self.program_url(), {"action": "apply", "token": token})
        self.assertEqual(Event.objects.exclude(regular_key="").count(), count)
        response = self.client.post(self.program_url(), self.program_data())
        self.assertEqual(response.context["count"], 0)

    def test_regular_program_persists_communion_on_ebd_and_third_friday(self):
        # Remove the pre-existing fixture services so all regular slots are created.
        Event.objects.filter(team__church=self.church).delete()
        first_sunday = self.month + timedelta(days=(6 - self.month.weekday()) % 7)
        third_friday = self.month + timedelta(days=(4 - self.month.weekday()) % 7 + 14)
        expected = {f"{first_sunday}:ebd", f"{third_friday}:friday"}
        response = self.client.get(self.program_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual({r["key"] for r in response.context["rows"] if r["communion"]}, expected)
        result = self.client.post(self.program_url(), {"action": "manual", "token": response.context["token"]})
        self.assertEqual(result.status_code, 302)
        events = Event.objects.filter(team__church=self.church).exclude(regular_key="")
        self.assertEqual(set(events.filter(is_communion=True).values_list("regular_key", flat=True)), expected)
        self.assertFalse(events.filter(regular_key__endswith=":evening", is_communion=True).exists())
        ebd = events.get(regular_key=f"{first_sunday}:ebd")
        evening = events.get(regular_key=f"{first_sunday}:evening")
        youth = events.get(regular_key__endswith=":youth")
        self.assertIn(ebd.team_id, (self.base_x.pk, self.base_y.pk))
        self.assertFalse(ebd.additional_teams.exists())
        self.assertEqual(set(evening.participating_teams), {self.worship, ebd.team})
        self.assertTrue(youth.includes_team(self.worship.pk))
        self.assertEqual(len(youth.participating_teams), 2)
        self.assertFalse(youth.is_communion)
        self.assertEqual(youth.arrival_at, youth.start_at-timedelta(hours=1))
        self.assertIsNone(ebd.rehearsal_start_at)
        self.assertEqual(evening.arrival_at, evening.start_at-timedelta(hours=1))
        planned = plan_rotation(self.rule, [ebd, evening, youth], include_acoustic=False)
        for item in planned["events"]:
            self.assertFalse(item["formation"]["changed"])
            expected_teams = set(t.pk for t in item["event"].participating_teams)
            self.assertSetEqual({r["member"].team_id for r in item["rows"]}, expected_teams)
            self.assertEqual(len(item["summary"]), 4 if item["event"].pk == ebd.pk else 8)
        # Respect a manual edit instead of reapplying the default to existing events.
        events.filter(regular_key=f"{first_sunday}:ebd").update(is_communion=False)
        response = self.client.get(self.program_url())
        self.assertEqual(response.context["count"], 0)
        result = self.client.post(self.program_url(), {"action": "manual", "token": response.context["token"]})
        self.assertEqual(result.status_code, 302)
        self.assertFalse(events.get(regular_key=f"{first_sunday}:ebd").is_communion)

    def test_regular_program_rejects_invalid_hours_and_nonleader(self):
        data = self.program_data(); data["ebd_end"] = "08:00"
        response = self.client.post(self.program_url(), data)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(response.context.get("token"))
        self.client.force_login(self.vocal_members["tenor"].user)
        self.assertEqual(self.client.get(self.program_url()).status_code, 403)
        self.assertEqual(self.client.post(self.program_url(), self.program_data()).status_code, 403)

    def test_regular_program_revalidates_changed_preview(self):
        response = self.client.post(self.program_url(), self.program_data())
        row = next(row for row in response.context["rows"] if not row["existing"])
        Event.objects.create(team=self.worship, title="Evento novo", event_type="SPECIAL", start_at=row["start"], end_at=row["end"])
        applied = self.client.post(self.program_url(), {"action": "apply", "token": response.context["token"]})
        self.assertContains(applied, "A programação mudou")
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_cleanup_requires_admin_explicit_selection_and_confirmation(self):
        url = reverse("painel:cleanup_test_events") + f"?church={self.church.pk}"
        published = self.event(self.sunday, 12, self.worship, is_published=True)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(url, {"events": [self.ebd.pk], "confirm": "NAO"})
        self.assertTrue(Event.objects.filter(pk=self.ebd.pk).exists())
        self.client.post(url, {"events": [self.ebd.pk, published.pk], "confirm": "EXCLUIR"})
        self.assertTrue(Event.objects.filter(pk=self.ebd.pk).exists())
        response = self.client.post(url, {"events": [self.ebd.pk], "confirm": "EXCLUIR"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Event.objects.filter(pk=self.ebd.pk).exists())
        self.assertTrue(Event.objects.filter(pk=published.pk).exists())
        self.assertTrue(Event.objects.filter(pk=self.evening.pk).exists())

    def test_participating_base_leader_can_edit_regular_service_not_teams(self):
        self.ebd.regular_key = f"{self.sunday}:ebd"; self.ebd.save()
        self.ebd.additional_teams.add(self.base_x)
        member = self.x_members["drums"]
        member.access_level = "LEADER"; member.save()
        self.client.force_login(member.user)
        url = reverse("painel:event_edit", args=[self.ebd.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        start = timezone.localtime(self.ebd.start_at) + timedelta(minutes=15)
        end = timezone.localtime(self.ebd.end_at) + timedelta(minutes=15)
        response = self.client.post(url, {"title": "EBD atualizada", "team": self.base_y.pk,
            "additional_teams": [self.base_y.pk], "event_type": "SPECIAL", "start_at": start.strftime("%Y-%m-%dT%H:%M"),
            "end_at": end.strftime("%Y-%m-%dT%H:%M"), "rehearsal_start_at": (start-timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")})
        self.assertEqual(response.status_code, 302)
        self.ebd.refresh_from_db()
        self.assertEqual(self.ebd.title, "EBD atualizada")
        self.assertEqual(self.ebd.team_id, self.worship.pk)
        self.assertEqual(self.ebd.event_type, "SERVICE")
        self.assertEqual(set(self.ebd.additional_teams.values_list("pk", flat=True)), {self.base_x.pk})
        self.assertEqual(self.ebd.start_at, start)

    def test_regular_reschedule_with_assignments_rejects_rehearsal_conflict(self):
        self.evening.regular_key = f"{self.sunday}:evening"; self.evening.save()
        self.evening.additional_teams.add(self.base_x)
        member = self.x_members["drums"]
        EventAssignment.objects.create(event=self.evening, member=member, function=self.roles["drums"])
        early = self.event(self.sunday, 16, self.base_x, event_type="SPECIAL")
        EventAssignment.objects.create(event=early, member=member, function=self.roles["drums"])
        start = timezone.localtime(self.evening.start_at)
        end = timezone.localtime(self.evening.end_at)
        url = reverse("painel:event_edit", args=[self.evening.pk])
        response = self.client.post(url, {"title": self.evening.title, "team": self.worship.pk,
            "additional_teams": [self.base_x.pk], "event_type": "SERVICE",
            "start_at": start.strftime("%Y-%m-%dT%H:%M"), "end_at": end.strftime("%Y-%m-%dT%H:%M"),
            "rehearsal_start_at": (start-timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")})
        self.assertEqual(response.status_code, 200)
        self.assertIn("coincide", str(response.context["form"].errors))
        self.evening.refresh_from_db()
        self.assertIsNone(self.evening.rehearsal_start_at)

    def recurring_settings_url(self):
        return reverse("painel:recurring_settings") + f"?church={self.church.pk}"

    def test_admin_saves_recurring_settings_for_future_leader_batches(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.recurring_settings_url())
        self.assertEqual(response.status_code, 200)
        data = self.program_data()
        data.update(ebd_title="Escola Bíblica Dominical", ebd_start="10:00", rehearsal_minutes=30)
        self.assertEqual(self.client.post(self.recurring_settings_url(), data).status_code, 302)
        self.rule.refresh_from_db(); self.ebd.refresh_from_db()
        self.assertEqual(self.rule.program_settings["ebd_title"], "Escola Bíblica Dominical")
        self.assertEqual(self.rule.program_settings["ebd_start"], "10:00")
        self.assertEqual(timezone.localtime(self.ebd.start_at).hour, 9)
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        row = next(r for r in response.context["rows"] if r["key"].endswith(":ebd"))
        self.assertEqual(row["title"], "Escola Bíblica Dominical")
        self.assertEqual(row["start"].hour, 10)
        self.assertIsNone(row["rehearsal"])
        for row in response.context["rows"]:
            if row["key"].endswith((":evening", ":youth")):
                self.assertEqual(row["start"]-row["rehearsal"], timedelta(minutes=30))
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_recurring_settings_permissions_and_validation(self):
        data = self.program_data(); data["ebd_end"] = "08:00"
        self.client.force_login(self.admin)
        response = self.client.post(self.recurring_settings_url(), data)
        self.assertIn("ebd_end", response.context["form"].errors)
        self.rule.refresh_from_db(); self.assertEqual(self.rule.program_settings, {})
        self.client.force_login(self.vocal_members["tenor"].user)
        self.assertEqual(self.client.get(self.recurring_settings_url()).status_code, 403)
        self.assertEqual(self.client.post(self.recurring_settings_url(), self.program_data()).status_code, 403)
        stranger = get_user_model().objects.create_user(username="unrelated_rotation_leader")
        TeamMember.objects.create(team=self.foreign, user=stranger, access_level="LEADER")
        self.client.force_login(stranger)
        self.assertEqual(self.client.post(self.recurring_settings_url(), self.program_data()).status_code, 403)
        self.rule.refresh_from_db(); self.assertEqual(self.rule.program_settings, {})

    def test_create_services_creates_only_drafts_and_reuses_events(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        self.assertNotContains(response, "Montar manualmente")
        self.assertNotContains(response, "Consultar mês")
        self.assertContains(response, "Editar escala")
        self.assertContains(response, "Criar cultos pendentes")
        self.assertNotContains(response, "Sugerir integrantes automaticamente")
        count = response.context["count"]
        self.assertGreater(count, 0)
        self.assertFalse(Event.objects.exclude(regular_key="").exists())
        result = self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.url, self.program_url())
        self.assertEqual(Event.objects.exclude(regular_key="").count(), count)
        self.assertFalse(Event.objects.exclude(regular_key="").filter(is_published=True).exists())
        self.assertFalse(EventAssignment.objects.exists())
        response = self.client.get(result.url)
        self.assertEqual(response.context["count"], 0)
        self.assertContains(response, "Montar escala")
        self.assertContains(response, "Sugerir integrantes automaticamente", count=1)
        self.assertNotContains(response, "Criar cultos")
        result = self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(Event.objects.exclude(regular_key="").count(), count)

    def test_unified_month_auto_previews_only_regular_and_managed_teams(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        created = self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertEqual(created.status_code, 302)
        response = self.client.get(created.url)
        event_count = Event.objects.count()
        result = self.client.post(self.program_url(), {"action": "automatic", "token": response.context["token"]})
        self.assertEqual(result.status_code, 302)
        self.assertIn("regular=1&auto=1", result.url)
        self.assertEqual(Event.objects.count(), event_count)
        self.assertFalse(EventAssignment.objects.exists())
        preview = self.client.get(result.url)
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.context["token"])
        self.assertNotContains(preview, "Gerar sugestões")
        self.assertNotContains(preview, "Consultar cultos")
        rows = preview.context["result"]["events"]
        self.assertTrue(rows)
        self.assertTrue(all(item["event"].regular_key for item in rows))
        self.assertTrue(all(row["member"].team_id == self.worship.pk for item in rows for row in item["rows"]))
        self.assertFalse(EventAssignment.objects.exists())
        applied = self.client.post(result.url, {"action": "apply", "token": preview.context["token"]})
        self.assertEqual(applied.status_code, 302)
        self.assertTrue(EventAssignment.objects.exists())
        self.assertFalse(EventAssignment.objects.exclude(member__team=self.worship).exists())
        self.assertFalse(EventAssignment.objects.filter(event__regular_key="").exists())
        self.assertFalse(EventAssignment.objects.filter(event__is_published=True).exists())

    def test_unified_month_revalidates_changed_saved_settings(self):
        response = self.client.get(self.program_url())
        token = response.context["token"]
        data = self.program_data(); data["friday_start"] = "18:30"
        self.client.post(self.recurring_settings_url(), data)
        changed = self.client.post(self.program_url(), {"action": "create_services", "token": token})
        self.assertContains(changed, "A programação mudou")
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_agenda_and_month_tools_follow_account_permissions(self):
        for actor in (self.admin, self.leader):
            self.client.force_login(actor)
            for route in ("agenda_list", "calendar_view"):
                response = self.client.get(reverse(f"painel:{route}"))
                self.assertContains(response, "+ Novo evento")
                self.assertContains(response, "Montar escala do mês")
                self.assertContains(response, f'href="{reverse("painel:regular_program")}"')
                self.assertContains(response, "Rascunhos (4)")
                self.assertNotContains(response, "Gerar programação regular")
                self.assertNotContains(response, "Montar por rodízio")
                self.assertContains(response, "Eventos recorrentes", count=int(actor.is_superuser))
            month = self.client.get(self.program_url())
            self.assertContains(month, "Editar escala")
            for tool in ("Outras opções", "Eventos recorrentes", "Montagem por equipe", "Limpar rascunhos de teste"):
                self.assertContains(month, tool, count=int(actor.is_superuser))
            review = self.client.get(self.program_url()+"&revisar=1")
            self.assertNotContains(review, "Outras opções")

    def test_recurring_endpoints_require_global_admin_even_for_a_leader_who_ministers(self):
        before = Event.objects.count()
        minister = self.vocal_members["minister"].user
        TeamMember.objects.get(user=self.leader, team=self.worship).functions.add(self.roles["minister"])
        for actor in (self.leader, minister, self.vocal_members["tenor"].user):
            self.client.force_login(actor)
            for url in (self.recurring_settings_url(), reverse("painel:recurring_event_create")):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, self.program_data()).status_code, 403)
            self.assertNotContains(self.client.get(reverse("painel:calendar_view")), "Eventos recorrentes")
        self.rule.refresh_from_db()
        self.assertFalse(self.rule.program_settings)
        self.assertEqual(Event.objects.count(), before)

    def test_non_rotation_leader_can_still_build_monthly_roster(self):
        leader = get_user_model().objects.create_user(username="leader_special")
        TeamMember.objects.create(team=self.special, user=leader, access_level="LEADER")
        self.client.force_login(leader)
        calendar = self.client.get(reverse("painel:calendar_view"))
        self.assertContains(calendar, f'href="{reverse("painel:monthly_roster")}"')
        self.assertNotContains(calendar, "Eventos recorrentes")
        self.assertNotContains(calendar, reverse("painel:recurring_event_create"))
        self.assertEqual(self.client.get(reverse("painel:monthly_roster")).status_code, 200)

    def test_legacy_month_form_cannot_override_admin_program_for_leaders(self):
        self.rule.program_settings = {"ebd_title": "EBD definida pelo administrador"}
        self.rule.save(update_fields=["program_settings"])
        self.client.force_login(self.leader)
        data = self.program_data()
        data["ebd_title"] = "Outro título"
        page = self.client.post(self.program_url(), data)
        row = next(row for row in page.context["rows"] if row["key"].endswith(":ebd"))
        self.assertEqual(row["title"], self.rule.program_settings["ebd_title"])
        self.rule.program_settings = {"ebd_title": "EBD atualizada"}
        self.rule.save(update_fields=["program_settings"])
        reply = self.client.post(self.program_url(), {"action": "apply", "token": page.context["token"]})
        self.assertContains(reply, "A programação mudou")
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_automatic_month_does_not_change_manual_formation(self):
        self.ebd.regular_key = f"{self.sunday}:ebd"; self.ebd.save()
        self.ebd.additional_teams.add(self.base_y)
        response = self.client.get(self.url() + "&regular=1&auto=1")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context.get("token"))
        self.assertContains(response, "difere do rodízio")
        self.assertTrue(self.ebd.additional_teams.filter(pk=self.base_y.pk).exists())
        self.assertFalse(EventAssignment.objects.exists())

    def test_sunday_uses_distinct_people_when_full_alternative_formation_exists(self):
        for team, roles in ((self.worship, ("soprano", "contralto", "tenor", "minister")),
                            (self.base_x, ("guitar", "drums", "keys", "bass"))):
            for role in roles:
                member = TeamMember.objects.create(team=team, user=get_user_model().objects.create_user(
                    username=f"alternative_{team.pk}_{role}"))
                member.functions.add(self.roles[role])
        result = plan_rotation(self.rule, [self.ebd, self.evening])
        rows = [row for item in result["events"] for row in item["rows"]]
        self.assertEqual(result["missing"], 0)
        self.assertEqual(len(rows), 16)
        self.assertEqual(len({row["member"].user_id for row in rows}), 16)
        self.assertFalse(any(row["repeat_day"] for row in rows))

    def test_existing_evening_assignment_reserves_member_from_morning_if_alternative(self):
        member = TeamMember.objects.create(team=self.worship, user=get_user_model().objects.create_user(username="extra_soprano"))
        member.functions.add(self.roles["soprano"])
        EventAssignment.objects.create(event=self.evening, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        result = plan_rotation(self.rule, [self.ebd])
        soprano = next(row for row in result["events"][0]["rows"] if row["function"].pk == self.roles["soprano"].pk)
        self.assertEqual(soprano["member"].pk, member.pk)
        self.assertFalse(soprano["repeat_day"])

    def test_repeats_flagged_only_for_required_roles_and_acoustic_optional(self):
        acoustic = TeamMember.objects.create(team=self.base_x, user=get_user_model().objects.create_user(username="one_acoustic"))
        acoustic.functions.add(self.roles["acoustic"])
        result = plan_rotation(self.rule, [self.ebd, self.evening])
        rows = [row for item in result["events"] for row in item["rows"]]
        self.assertEqual(result["missing"], 0)
        self.assertEqual(len(rows), 17)
        self.assertEqual(sum(row["optional"] for row in rows), 1)
        self.assertTrue(all(row["repeat_day"] for row in rows if not row["optional"]))
        self.assertFalse(any(row["repeat_day"] for row in rows if row["optional"]))
        response = self.preview([self.ebd, self.evening])
        self.assertContains(response, "Também escalado neste dia")

    def test_month_workspace_opens_current_month_without_creating_events(self):
        response = self.client.get(reverse("painel:regular_program"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["month"], timezone.localdate().replace(day=1))
        self.assertContains(response, "Próximo mês")
        self.assertNotContains(response, "Consultar mês")
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_month_card_creates_only_one_selected_draft_and_returns_to_month(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        card = next(c for c in response.context["cards"] if c.get("can_create"))
        created = self.client.post(self.program_url(), {
            "action": "edit_slot", "slot": card["key"], "token": response.context["token"],
        })
        self.assertEqual(created.status_code, 302)
        self.assertEqual(Event.objects.exclude(regular_key="").count(), 1)
        event = Event.objects.get(regular_key=card["key"])
        self.assertFalse(event.is_published)
        self.assertFalse(event.assignments.exists())
        self.assertIn("montagem=1", created.url)
        detail = self.client.get(created.url.split("#")[0])
        self.assertContains(detail, "Voltar à escala do mês")
        self.assertNotContains(detail, "Gerar sugestão")
        self.assertEqual(detail.context["month_return_url"], self.program_url())
        self.assertContains(self.client.get(self.program_url()), "Editar escala")

    def test_month_card_rejects_slot_from_unmanaged_team(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        row = next(r for r in response.context["rows"] if not r["existing"] and self.worship.pk not in r["teams"])
        denied = self.client.post(self.program_url(), {
            "action": "edit_slot", "slot": row["key"], "token": response.context["token"],
        })
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_month_progress_counts_managed_required_roles_and_special_events(self):
        self.evening.regular_key = f"{self.sunday}:evening"
        self.evening.save()
        self.evening.additional_teams.add(self.base_x)
        EventAssignment.objects.create(event=self.evening, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        EventAssignment.objects.create(event=self.evening, member=self.vocal_members["contralto"], function=self.roles["contralto"], status=EventAssignment.Status.DECLINED)
        EventAssignment.objects.create(event=self.evening, member=self.x_members["guitar"], function=self.roles["guitar"])
        special = self.event(self.sunday, 14, self.worship, title="Congresso especial", event_type=Event.EventType.SPECIAL)
        self.client.force_login(self.leader)
        response = self.client.get(self.program_url())
        cards = response.context["cards"]
        card = next(c for c in cards if c.get("event") == self.evening)
        self.assertEqual((card["filled"], card["total"], card["completion"]), (1, 4, "Parcial"))
        self.assertTrue(any(c.get("event") == special for c in cards))
        self.assertEqual([c["start"] for c in cards], sorted(c["start"] for c in cards))
        self.assertContains(response, "Congresso especial")

    def test_month_context_survives_assignment_add_remove_and_publish(self):
        self.client.force_login(self.leader)
        self.ebd.regular_key = f"{self.sunday}:ebd"
        self.ebd.save()
        self.ebd.additional_teams.add(self.base_x)
        url = reverse("painel:event_detail", args=[self.ebd.pk])
        result = self.client.post(url + f"?equipe={self.worship.pk}&montagem=1", {
            "member": self.vocal_members["soprano"].pk, "function": self.roles["soprano"].pk, "notes": "",
        })
        self.assertEqual(result.status_code, 302)
        self.assertIn("montagem=1", result.url)
        self.assertIn("#adicionar-integrante", result.url)
        assignment = self.ebd.assignments.get()
        removed = self.client.post(reverse("painel:assignment_remove", args=[assignment.pk]), {
            "montagem": "1", "open_team": str(self.worship.pk),
        })
        self.assertEqual(removed.status_code, 302)
        self.assertIn("montagem=1", removed.url)
        self.assertIn("#adicionar-integrante", removed.url)
        review = self.client.get(self.program_url() + "&revisar=1")
        self.assertContains(review, "Revisar evento")
        self.assertNotContains(review, "Sugerir integrantes automaticamente")
        self.assertFalse(self.ebd.is_published)
        published = self.client.post(reverse("painel:event_publish", args=[self.ebd.pk]), {"montagem": "revisar"})
        self.assertEqual(published.status_code, 302)
        self.assertIn("montagem=revisar", published.url)
        self.ebd.refresh_from_db()
        self.assertTrue(self.ebd.is_published)
        self.assertFalse(any(c.get("event") == self.ebd for c in self.client.get(self.program_url() + "&revisar=1").context["review_cards"]))

    def test_month_creation_button_replaces_virtual_drafts(self):
        response = self.client.get(self.program_url())
        self.assertContains(response, "Criar cultos pendentes")
        self.assertNotContains(response, "Mostrar cultos a criar")
        self.assertNotContains(response, "A criar em rascunho")
        self.assertGreater(response.context["pending_count"], 0)
        self.assertTrue(any(c.get("event") == self.ebd for c in response.context["saved_cards"]))
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_empty_month_requires_explicit_creation_before_suggestions(self):
        Event.objects.filter(team__church=self.church).delete()
        response = self.client.get(self.program_url())
        self.assertContains(response, "Criar cultos (")
        self.assertNotContains(response, "Sugerir integrantes automaticamente")
        count = response.context["pending_count"]
        self.assertGreater(count, 0)
        # A stale/forged UI action cannot create the calendar indirectly.
        automatic = self.client.post(self.program_url(), {"action": "automatic", "token": response.context["token"]})
        self.assertRedirects(automatic, self.program_url(), fetch_redirect_response=False)
        self.assertFalse(Event.objects.exists())
        created = self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertRedirects(created, self.program_url(), fetch_redirect_response=False)
        self.assertEqual(Event.objects.count(), count)
        self.assertFalse(Event.objects.filter(is_published=True).exists())
        self.assertFalse(EventAssignment.objects.exists())
        page = self.client.get(self.program_url())
        self.assertContains(page, "Sugerir integrantes automaticamente", count=1)
        self.assertNotContains(page, "Criar cultos")

    def test_partial_month_suggestion_does_not_recreate_missing_service(self):
        Event.objects.filter(team__church=self.church).delete()
        response = self.client.get(self.program_url())
        self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        removed = Event.objects.filter(regular_key__endswith=":friday").first()
        key = removed.regular_key
        removed.delete()
        event = Event.objects.filter(regular_key__endswith=":ebd", team=self.worship).first()
        existing = EventAssignment.objects.create(event=event, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        response = self.client.get(self.program_url())
        self.assertEqual(response.context["pending_count"], 1)
        self.assertContains(response, "Criar cultos pendentes (1)")
        self.assertContains(response, "Sugerir integrantes automaticamente")
        result = self.client.post(self.program_url(), {"action": "automatic", "token": response.context["token"]})
        self.assertIn("regular=1&auto=1", result.url)
        preview = self.client.get(result.url)
        self.assertTrue(preview.context["token"])
        self.assertFalse(Event.objects.filter(regular_key=key).exists())
        self.assertTrue(EventAssignment.objects.filter(pk=existing.pk).exists())
        self.assertEqual(EventAssignment.objects.count(), 1)
        applied = self.client.post(result.url, {"action": "apply", "token": preview.context["token"]})
        self.assertRedirects(applied, self.program_url(), fetch_redirect_response=False)
        self.assertFalse(Event.objects.filter(regular_key=key).exists())
        self.assertTrue(EventAssignment.objects.filter(pk=existing.pk).exists())
        self.assertFalse(Event.objects.filter(is_published=True).exists())
        response = self.client.get(self.program_url())
        self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertEqual(Event.objects.filter(regular_key=key).count(), 1)
        self.assertTrue(EventAssignment.objects.filter(pk=existing.pk).exists())

    def test_suggestion_preview_uses_collapsed_events_and_save_above_list(self):
        response = self.preview([self.ebd, self.evening])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<details class="louvor-preview-event" name="louvor-rotation-events">', count=2)
        self.assertContains(response, "Salvar sugestões em rascunho", count=1)
        self.assertNotContains(response, "Voltar ao resumo")
        html = response.content.decode()
        self.assertLess(html.index("Salvar sugestões em rascunho"), html.index('class="louvor-preview-event"'))
        self.assertTrue(any(item["repeat_count"] for item in response.context["result"]["events"]))
        self.assertContains(response, "repetições no dia")
        self.assertFalse(EventAssignment.objects.exists())

    def test_create_services_permission_denied_for_regular_member(self):
        response = self.client.get(self.program_url())
        self.client.force_login(self.vocal_members["tenor"].user)
        denied = self.client.post(self.program_url(), {"action": "create_services", "token": response.context["token"]})
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(Event.objects.exclude(regular_key="").exists())

    def test_month_cleanup_deletes_only_empty_recurring_drafts_after_confirmation(self):
        from musicas.models import EventSong, Song
        from notificacoes.models import EventUpdateNotice
        empty = self.event(self.sunday, 13, self.worship, regular_key="empty-test:ebd")
        filled = self.event(self.sunday, 14, self.worship, regular_key="filled-test:ebd")
        repertoire = self.event(self.sunday, 15, self.worship, regular_key="song-test:ebd")
        published = self.event(self.sunday, 16, self.worship, regular_key="published-test:ebd", is_published=True)
        historical = self.event(self.sunday, 17, self.worship, regular_key="history-test:ebd")
        notes = self.event(self.sunday, 20, self.worship, regular_key="notes-test:ebd", notes="Preparação")
        special = self.event(self.sunday, 21, self.worship, event_type=Event.EventType.SPECIAL)
        outside = self.event((self.month + timedelta(days=32)).replace(day=1), 9, self.worship, regular_key="other-month:ebd")
        assignment = EventAssignment.objects.create(event=filled, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        song = Song.objects.create(team=self.worship, title="Repertório em andamento")
        item = EventSong.objects.create(event=repertoire, song=song, position=1)
        EventUpdateNotice.objects.create(event=historical, recipient=self.leader, kind=EventUpdateNotice.Kind.EVENT, message="Histórico")
        page = self.client.get(self.program_url())
        self.assertEqual([e.pk for e in page.context["empty_drafts"]], [empty.pk])
        self.assertContains(page, "Excluir rascunhos vazios")
        token = page.context["draft_token"]
        self.client.post(self.program_url(), {"action": "delete_empty_drafts", "draft_token": token})
        self.assertTrue(Event.objects.filter(pk=empty.pk).exists())
        response = self.client.post(self.program_url(), {"action": "delete_empty_drafts", "draft_token": token, "confirm_empty": "1"})
        self.assertRedirects(response, self.program_url(), fetch_redirect_response=False)
        self.assertFalse(Event.objects.filter(pk=empty.pk).exists())
        self.assertEqual(Event.objects.filter(pk__in=[e.pk for e in (filled, repertoire, published, historical, notes, special, outside)]).count(), 7)
        self.assertTrue(EventAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(EventSong.objects.filter(pk=item.pk).exists())
        self.assertTrue(Song.objects.filter(pk=song.pk).exists())

    def test_month_cleanup_rechecks_entire_selection_after_assignment_added(self):
        one = self.event(self.sunday, 13, self.worship, regular_key="empty-one:ebd")
        two = self.event(self.sunday, 14, self.worship, regular_key="empty-two:ebd")
        page = self.client.get(self.program_url())
        self.assertEqual({e.pk for e in page.context["empty_drafts"]}, {one.pk, two.pk})
        EventAssignment.objects.create(event=two, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        response = self.client.post(self.program_url(), {"action": "delete_empty_drafts", "draft_token": page.context["draft_token"], "confirm_empty": "1"}, follow=True)
        self.assertContains(response, "Nada foi excluído")
        self.assertEqual(Event.objects.filter(pk__in=[one.pk, two.pk]).count(), 2)

    def test_month_cleanup_respects_owner_permissions_and_signed_actor(self):
        owned = self.event(self.sunday, 13, self.worship, regular_key="owned:ebd")
        other = self.event(self.sunday, 14, self.base_x, regular_key="other:ebd")
        other.additional_teams.add(self.worship)
        admin_token = self.client.get(self.program_url()).context["draft_token"]
        self.client.force_login(self.leader)
        page = self.client.get(self.program_url())
        self.assertEqual([e.pk for e in page.context["empty_drafts"]], [owned.pk])
        self.assertFalse(next(c for c in page.context["saved_cards"] if c["event"] == other)["can_delete"])
        self.assertEqual(self.client.post(self.program_url(), {"action": "delete_empty_drafts", "draft_token": admin_token, "confirm_empty": "1"}).status_code, 400)
        self.assertEqual(Event.objects.filter(pk__in=[owned.pk, other.pk]).count(), 2)
        self.client.post(self.program_url(), {"action": "delete_empty_drafts", "draft_token": page.context["draft_token"], "confirm_empty": "1"})
        self.assertFalse(Event.objects.filter(pk=owned.pk).exists())
        self.assertTrue(Event.objects.filter(pk=other.pk).exists())

    def test_individual_draft_removal_returns_to_selected_month(self):
        self.client.force_login(self.leader)
        EventAssignment.objects.create(event=self.ebd, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        url = reverse("painel:event_remove", args=[self.ebd.pk])
        page = self.client.get(url + "?montagem=1")
        self.assertContains(page, "Confirmar exclusão")
        self.assertContains(page, 'name="montagem" value="1"')
        self.assertTrue(Event.objects.filter(pk=self.ebd.pk).exists())
        response = self.client.post(url, {"operation": "delete", "montagem": "1"})
        self.assertRedirects(response, self.program_url(), fetch_redirect_response=False)
        self.assertFalse(Event.objects.filter(pk=self.ebd.pk).exists())
        self.assertTrue(TeamMember.objects.filter(pk=self.vocal_members["soprano"].pk).exists())

    def test_prefers_different_minister_from_prior_sunday_across_month(self):
        first = self.month + timedelta(days=(6 - self.month.weekday()) % 7)
        target = self.event(first, 9, self.worship)
        previous = self.event(first - timedelta(days=7), 18, self.worship, is_published=True)
        original = self.vocal_members["minister"]
        alternative = TeamMember.objects.create(team=self.worship, user=get_user_model().objects.create_user(username="minister_alternate"))
        alternative.functions.add(self.roles["minister"])
        EventAssignment.objects.create(event=previous, member=original, function=self.roles["minister"])
        # Even a more-used alternative should take precedence over last Sunday.
        for days in (12, 13, 14):
            older = self.event(first - timedelta(days=days), 18, self.worship, is_published=True)
            EventAssignment.objects.create(event=older, member=alternative, function=self.roles["minister"])
        result = plan_rotation(self.rule, [target])
        row = next(row for row in result["events"][0]["rows"] if row["function"] == self.roles["minister"])
        self.assertEqual(row["member"].pk, alternative.pk)
        self.assertFalse(row["repeat_sunday"])
        self.assertEqual(result["missing"], 0)

    def test_alternates_minister_in_same_month_preview(self):
        alternative = TeamMember.objects.create(team=self.worship, user=get_user_model().objects.create_user(username="minister_alternate_batch"))
        alternative.functions.add(self.roles["minister"])
        result = plan_rotation(self.rule, [self.ebd, self.next_sunday])
        ministers = [row for item in result["events"] for row in item["rows"] if row["function"] == self.roles["minister"]]
        self.assertEqual(len(ministers), 2)
        self.assertEqual(len({row["member"].user_id for row in ministers}), 2)
        self.assertFalse(any(row["repeat_sunday"] for row in ministers))
        self.assertFalse(EventAssignment.objects.exists())

    def test_next_saved_sunday_and_required_repeat_warning(self):
        original = self.vocal_members["minister"]
        EventAssignment.objects.create(event=self.next_sunday, member=original, function=self.roles["minister"])
        result = plan_rotation(self.rule, [self.ebd])
        row = next(row for row in result["events"][0]["rows"] if row["function"] == self.roles["minister"])
        self.assertEqual(row["member"].pk, original.pk)
        self.assertTrue(row["repeat_sunday"])
        self.assertEqual(result["missing"], 0)
        response = self.preview([self.ebd])
        self.assertContains(response, "Domingos seguidos")
        alternative = TeamMember.objects.create(team=self.worship, user=get_user_model().objects.create_user(username="minister_next_alternate"))
        alternative.functions.add(self.roles["minister"])
        row = next(row for row in plan_rotation(self.rule, [self.ebd])["events"][0]["rows"] if row["function"] == self.roles["minister"])
        self.assertEqual(row["member"].pk, alternative.pk)
        self.assertFalse(row["repeat_sunday"])

    def test_configured_custom_minister_role_can_edit_published_repertoire(self):
        self.ebd.is_published = True
        self.ebd.save(update_fields=["is_published"])
        member = self.vocal_members["minister"]
        EventAssignment.objects.create(event=self.ebd, member=member, function=self.roles["minister"])
        self.client.force_login(member.user)
        response = self.client.get(reverse("painel:repertoire", args=[self.ebd.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])
        self.assertTrue(response.context["minister_editor"])

    def test_publish_empty_month_and_two_base_leader_can_fill_without_worship(self):
        from escalas.publication import church_calendar_events_for, own_assignments_for
        from equipe.permissions import teams_for
        Event.objects.all().delete()
        page = self.client.get(self.program_url())
        self.client.post(self.program_url(), {"action": "create_services", "token": page.context["token"]})
        page = self.client.get(self.program_url())
        self.assertContains(page, "Publicar cultos sem escala")
        ids = {event.pk for event in page.context["publishable_services"]}
        self.assertTrue(ids)
        self.assertEqual(self.client.post(self.program_url(), {"action": "publish_empty_services", "publish_token": page.context["publish_token"]}).status_code, 302)
        self.assertEqual(set(Event.objects.filter(is_published=True).values_list("pk", flat=True)), ids)
        self.assertFalse(EventAssignment.objects.exists())
        self.assertEqual(set(church_calendar_events_for(self.leader).values_list("pk", flat=True)), ids)
        base_leader = self.x_members["drums"].user
        TeamMember.objects.filter(user=base_leader, team=self.base_x).update(access_level="LEADER")
        TeamMember.objects.create(user=base_leader, team=self.base_y, access_level="LEADER")
        self.assertSetEqual(set(teams_for(base_leader, leaders_only=True)), {self.base_x, self.base_y})
        self.client.force_login(base_leader)
        page = self.client.get(self.program_url())
        self.assertContains(page, "Sugerir integrantes automaticamente")
        self.assertNotContains(page, "Publicar cultos sem escala")
        result = self.client.post(self.program_url(), {"action": "automatic", "token": page.context["token"]})
        preview = self.client.get(result.url)
        self.assertTrue(preview.context["includes_published"])
        self.assertTrue(preview.context["token"])
        self.assertFalse(EventAssignment.objects.exists())
        self.assertEqual(self.client.post(result.url, {"action": "apply", "token": preview.context["token"]}).status_code, 302)
        self.assertSetEqual(set(EventAssignment.objects.values_list("member__team_id", flat=True)), {self.base_x.pk, self.base_y.pk})
        self.assertFalse(EventAssignment.objects.filter(member__team=self.worship).exists())
        self.assertEqual(set(Event.objects.filter(is_published=True).values_list("pk", flat=True)), ids)
        self.assertTrue(own_assignments_for(self.x_members["guitar"].user).exists())
        event = Event.objects.filter(regular_key__endswith=":ebd").first()
        self.assertEqual(self.client.get(reverse("painel:smart_roster", args=[event.pk, self.worship.pk])).status_code, 404)

    def test_bulk_publish_is_scoped_and_rejects_stale_assignment(self):
        Event.objects.all().delete()
        page = self.client.get(self.program_url())
        self.client.post(self.program_url(), {"action": "create_services", "token": page.context["token"]})
        page = self.client.get(self.program_url())
        event = Event.objects.filter(regular_key__endswith=":ebd", team=self.worship).first()
        EventAssignment.objects.create(event=event, member=self.vocal_members["soprano"], function=self.roles["soprano"])
        self.client.post(self.program_url(), {"action": "publish_empty_services", "publish_token": page.context["publish_token"]})
        self.assertFalse(Event.objects.filter(is_published=True).exists())
        self.client.force_login(self.leader)
        page = self.client.get(self.program_url())
        self.assertTrue(page.context["publishable_services"])
        self.assertTrue(all(e.team_id == self.worship.pk and e.pk != event.pk for e in page.context["publishable_services"]))
        self.client.post(self.program_url(), {"action": "publish_empty_services", "publish_token": page.context["publish_token"]})
        self.assertFalse(Event.objects.filter(is_published=True).exclude(team=self.worship).exists())
        event.refresh_from_db()
        self.assertFalse(event.is_published)

    def test_published_regular_event_manual_and_single_suggestion(self):
        self.ebd.regular_key = "test:ebd"
        self.ebd.is_published = True
        self.ebd.save(update_fields=["regular_key", "is_published"])
        self.ebd.additional_teams.add(self.base_x)
        base_leader = self.x_members["drums"].user
        TeamMember.objects.filter(user=base_leader, team=self.base_x).update(access_level="LEADER")
        self.client.force_login(base_leader)
        detail = reverse("painel:event_detail", args=[self.ebd.pk])
        result = self.client.post(detail + f"?equipe={self.base_x.pk}", {
            "member": self.x_members["guitar"].pk, "function": self.roles["guitar"].pk,
        })
        self.assertEqual(result.status_code, 302)
        denied = self.client.post(detail, {"member": self.vocal_members["soprano"].pk, "function": self.roles["soprano"].pk})
        self.assertEqual(denied.status_code, 200)
        url = reverse("painel:smart_roster", args=[self.ebd.pk, self.base_x.pk])
        self.assertContains(self.client.get(detail), url)
        preview = self.client.post(url, {"action": "preview", f"role_{self.roles['drums'].pk}": 1})
        self.assertTrue(preview.context["token"])
        self.assertEqual(self.client.post(url, {"action": "apply", "token": preview.context["token"]}).status_code, 302)
        self.assertEqual(self.ebd.assignments.count(), 2)
        self.assertFalse(self.ebd.assignments.filter(member__team=self.worship).exists())

    def make_dual_leader(self):
        first = self.x_members["keys"]
        first.access_level = "LEADER"
        first.save()
        second = TeamMember.objects.create(user=first.user, team=self.base_y, access_level="LEADER")
        second.functions.add(self.roles["keys"])
        self.y_members["keys"].functions.clear()
        return first, second

    def test_leader_auto_only_in_original_base_in_all_planners(self):
        from equipe.permissions import teams_for
        from escalas.smart_roster import plan_roster
        from escalas.monthly_roster import plan_month
        first, second = self.make_dual_leader()
        self.assertEqual(set(teams_for(first.user, leaders_only=True)), {self.base_x, self.base_y})
        args = [self.base_y, [self.roles["keys"]], {self.roles["keys"].pk: 1}]
        self.next_sunday.additional_teams.add(self.base_y)
        self.assertEqual(plan_roster(self.next_sunday, *args)["rows"], [])
        self.assertEqual(plan_month([self.next_sunday], *args)["additions"], 0)
        result = plan_rotation(self.rule, [self.ebd, self.next_sunday])
        self.assertEqual([r["member"] for e in result["events"] for r in e["rows"]
                          if r["member"].user_id == first.user_id], [first])
        self.client.force_login(first.user)
        manual = reverse("painel:event_detail", args=[self.next_sunday.pk]) + f"?equipe={self.base_y.pk}"
        self.assertEqual(self.client.post(manual, {"member": second.pk, "function": self.roles["keys"].pk}).status_code, 302)
        self.assertTrue(self.next_sunday.assignments.filter(member=second).exists())

    def test_admin_changes_rotation_base_and_invalidates_preview(self):
        from escalas.leader_bases import excluded_leaders
        first, second = self.make_dual_leader()
        page = reverse("painel:member_manage", args=[first.user_id])
        url = reverse("painel:set_leader_base", args=[first.user_id, self.rule.pk])
        self.assertContains(self.client.get(page), "Base do rodízio automático")
        token = self.preview([self.ebd]).context["token"]
        self.assertEqual(self.client.post(url, {"base":self.foreign.pk}).status_code, 404)
        self.assertEqual(self.client.post(url, {"base":self.worship.pk}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(first.user)
        self.assertNotContains(self.client.get(page), "Salvar base")
        self.assertEqual(self.client.post(url, {"base":second.team_id}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.post(url, {"base":second.team_id}), page)
        self.assertTrue(AuditEntry.objects.filter(target_type="escalas.leaderbasepreference").exists())
        self.assertIn(first.user_id, excluded_leaders(self.base_x))
        self.assertNotIn(first.user_id, excluded_leaders(self.base_y))
        self.assertNotIn(first.user_id, excluded_leaders(self.worship))
        response = self.client.post(self.url(), {"action":"apply", "token":token})
        self.assertIn("mudou", response.context["error"])
        self.assertFalse(EventAssignment.objects.exists())
        self.assertEqual([r["member"] for e in plan_rotation(self.rule, [self.next_sunday])["events"]
                          for r in e["rows"] if r["member"].user_id == first.user_id], [second])

    def test_roles_follow_category_and_transfer_keeps_only_compatible_roles(self):
        keys = self.x_members["keys"]
        edit = reverse("painel:member_edit", args=[keys.pk])
        form = self.client.get(edit).context["form"]
        self.assertSetEqual(set(form.fields["functions"].queryset.values_list("category", flat=True)), {"INSTRUMENT"})
        form = self.client.get(reverse("painel:member_create", args=[self.worship.pk])).context["form"]
        self.assertSetEqual(set(form.fields["functions"].queryset.values_list("category", flat=True)), {"VOCAL", "MINISTRY"})
        payload = {"is_active":"on", "access_level":"MEMBER", "functions":[self.roles["minister"].pk]}
        self.assertIn("functions", self.client.post(edit, payload).context["form"].errors)
        self.assertEqual(list(keys.functions.all()), [self.roles["keys"]])
        link = reverse("painel:member_link", args=[keys.pk])
        self.assertEqual(self.client.post(link, {"destination": self.worship.pk, "confirm":"on"}).status_code, 302)
        self.assertFalse(TeamMember.objects.get(user=keys.user, team=self.worship).functions.exists())

    def test_instrument_rotation_includes_prior_suggestions_and_does_not_drop_slots(self):
        a, b = self.x_members["guitar"], self.x_members["keys"]
        a.functions.add(self.roles["keys"])
        b.functions.add(self.roles["guitar"])
        result = plan_rotation(self.rule, [self.friday_event, self.ebd])
        for member in (a, b):
            roles = [row["function"] for item in result["events"] for row in item["rows"] if row["member"] == member]
            self.assertCountEqual(roles, [self.roles["keys"], self.roles["guitar"]])
        self.assertEqual(result["missing"], 0)
        self.assertFalse(EventAssignment.objects.exists())

    def test_uneven_instrument_pools_do_not_force_the_same_instrument(self):
        # Both versatile musicians are available and a third can only play keys.
        # Even with more keys candidates, distribute guitar between the first two.
        a, b = self.x_members["guitar"], self.x_members["keys"]
        a.functions.add(self.roles["keys"])
        b.functions.add(self.roles["guitar"])
        extra = TeamMember.objects.create(team=self.base_x, user=get_user_model().objects.create_user(username="zz_extra"))
        extra.functions.add(self.roles["keys"])
        for offset in (1, 2):
            prior = self.event(self.friday - timedelta(days=offset), 18, self.base_x)
            EventAssignment.objects.create(event=prior, member=extra, function=self.roles["keys"])
        result = plan_rotation(self.rule, [self.friday_event, self.ebd])
        self.assertEqual(result["missing"], 0)
        for member in (a, b):
            self.assertCountEqual([row["function"] for e in result["events"] for row in e["rows"]
                                   if row["member"] == member], [self.roles["guitar"], self.roles["keys"]])

    def test_oldest_membership_beats_initial_week_and_wrong_roles_are_not_auto_selected(self):
        from escalas.leader_bases import excluded_leaders
        first, second = self.make_dual_leader()
        TeamMember.objects.filter(pk=second.pk).update(created_at=first.created_at - timedelta(days=3))
        self.assertIn(first.user_id, excluded_leaders(self.base_x))
        self.assertNotIn(first.user_id, excluded_leaders(self.base_y))
        wrong = self.roles["minister"]
        first.functions.add(wrong)
        self.ebd.additional_teams.add(self.base_x)
        url = reverse("painel:event_detail", args=[self.ebd.pk]) + f"?equipe={self.base_x.pk}"
        invalid = self.client.post(url, {"member": first.pk, "function": wrong.pk})
        self.assertIn("function", invalid.context["form"].errors)
        self.assertFalse(self.ebd.assignments.exists())
        edit = reverse("painel:member_edit", args=[first.pk])
        payload = {"access_level":"LEADER", "is_active":"on", "functions":[self.roles["keys"].pk]}
        self.assertEqual(self.client.post(edit, payload).status_code, 302)
        self.assertTrue(first.functions.filter(pk=wrong.pk).exists())
        self.assertEqual(self.client.post(edit, dict(payload, remove_legacy="on")).status_code, 302)
        self.assertFalse(first.functions.filter(pk=wrong.pk).exists())

    def test_invitation_leaves_all_roles_to_membership_management(self):
        from usuarios.models import TeamInvitation
        from django.core import mail
        url = reverse("painel:invitation_list")
        self.assertEqual(list(self.client.get(url).context["form"].fields), ["team", "email"])
        for team in (self.base_x, self.base_y, self.worship, self.special):
            with self.subTest(team=team):
                result = self.client.post(url, {"team": team.pk, "email": f"guest{team.pk}@example.org",
                                                "functions": [self.roles["keys"].pk, self.roles["minister"].pk]})
                self.assertEqual(result.status_code, 302)
                self.assertFalse(TeamInvitation.objects.get(team=team).functions.exists())
        self.assertEqual(len(mail.outbox), 4)

    def test_calendar_does_not_filter_by_leaders_automatic_base(self):
        first, second = self.make_dual_leader()
        self.ebd.additional_teams.add(self.base_x)
        self.evening.additional_teams.add(self.base_y)
        Event.objects.filter(pk__in=[self.ebd.pk, self.evening.pk]).update(is_published=True)
        self.next_sunday.additional_teams.add(self.base_x, self.base_y)
        url = reverse("painel:calendar_view")
        query = {"mes":self.month.strftime("%Y-%m"), "dia":self.sunday.isoformat()}
        for base in (first, second):
            self.client.force_login(self.admin)
            change = reverse("painel:set_leader_base", args=[first.user_id, self.rule.pk])
            self.assertEqual(self.client.post(change, {"base":base.team_id}).status_code, 302)
            self.client.force_login(first.user)
            page = self.client.get(url, query)
            self.assertEqual(page.context["selected_events"], [self.ebd, self.evening])
            self.assertContains(page, "Rascunhos (1)")
            drafts = self.client.get(url, {"modo":"rascunhos"})
            self.assertEqual(list(drafts.context["page_obj"]), [self.next_sunday])

    def test_old_first_ebd_preserves_published_links_and_only_suggests_base(self):
        from escalas.smart_roster import eligible_members
        Event.objects.filter(team__church=self.church).delete()
        page = self.client.get(self.program_url())
        row = next(r for r in page.context["rows"] if r["communion"] and r["key"].endswith(":ebd"))
        base = Team.objects.get(pk=row["teams"][0])
        old = self.event(row["start"].date(), 9, self.worship, title="Escola Bíblica",
                         regular_key=row["key"], is_communion=True, is_published=True)
        old.additional_teams.add(base)
        singer = EventAssignment.objects.create(event=old, member=self.vocal_members["tenor"],
                                                function=self.rule.tenor, status="CONFIRMED")
        page = self.client.get(self.program_url())
        self.assertNotContains(page, "Esta EBD foi criada com Louvor")
        self.assertEqual(page.context["saved_cards"][0]["team_names"], base.name)
        detail = self.client.get(reverse("painel:event_detail", args=[old.pk]))
        self.assertContains(detail, singer.member.user.username)
        self.assertEqual(page.context["saved_cards"][0]["total"], 4)
        self.assertTrue(page.context["can_suggest"])
        self.assertFalse(eligible_members(old, self.worship).exists())
        url = self.url()+"&regular=1&auto=1"
        preview = self.client.get(url)
        self.assertEqual(preview.context["result"]["additions"], 4)
        applied = self.client.post(url, {"action": "apply", "token": preview.context["token"]})
        self.assertEqual(applied.status_code, 302)
        old.refresh_from_db()
        singer.refresh_from_db()
        self.assertEqual(singer.status, "CONFIRMED")
        self.assertEqual(set(old.participating_teams), {self.worship, base})
        self.assertTrue(old.is_published)
        self.assertEqual(old.assignments.filter(member__team=base).count(), 4)
        self.assertEqual(old.assignments.filter(member__team=self.worship).count(), 1)

    def test_youth_program_legacy_settings_custom_time_and_existing_guest_service(self):
        self.rule.program_settings = {"ebd_start": "09:30"}
        self.rule.save(update_fields=["program_settings"])
        def youth():
            return next(r for r in self.client.get(self.program_url()).context["rows"]
                        if r["key"].endswith(":youth"))
        self.assertEqual(youth()["start"].time(), time(19))
        data = self.program_data()
        data.update(youth_title="Culto dos jovens", youth_start="19:30", youth_end="19:00")
        self.assertIn("youth_end", self.client.post(self.recurring_settings_url(), data).context["form"].errors)
        data["youth_end"] = "21:30"
        self.assertEqual(self.client.post(self.recurring_settings_url(), data).status_code, 302)
        old = {k: v for k, v in data.items() if not k.startswith("youth_")}
        self.assertEqual(self.client.post(self.recurring_settings_url(), old).status_code, 302)
        row = youth()
        self.assertEqual((row["title"], row["start"].time()), ("Culto dos jovens", time(19, 30)))
        guest = self.event(row["start"].date(), 19, self.special, event_type="SPECIAL")
        self.assertEqual(youth()["existing"], guest)
        page = self.client.get(self.program_url())
        response = self.client.post(self.program_url(), {"action": "create_services", "token": page.context["token"]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Event.objects.filter(regular_key=row["key"]).exists())
        self.assertTrue(Event.objects.filter(pk=guest.pk).exists())

    def test_monthly_roster_respects_time_of_day(self):
        self.ebd.additional_teams.add(self.base_x)
        self.evening.additional_teams.add(self.base_x)
        member = self.x_members["keys"]
        Unavailability.objects.create(member=member, shift="MORNING", team_only=True,
                                      start_date=self.sunday, end_date=self.sunday)
        plan = plan_rotation(self.rule, [self.ebd, self.evening])
        assigned = [item["event"] for item in plan["events"]
                    if any(r["member"] == member for r in item["rows"])]
        self.assertEqual(assigned, [self.evening])

    def test_youth_guest_replaces_only_one_team_before_publication(self):
        page = self.client.get(self.program_url())
        youth = next(r for r in page.context["rows"] if r["key"].endswith(":youth"))
        response = self.client.post(self.program_url(), {
            "action": "edit_slot", "token": page.context["token"], "slot": youth["key"],
        })
        self.assertEqual(response.status_code, 302)
        event = Event.objects.get(regular_key=youth["key"])
        url = self.url()+"&regular=1&auto=1"
        preview = self.client.get(url)
        self.assertEqual(self.client.post(url, {"action": "apply", "token": preview.context["token"]}).status_code, 302)
        self.assertEqual(event.assignments.count(), 8)
        base_ids = set(event.assignments.exclude(member__team=self.worship).values_list("pk", flat=True))
        self.client.force_login(self.leader)
        def remove(pk):
            return self.client.post(reverse("painel:assignment_remove", args=[pk]), {"montagem": "revisar"})
        self.assertEqual(remove(min(base_ids)).status_code, 404)
        for slot in list(event.assignments.filter(member__team=self.worship)):
            self.assertEqual(remove(slot.pk).status_code, 302)
        self.assertEqual(self.client.post(reverse("painel:event_publish", args=[event.pk]),
                                          {"montagem": "revisar"}).status_code, 302)
        event.refresh_from_db()
        self.assertTrue(event.is_published)
        self.assertSetEqual(set(event.assignments.values_list("pk", flat=True)), base_ids)

    def test_guest_team_never_refills_on_repeat_and_does_not_change_the_next_service(self):
        from escalas.smart_roster import plan_roster

        self.evening.regular_key = f"{self.sunday}:evening"
        self.evening.save()
        self.evening.additional_teams.add(self.base_x)
        self.next_sunday.additional_teams.add(self.base_y)
        self.next_sunday.regular_key = f"{self.sunday+timedelta(days=7)}:evening"
        self.next_sunday.save()
        url = self.url()+"&regular=1&auto=1"
        previous = self.client.get(url).context["token"]
        guest_url = reverse("painel:event_guest_team", args=[self.evening.pk, self.worship.pk])
        self.assertEqual(self.client.post(guest_url, {"action":"mark"}).status_code, 302)
        self.client.post(url, {"action": "apply", "token": previous})
        self.assertFalse(EventAssignment.objects.exists())
        month = self.client.get(self.program_url())
        cards = {c["event"].pk: c for c in month.context["saved_cards"]}
        self.assertEqual(cards[self.evening.pk]["team_names"], "Equipe de louvor convidada / Base X")
        self.assertEqual(cards[self.evening.pk]["total"], 4)
        self.assertEqual(cards[self.next_sunday.pk]["total"], 8)
        self.assertNotIn(self.evening, month.context["empty_drafts"])
        preview = self.client.get(url)
        plan = preview.context["result"]
        self.assertEqual(plan["missing"], 0)
        self.assertEqual(plan["additions"], 12)
        self.assertEqual(self.client.post(url, {"action":"apply", "token":preview.context["token"]}).status_code, 302)
        self.assertEqual(self.evening.assignments.count(), 4)
        self.assertFalse(self.evening.assignments.exclude(member__team=self.base_x).exists())
        self.assertEqual(self.next_sunday.assignments.filter(member__team=self.worship).count(), 4)
        self.assertEqual(self.client.get(url).context["result"]["additions"], 0)
        single = plan_roster(self.evening, self.worship, [self.rule.tenor], {self.rule.tenor.pk: 1})
        self.assertEqual(single, {"rows": [], "missing": 0, "summary": []})
        self.assertFalse(self.client.get(self.program_url()).context["can_suggest"])
        self.client.post(guest_url, {"action":"unmark"})
        self.assertEqual(self.client.get(url).context["result"]["additions"], 4)
        self.assertEqual(self.evening.assignments.count(), 4)

    def test_guest_labels_follow_the_rotation_and_revert_when_unmarked(self):
        self.worship.name = "Grupo de Louvor"
        self.worship.save()
        self.base_y.name = "Instrumental"
        self.base_y.save()
        for base in (self.base_x, self.base_y):
            with self.subTest(team=base.name):
                event = self.event(self.friday + timedelta(days=1), 19, self.worship,
                                   title="Culto Geral de Jovens", is_published=True)
                event.additional_teams.add(base)
                event.guest_teams.add(base)
                self.assertEqual(event.team_names, "Grupo de Louvor / Base convidada")
                self.assertEqual(event.primary_team_label, "Grupo de Louvor")
                event.guest_teams.add(self.worship)
                self.assertEqual(event.team_names, "Equipe de louvor convidada / Base convidada")
                self.assertEqual(event.primary_team_label, "Equipe de louvor convidada")
                event.guest_teams.remove(base)
                self.assertEqual(event.team_names, f"Equipe de louvor convidada / {base.name}")
                event.guest_teams.clear()
                self.assertEqual(event.team_names, f"Grupo de Louvor / {base.name}")

    def test_guest_labels_match_in_event_repertoire_and_group_message(self):
        from painel.event_coordination import share_message

        event = self.event(self.friday + timedelta(days=1), 19, self.worship,
                           title="Culto Geral de Jovens", is_published=True)
        event.additional_teams.add(self.base_x)
        event.guest_teams.add(self.worship, self.base_x)
        both = "Equipe de louvor convidada / Base convidada"
        detail = reverse("painel:event_detail", args=[event.pk])
        self.assertContains(self.client.get(detail), both)
        self.assertContains(self.client.get(reverse("painel:repertoire", args=[event.pk])), both)
        self.client.force_login(self.vocal_members["tenor"].user)
        member_page = self.client.get(detail)
        self.assertContains(member_page, both)
        self.assertNotContains(member_page, "Base X")
        message = share_message(event, [], [], "https://example.org")
        self.assertIn("*Equipe de louvor convidada*", message)
        self.assertIn("*Base convidada*", message)
        self.assertNotIn("Base X", message)
        self.assertNotIn("Equipe convidada", message)

    def test_team_labels_batch_and_preserve_independent_groups(self):
        for event in (self.evening, self.next_sunday):
            event.additional_teams.add(self.special)
            event.guest_teams.add(self.special, self.worship)
        events = list(Event.objects.filter(pk__in=[self.evening.pk, self.next_sunday.pk]).with_team_labels())
        with self.assertNumQueries(0):
            for event in events:
                self.assertEqual(event.team_names, "Equipe de louvor convidada / Congresso (convidada)")
                self.assertEqual(event.primary_team_label, "Equipe de louvor convidada")

    def test_base_guest_and_both_guests_do_not_produce_instrument_vacancies(self):
        self.evening.additional_teams.add(self.base_x)
        self.evening.regular_key = f"{self.sunday}:evening"
        self.evening.save()
        self.evening.guest_teams.add(self.base_x)
        url = self.url()+"&regular=1&auto=1"
        result = self.client.get(url).context["result"]
        self.assertEqual(result["missing"], 0)
        self.assertEqual(result["additions"], 4)
        self.assertTrue(all(row["team"] == self.worship for row in result["events"][0]["summary"]))
        self.evening.guest_teams.add(self.worship)
        self.assertFalse(self.client.get(url).context["has_events"])
        self.assertFalse(self.client.get(self.program_url()).context["can_suggest"])
        result = plan_rotation(self.rule, [self.evening])
        self.assertEqual((result["additions"], result["missing"], result["changes"]), (0, 0, 0))
        self.assertEqual(result["events"][0]["summary"], [])
        self.assertEqual(set(self.evening.participating_teams), {self.worship, self.base_x})

    def test_first_ebd_with_guest_base_cannot_add_worship_or_another_base(self):
        Event.objects.filter(team__church=self.church).delete()
        page = self.client.get(self.program_url())
        row = next(r for r in page.context["rows"] if r["communion"] and r["key"].endswith(":ebd"))
        self.client.post(self.program_url(), {"action": "edit_slot", "slot": row["key"], "token": page.context["token"]})
        event = Event.objects.get(regular_key=row["key"])
        event.guest_teams.add(event.team)
        month = self.client.get(self.program_url())
        self.assertFalse(month.context["can_suggest"])
        self.assertNotIn("total", month.context["saved_cards"][0])
        self.assertEqual(plan_rotation(self.rule, [event])["additions"], 0)
        self.assertFalse(event.additional_teams.exists())

    def test_published_first_ebd_label_uses_only_the_scheduled_base_across_agenda(self):
        from painel.event_coordination import share_message
        from painel.event_reuse import ReuseSourceForm
        Event.objects.filter(team__church=self.church).delete()
        self.worship.name = "Grupo de Louvor"
        self.worship.save()
        for base in (self.base_y, self.base_x):
            with self.subTest(base=base.name):
                day = self.month + timedelta(days=(6-self.month.weekday()) % 7)
                self.rule.anchor_monday = week_start(day) - timedelta(days=7 if base == self.base_y else 0)
                self.rule.save()
                old = self.event(day, 9, self.worship, regular_key=f"{day}:ebd", is_communion=True,
                                 is_published=True, title="EBD")
                old.additional_teams.add(base)
                page = self.client.get(self.program_url())
                card = page.context["saved_cards"][0]
                self.assertEqual((card["team_names"], card["filled"], card["total"]), (base.name, 0, 4))
                self.assertContains(page, f"09:00–11:00 · {base.name}")
                self.assertNotContains(page, "Esta EBD foi criada com Louvor")
                self.assertNotContains(page, "Grupo de Louvor /")
                url = reverse("painel:event_detail", args=[old.pk])
                detail = self.client.get(url)
                self.assertEqual([g["team"] for g in detail.context["groups"]], [base])
                self.assertNotContains(detail, f'id="equipe-{self.worship.pk}"')
                self.assertContains(detail, f'id="equipe-{base.pk}"')
                self.assertTrue(ReuseSourceForm.event_label(old).endswith(base.name))
                self.assertNotIn(self.worship.name, share_message(old, [], [], "https://example.org"))
                old.guest_teams.add(base)
                self.assertEqual(old.team_names, "Base convidada")
                self.assertEqual(old.primary_team_label, "Base convidada")
                self.assertNotIn("total", self.client.get(self.program_url()).context["saved_cards"][0])
                self.client.force_login(self.vocal_members["tenor"].user)
                calendar = self.client.get(reverse("painel:calendar_view"),
                                           {"mes":day.strftime("%Y-%m"), "dia":day.isoformat()})
                self.assertContains(calendar, "Base convidada")
                self.assertNotContains(calendar, "Grupo de Louvor /")
                self.assertNotContains(self.client.get(url), self.worship.name)
                self.client.force_login(self.admin)
                old.refresh_from_db()
                self.assertEqual(set(old.participating_teams), {self.worship, base})
                self.assertTrue(old.is_published)
                old.delete()

    def test_first_ebd_label_does_not_hide_other_events_or_custom_teams(self):
        day = self.month + timedelta(days=(6-self.month.weekday()) % 7)
        for when, hour, key in ((day, 18, "evening"), (day+timedelta(days=7), 9, "ebd"),
                                (day, 9, "other")):
            event = self.event(when, hour, self.worship, regular_key=f"{when}:{key}")
            event.additional_teams.add(self.base_y)
            self.assertEqual(event.team_names, "Louvor / Base Y")
        special = self.event(day, 9, self.worship, regular_key=f"{day}:ebd", is_communion=True)
        special.additional_teams.add(self.special)
        self.assertEqual(special.team_names, "Louvor / Congresso")
        special.additional_teams.add(self.base_x)
        self.assertIn("Louvor", special.team_names)
        self.assertIn("Congresso", special.team_names)

    def test_old_ebd_and_friday_skip_rehearsal_in_forms_cards_and_conflicts(self):
        for event, slot in ((self.ebd, "ebd"), (self.friday_event, "friday")):
            with self.subTest(slot=slot):
                day = timezone.localdate(event.start_at)
                event.regular_key = f"{day}:{slot}"
                event.rehearsal_start_at = event.start_at - timedelta(hours=1)
                event.is_published = True
                event.save()
                link = self.vocal_members["tenor"]
                assigned = EventAssignment.objects.create(event=event, member=link, function=self.roles["tenor"])
                self.assertEqual(event.arrival_at, event.start_at)
                self.assertIsNone(event.effective_rehearsal)
                before = self.event(day, timezone.localtime(event.start_at).hour-2, self.base_x, event_type="SPECIAL")
                self.assertFalse(EventAssignment.overlapping(before).filter(pk=assigned.pk).exists())
                before.end_at += timedelta(minutes=1)
                self.assertTrue(EventAssignment.overlapping(before).filter(pk=assigned.pk).exists())
                url = reverse("painel:event_edit", args=[event.pk])
                edit = self.client.get(url)
                self.assertNotContains(edit, 'name="rehearsal_start_at"')
                self.assertNotContains(edit, 'id="suggest-rehearsal"')
                detail = self.client.get(reverse("painel:event_detail", args=[event.pk]))
                self.assertNotContains(detail, "Ensaio:")
                calendar = self.client.get(reverse("painel:calendar_view"), {"mes": f"{day:%Y-%m}", "dia": day})
                self.assertNotContains(calendar, "Ensaio:")
                page = self.client.get(self.program_url())
                card = next(c for c in page.context["saved_cards"] if c["event"].pk == event.pk)
                self.assertIsNone(card["rehearsal"])
                event.refresh_from_db()
                self.assertIsNotNone(event.rehearsal_start_at)
                self.assertTrue(event.assignments.filter(pk=assigned.pk).exists())

    def test_manually_created_friday_and_ebd_ignore_submitted_rehearsal(self):
        for day, hour, title, expected in (
            (self.friday, 19, "Culto local", False),
            (self.sunday, 9, "EBD especial", False),
            (self.sunday, 9, "Escola Bíblica Dominical", False),
            (self.sunday, 18, "Culto da noite", True),
            (self.sunday-timedelta(days=1), 19, "Culto Geral de Jovens", True),
        ):
            with self.subTest(title=title):
                data = {"title": title, "team": self.worship.pk, "event_type": "SERVICE",
                        "start_at": f"{day}T{hour:02}:00", "end_at": f"{day}T{hour+2:02}:00",
                        "rehearsal_start_at": f"{day}T{hour-1:02}:00"}
                result = self.client.post(reverse("painel:event_create"), data)
                self.assertEqual(result.status_code, 302)
                event = Event.objects.get(title=title)
                self.assertEqual(bool(event.rehearsal_start_at), expected)
                event.rehearsal_start_at = event.start_at - timedelta(hours=1)
                event.save()
                self.assertEqual(Event.objects.filter(Event.arrives_before(event.start_at), pk=event.pk).exists(), expected)
                self.assertEqual(bool(event.effective_rehearsal), expected)

    def test_youth_and_special_calendar_categories_and_communion_priority(self):
        from painel.calendar_views import event_kind
        day = self.sunday - timedelta(days=1)
        youth = self.event(day, 19, self.base_x, title="Novo título", regular_key=f"{day}:youth", is_published=True)
        other = self.event(day, 13, self.base_x, title="Culto de aniversário", is_published=True)
        self.assertEqual(event_kind(youth), "youth")
        self.assertEqual(event_kind(other), "special")
        self.assertEqual(event_kind(self.event(day, 10, self.base_x, title="Culto Geral de Jovens")), "youth")
        self.assertEqual(event_kind(self.event(day, 12, self.base_x, event_type="SPECIAL")), "special")
        self.assertEqual(event_kind(self.event(day, 12, self.base_x, event_type="REHEARSAL")), "rehearsal")
        self.evening.regular_key = f"{self.sunday}:evening"
        self.assertEqual(event_kind(self.evening), "service")
        youth.is_communion = True
        self.assertEqual(event_kind(youth), "communion")
        self.client.force_login(self.vocal_members["tenor"].user)
        result = self.client.get(reverse("painel:calendar_view"), {"mes": f"{day:%Y-%m}", "dia": day})
        self.assertContains(result, 'calendar-event-bar youth')
        self.assertContains(result, 'calendar-event-bar special')
        self.assertContains(result, "Especial, Jovens")
        self.assertContains(result, 'calendar-dot youth', count=2)
        self.assertEqual([e.pk for e in result.context["selected_events"]], [other.pk, youth.pk])

    def test_youth_rehearsal_must_fit_and_not_overwrite_a_prior_event(self):
        data = self.program_data()
        data.update(youth_start="00:30", rehearsal_minutes=60)
        response = self.client.post(self.recurring_settings_url(), data)
        self.assertIn("rehearsal_minutes", response.context["form"].errors)
        row = next(r for r in self.client.get(self.program_url()).context["rows"] if r["key"].endswith(":youth"))
        other = self.event(row["start"].date(), 17, self.special, event_type="SPECIAL")
        page = self.client.get(self.program_url())
        self.assertEqual(next(r["existing"] for r in page.context["rows"] if r["key"] == row["key"]), other)
        self.client.post(self.program_url(), {"action": "create_services", "token": page.context["token"]})
        self.assertFalse(Event.objects.filter(regular_key=row["key"]).exists())

    def test_changing_legacy_ebd_to_special_does_not_restore_hidden_time(self):
        self.ebd.regular_key = f"{self.sunday}:ebd"
        self.ebd.rehearsal_start_at = self.ebd.start_at - timedelta(hours=1)
        self.ebd.save()
        response = self.client.post(reverse("painel:event_edit", args=[self.ebd.pk]), {
            "title": "Conferência", "event_type": "SPECIAL", "team": self.worship.pk,
            "start_at": f"{self.sunday}T08:00", "end_at": f"{self.sunday}T11:00",
        })
        self.assertEqual(response.status_code, 302)
        self.ebd.refresh_from_db()
        self.assertEqual(self.ebd.event_type, "SPECIAL")
        self.assertIsNone(self.ebd.rehearsal_start_at)
