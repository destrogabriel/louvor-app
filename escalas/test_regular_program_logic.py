import unittest
from datetime import date, time, timedelta
from .regular_program import DEFAULTS, monthly_services


class RegularProgramLogicTests(unittest.TestCase):
    def rows(self, month=date(2027, 1, 1), **settings):
        return list(monthly_services(month, {**DEFAULTS, **settings}, date(2026, 12, 28), "L", "X", "Y"))

    def test_january_includes_only_the_second_saturday(self):
        rows = self.rows()
        self.assertEqual(len(rows), 16)
        self.assertEqual({r["start"].weekday() for r in rows}, {4, 5, 6})
        self.assertEqual(len({r["key"] for r in rows}), 16)

    def test_communion_first_sunday_ebd_and_third_friday(self):
        self.assertEqual([r["key"] for r in self.rows() if r["communion"]], ["2027-01-03:ebd", "2027-01-15:friday"])

    def test_communion_across_months_and_years(self):
        for year in (2026, 2027, 2028):
            for month in range(1, 13):
                with self.subTest(year=year, month=month):
                    first = date(year, month, 1)
                    sunday = first + timedelta(days=(6 - first.weekday()) % 7)
                    friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
                    rows = self.rows(first, ebd_start=time(10))
                    saturday = first + timedelta(days=(5 - first.weekday()) % 7 + 7)
                    youth = [row for row in rows if row["start"].weekday() == 5]
                    self.assertEqual([r["key"] for r in youth], [f"{saturday}:youth"])
                    self.assertEqual(youth[0]["title"], "Culto Geral de Jovens")
                    self.assertEqual((youth[0]["start"].time(), youth[0]["end"].time()), (time(19), time(21)))
                    for row in rows:
                        if row["key"].endswith((":youth", ":evening")):
                            self.assertEqual(row["start"]-row["rehearsal"], timedelta(hours=1))
                        else:
                            self.assertIsNone(row["rehearsal"])
                        only_base = row["key"] == f"{sunday}:ebd" or row["start"].weekday() == 4
                        self.assertEqual("L" not in row["teams"], only_base)
                    self.assertEqual(
                        {r["key"] for r in rows if r["communion"]},
                        {f"{sunday}:ebd", f"{friday}:friday"},
                    )
                    self.assertFalse(any(r["communion"] for r in rows if r["key"].endswith(":evening")))

    def test_hours_and_rehearsal(self):
        friday, morning, evening = self.rows()[:3]
        self.assertEqual((friday["start"].time(), friday["end"].time(), friday["rehearsal"]), (time(19), time(21), None))
        self.assertEqual((morning["start"].time(), morning["end"].time(), morning["rehearsal"]), (time(9), time(11,30), None))
        youth = next(r for r in self.rows() if r["key"].endswith(":youth"))
        self.assertEqual(youth["rehearsal"].time(), time(18))
        self.assertEqual((evening["start"].time(), evening["end"].time(), evening["rehearsal"].time()), (time(18), time(20), time(17)))

    def test_alternates_across_month_and_preserves_worship(self):
        rows = self.rows() + self.rows(date(2027,2,1))
        for r in rows:
            week = ((r["start"].date()-date(2026,12,28)).days//7)%2
            base = ("X", "Y")[week]
            base_only = r["start"].weekday() == 4 or (r["key"].endswith(":ebd") and r["start"].day <= 7)
            self.assertEqual(r["teams"], (base,) if base_only else ("L",base))

    def test_custom_time_and_no_rehearsal(self):
        self.assertEqual(self.rows(ebd_start=time(10), rehearsal_minutes=0)[1]["start"].time(),time(10))
        self.assertTrue(all(r["rehearsal"] is None for r in self.rows(rehearsal_minutes=0)))

    def test_recurring_title_override_keeps_key_day_and_communion(self):
        from .regular_program import default_program_settings
        defaults = default_program_settings()
        self.assertEqual(defaults['friday_start'], '19:00')
        self.assertEqual(defaults['rehearsal_minutes'], 60)
        self.assertEqual(defaults['ebd_title'], 'EBD')
        rows = self.rows(ebd_title='Escola Bíblica Dominical')
        self.assertEqual(rows[1]['title'], 'Escola Bíblica Dominical')
        self.assertEqual(rows[1]['key'], '2027-01-03:ebd')
        self.assertTrue(rows[1]['communion'])
        self.assertFalse(rows[2]['communion'])
