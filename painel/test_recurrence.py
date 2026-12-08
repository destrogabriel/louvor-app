"""Standalone tests: python -m unittest painel.test_recurrence (no database)."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from .recurrence import build_occurrences


class RecurrenceTests(unittest.TestCase):
    tz = ZoneInfo("America/Sao_Paulo")

    def at(self, year, month, day, hour=18):
        return datetime(year, month, day, hour, tzinfo=self.tz)

    def test_weekly(self):
        dates = build_occurrences(self.at(2026, 12, 13), self.at(2026, 12, 13, 20), "weekly", 4, self.tz)
        self.assertEqual([d.day for d, _ in dates], [13, 20, 27, 3])
        self.assertEqual([d.month for d, _ in dates], [12, 12, 12, 1])
        self.assertTrue(all(d.hour == 18 and e.hour == 20 for d, e in dates))

    def test_fortnight(self):
        dates = build_occurrences(self.at(2026, 12, 13), self.at(2026, 12, 13, 20), "fortnight", 3, self.tz)
        self.assertEqual([d.strftime("%Y-%m-%d") for d, _ in dates], ["2026-12-13", "2026-12-27", "2027-01-10"])

    def test_monthly_clamp_keeps_original_anchor(self):
        dates = build_occurrences(self.at(2027, 1, 31), self.at(2027, 1, 31, 20), "monthly", 4, self.tz)
        self.assertEqual([d.day for d, _ in dates], [31, 28, 31, 30])

    def test_leap_day(self):
        dates = build_occurrences(self.at(2028, 1, 31), self.at(2028, 1, 31, 20), "monthly", 3, self.tz)
        self.assertEqual([d.day for d, _ in dates], [31, 29, 31])

    def test_overnight(self):
        dates = build_occurrences(self.at(2026, 12, 31, 22), self.at(2027, 1, 1, 1), "monthly", 3, self.tz)
        self.assertEqual([e.strftime("%Y-%m-%d %H") for _, e in dates], ["2027-01-01 01", "2027-02-01 01", "2027-03-01 01"])

    def test_no_overlapping_occurrences(self):
        with self.assertRaises(ValueError):
            build_occurrences(self.at(2026, 12, 13), self.at(2026, 12, 21), "weekly", 3, self.tz)

    def test_max_limit(self):
        with self.assertRaises(ValueError):
            build_occurrences(self.at(2026, 12, 13), self.at(2026, 12, 13, 20), "weekly", 25, self.tz)

    def test_invalid_end(self):
        with self.assertRaises(ValueError):
            build_occurrences(self.at(2026, 12, 13, 20), self.at(2026, 12, 13, 18), "weekly", 3, self.tz)

    def test_nonexistent_local_time(self):
        tz = ZoneInfo("America/New_York")
        with self.assertRaises(ValueError):
            build_occurrences(datetime(2027, 3, 7, 2, 30, tzinfo=tz), datetime(2027, 3, 7, 4, tzinfo=tz), "weekly", 2, tz)

    def test_ambiguous_local_time(self):
        tz = ZoneInfo("America/New_York")
        with self.assertRaises(ValueError):
            build_occurrences(datetime(2027, 10, 31, 1, 30, tzinfo=tz), datetime(2027, 10, 31, 3, tzinfo=tz), "weekly", 2, tz)


if __name__ == "__main__":
    unittest.main()
