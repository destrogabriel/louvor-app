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
