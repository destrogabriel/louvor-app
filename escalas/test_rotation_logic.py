import unittest
from datetime import date, timedelta

from .rotation_logic import base_for_day, regular_teams, same_day_allowed, choose_required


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
