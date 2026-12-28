from datetime import datetime, time, timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from escalas.smart_roster import plan_roster
from igrejas.models import Church


class RecurringAvailabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja recorrência")
        cls.team = Team.objects.create(church=church, name="Louvor")
        users = get_user_model().objects
        cls.user = users.create_user(username="weekly_member")
        cls.other = users.create_user(username="weekly_other")
        cls.link = TeamMember.objects.create(team=cls.team, user=cls.user)
        cls.other_link = TeamMember.objects.create(team=cls.team, user=cls.other)
        cls.function = MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        cls.link.functions.add(cls.function)
        cls.day = timezone.localdate() + timedelta(days=3)
        cls.url = reverse("painel:availability_list")

    def setUp(self):
        self.client.force_login(self.user)

    def submit(self, **overrides):
        data = {"member": self.link.pk, "start_date": self.day.isoformat(),
                "end_date": (self.day+timedelta(days=14)).isoformat(),
                "weekdays": [str(self.day.weekday())]}
        data.update(overrides)
        return self.client.post(self.url, data)

    def event_on(self, day, published=False):
        start = timezone.make_aware(datetime.combine(day, time(19)))
        return Event.objects.create(team=self.team, title="Culto", event_type="SERVICE",
                                    start_at=start, end_at=start+timedelta(hours=2), is_published=published)

    def test_weekly_inclusive_dates_and_group(self):
        self.assertEqual(self.submit().status_code, 302)
        rows = list(self.link.unavailabilities.order_by("start_date"))
        self.assertEqual([r.start_date for r in rows], [self.day+timedelta(days=i) for i in (0,7,14)])
        self.assertTrue(all(r.start_date == r.end_date and r.series_id == rows[0].series_id for r in rows))
        self.assertIsNotNone(rows[0].series_id)
        page = self.client.get(self.url)
        self.assertContains(page, "Indisponibilidade semanal")
        self.assertEqual(len(page.context["recurring_groups"]), 1)

    def test_multiple_weekdays_and_normal_period(self):
        self.assertEqual(self.submit(weekdays=[str(self.day.weekday()), str((self.day.weekday()+1)%7)]).status_code, 302)
        self.assertEqual(self.link.unavailabilities.count(), 5)
        next_day = self.day+timedelta(days=30)
        self.assertEqual(self.submit(start_date=next_day.isoformat(), end_date=(next_day+timedelta(days=2)).isoformat(), weekdays=[]).status_code, 302)
        ordinary = self.link.unavailabilities.get(series_id__isnull=True)
        self.assertEqual(ordinary.end_date-ordinary.start_date, timedelta(days=2))

    def test_invalid_dates_and_limit(self):
        for data in ({"weekdays": ["7"]}, {"end_date": (self.day+timedelta(days=366)).isoformat()},
                     {"end_date": self.day.isoformat(), "weekdays": [str((self.day.weekday()+1)%7)]},
                     {"start_date": (timezone.localdate()-timedelta(days=1)).isoformat()}):
            response = self.submit(**data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(self.link.unavailabilities.exists())

    def test_no_partial_insert_when_one_date_overlaps(self):
        day = self.day+timedelta(days=7)
        existing = Unavailability.objects.create(member=self.link, start_date=day, end_date=day)
        response = self.submit()
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(list(self.link.unavailabilities.all()), [existing])

    def test_published_assignments_conflict_only_on_selected_days(self):
        other_day = self.event_on(self.day+timedelta(days=1), published=True)
        EventAssignment.objects.create(event=other_day, member=self.link, function=self.function)
        self.assertEqual(self.submit().status_code, 302)
        self.link.unavailabilities.all().delete()
        selected_day = self.event_on(self.day+timedelta(days=7), published=True)
        assignment = EventAssignment.objects.create(event=selected_day, member=self.link, function=self.function)
        response = self.submit()
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(self.link.unavailabilities.exists())
        assignment.status = EventAssignment.Status.DECLINED
        assignment.save(update_fields=["status"])
        self.assertEqual(self.submit().status_code, 302)

    def test_series_and_single_removal_preserve_past_and_other_series(self):
        self.submit()
        rows = list(self.link.unavailabilities.order_by("start_date"))
        old_day = self.day-timedelta(days=14)
        if old_day >= timezone.localdate():
            old_day = timezone.localdate()-timedelta(days=1)
        past = Unavailability.objects.create(member=self.link, start_date=old_day, end_date=old_day, series_id=rows[0].series_id)
        another = Unavailability.objects.create(member=self.link, start_date=self.day+timedelta(days=2), end_date=self.day+timedelta(days=2), series_id=uuid4())
        remove = lambda row: reverse("painel:availability_remove", args=[row.pk])
        self.assertEqual(self.client.post(remove(rows[0]), {"scope": "single"}).status_code, 302)
        self.assertFalse(Unavailability.objects.filter(pk=rows[0].pk).exists())
        self.assertEqual(self.client.post(remove(rows[1]), {"scope": "series"}).status_code, 302)
        self.assertEqual(set(self.link.unavailabilities.values_list("pk", flat=True)), {past.pk, another.pk})

    def test_other_membership_and_csrf_are_protected(self):
        self.assertTrue(self.submit(member=self.other_link.pk).context["form"].errors)
        self.submit()
        row = self.link.unavailabilities.first()
        url = reverse("painel:availability_remove", args=[row.pk])
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, {"scope": "series"}).status_code, 404)
        self.assertEqual(self.link.unavailabilities.count(), 3)
        checked = Client(enforce_csrf_checks=True)
        checked.force_login(self.user)
        self.assertEqual(checked.post(url, {"scope": "series"}).status_code, 403)
        self.assertEqual(checked.get(url).status_code, 405)

    def test_roster_respects_recurring_dates(self):
        self.submit()
        on_day = self.event_on(self.day+timedelta(days=7))
        off_day = self.event_on(self.day+timedelta(days=8))
        self.assertEqual(plan_roster(on_day, self.team, [self.function], {self.function.pk: 1})["missing"], 1)
        plan = plan_roster(off_day, self.team, [self.function], {self.function.pk: 1})
        self.assertEqual(plan["rows"][0]["member"].pk, self.link.pk)

    def test_single_morning_only_blocks_morning_in_manual_and_automatic_rosters(self):
        from django.core.exceptions import ValidationError
        from painel.agenda_forms import AssignmentForm

        self.assertTrue(self.client.get(self.url).context["form"]["member"].is_hidden)
        self.assertEqual(self.submit(mode="single", shift="MORNING").status_code, 302)
        period = self.link.unavailabilities.get()
        self.assertEqual((period.start_date, period.end_date), (self.day, self.day))
        self.assertIsNone(period.series_id)
        self.assertTrue(period.team_only)
        morning, evening = self.event_on(self.day), self.event_on(self.day)
        morning.start_at -= timedelta(hours=10)
        morning.end_at -= timedelta(hours=10)
        morning.save()
        teams = Team.objects.filter(pk=self.team.pk)
        for event, blocked in [(morning, True), (evening, False)]:
            form = AssignmentForm(event=event, teams=teams)
            self.assertEqual(self.link in form.unavailable_members, blocked)
            plan = plan_roster(event, self.team, [self.function], {self.function.pk: 1})
            self.assertEqual(plan["missing"], int(blocked))
            slot = EventAssignment(event=event, member=self.link, function=self.function)
            if blocked:
                with self.assertRaises(ValidationError):
                    slot.full_clean()
            else:
                slot.full_clean()

    def test_shift_boundaries_rehearsal_and_midnight(self):
        from equipe.availability import shift_dates, unavailable_for
        def at(hour):
            return timezone.make_aware(datetime.combine(self.day, time(hour)))
        self.assertIsNone(shift_dates(at(12), at(18), "MORNING"))
        self.assertIsNone(shift_dates(at(12), at(18), "NIGHT"))
        midnight = at(0) + timedelta(days=1)
        self.assertIsNone(shift_dates(at(18), midnight, "MORNING"))
        self.assertEqual(shift_dates(at(18), midnight, "NIGHT"), (self.day, self.day))
        self.assertEqual(shift_dates(at(18), midnight+timedelta(minutes=5), "MORNING"),
                         (midnight.date(), midnight.date()))
        self.assertEqual(self.submit(mode="single", shift="MORNING").status_code, 302)
        event = self.event_on(self.day)
        # An ad-hoc rehearsal is allowed on any weekday, even a Friday.
        event.event_type = Event.EventType.SPECIAL
        event.start_at, event.end_at = at(12), at(14)
        self.assertFalse(unavailable_for(event).exists())
        event.rehearsal_start_at = at(11)
        self.assertTrue(unavailable_for(event).exists())

    def test_bad_input_and_overlapping_shifts(self):
        for data in ({"mode": "single", "shift": "INVALID"}, {"mode": "weekly", "weekdays": []},
                     {"mode": "range", "end_date": ""}, {"mode": "other"}):
            self.assertTrue(self.submit(**data).context["form"].errors)
        self.assertFalse(self.link.unavailabilities.exists())
        self.assertEqual(self.submit(mode="range", shift="NIGHT").status_code, 302)
        self.assertEqual(self.link.unavailabilities.get().end_date, self.day+timedelta(days=14))
        self.assertEqual(self.submit(mode="weekly", shift="MORNING").status_code, 302)
        for shift in ("MORNING", "NIGHT", "FULL"):
            self.assertTrue(self.submit(mode="single", shift=shift).context["form"].errors)
        self.assertEqual(self.link.unavailabilities.count(), 4)

    def second_link(self):
        team = Team.objects.create(church=self.team.church, name="Outra equipe")
        link = TeamMember.objects.create(team=team, user=self.user)
        link.functions.add(self.function)
        return link

    def test_selected_team_only_and_legacy_full_day(self):
        link = self.second_link()
        self.assertEqual(self.submit(mode="single", shift="NIGHT").status_code, 302)
        event = self.event_on(self.day)
        event.team = link.team
        event.save()
        def missing():
            return plan_roster(event, link.team, [self.function], {self.function.pk: 1})["missing"]
        self.assertEqual(missing(), 0)
        self.link.unavailabilities.all().delete()
        old = Unavailability.objects.create(member=self.link, start_date=self.day, end_date=self.day)
        self.assertEqual(old.shift, "FULL")
        self.assertEqual(missing(), 1)

    def test_all_teams_atomic_on_conflict_and_only_matching_shift(self):
        link = self.second_link()
        team = Team.objects.create(church=self.team.church, name="Equipe antiga")
        TeamMember.objects.create(team=team, user=self.user, is_active=False)
        self.assertContains(self.client.get(self.url), "Todas as minhas equipes")
        event = self.event_on(self.day, published=True)
        event.team = link.team
        event.save()
        EventAssignment.objects.create(event=event, member=link, function=self.function)
        self.assertTrue(self.submit(member="all", mode="weekly", shift="NIGHT").context["form"].errors)
        self.assertFalse(Unavailability.objects.exists())
        self.assertEqual(self.submit(member="all", mode="weekly", shift="MORNING").status_code, 302)
        self.assertEqual(Unavailability.objects.count(), 6)
        self.assertEqual(set(Unavailability.objects.values_list("member_id", flat=True)), {link.pk, self.link.pk})
        self.assertNotEqual(self.link.unavailabilities.first().series_id, link.unavailabilities.first().series_id)
        self.assertEqual(self.submit(mode="single", shift="NIGHT").status_code, 302)
