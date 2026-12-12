import unittest
from datetime import date, timedelta

from .rotation_logic import base_for_day, regular_teams, same_day_allowed, choose_required, adjacent_sunday_users


class RotationLogicTests(unittest.TestCase):
    def test_monday_to_sunday_and_continuity(self):
        anchor = date(2026, 12, 28)
        for offset in range(-21, 43):
            self.assertEqual(base_for_day(anchor + timedelta(days=offset), anchor, "X", "Y"),
                             ("X", "Y")[(offset // 7) % 2])

    def test_only_regular_days(self):
        anchor = date(2026, 12, 7)
        self.assertEqual([regular_teams(anchor + timedelta(days=i), anchor, "L", "X", "Y")
                          for i in range(7)], [(), (), (), (), ("X",), ("L", "X"), ("L", "X")])

    def test_no_switching_team_on_same_day(self):
        self.assertTrue(same_day_allowed([], 1))
        self.assertTrue(same_day_allowed([1], 1))
        self.assertFalse(same_day_allowed([2], 1))
        self.assertFalse(same_day_allowed([1, 2], 1))

    def test_one_user_capacity_across_roles(self):
        self.assertEqual(choose_required({"drums": ["Gabriel"], "tenor": ["Gabriel", "Ana"]}),
                         {"drums": "Gabriel", "tenor": "Ana"})
        self.assertEqual(choose_required({"drums": ["Gabriel"], "tenor": ["Gabriel"]}), {"drums": "Gabriel"})

    def test_required_slots_can_move_versatile_member(self):
        self.assertEqual(choose_required({"guitar": [1, 2], "bass": [1], "tenor": [2, 3]}),
                         {"bass": 1, "guitar": 2, "tenor": 3})

    def test_adjacent_sundays_across_year_and_month(self):
        day = date(2027, 1, 3)
        users = {date(2026, 12, 27): {1, 2}, date(2027, 1, 10): {3}, day: {4}, date(2026, 12, 20): {5}}
        self.assertEqual(adjacent_sunday_users(day, users), {1, 2, 3})
        self.assertEqual(adjacent_sunday_users(day + timedelta(days=1), users), set())

    def test_adjacent_sunday_preference_keeps_mandatory_coverage(self):
        from .slot_matching import match_slots
        day = date(2027, 1, 3)
        repeated = adjacent_sunday_users(day, {date(2026, 12, 27): {1, 2}})
        options = {"minister": [1, 3], "drums": [2]}
        preferred = {user for users in options.values() for user in users if user not in repeated}
        self.assertEqual(match_slots(options, preferred=preferred), {"minister": 3, "drums": 2})
