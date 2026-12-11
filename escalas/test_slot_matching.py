"""Pure matching tests can also run without Django: python -m unittest escalas.test_slot_matching."""
import itertools
import random
import unittest

from .slot_matching import match_slots


class SlotMatchingTests(unittest.TestCase):
    def test_empty_and_unfillable_slots(self):
        self.assertEqual(match_slots({}), {})
        self.assertEqual(match_slots({"drums": [], "voice": []}), {})

    def test_ordered_preference_without_conflict(self):
        self.assertEqual(match_slots({"drums": ["less-used", "more-used"]}), {"drums": "less-used"})

    def test_scarce_slots_and_versatile_members(self):
        result = match_slots({"drums": ["versatile", "drummer"], "keys": ["versatile"]})
        self.assertEqual(result, {"keys": "versatile", "drums": "drummer"})

    def test_augmenting_path_resolves_equal_scarcity(self):
        result = match_slots({"a": [1, 2], "b": [2, 3], "c": [1, 2]})
        self.assertEqual(len(result), 3)
        self.assertEqual(len(set(result.values())), 3)

    def test_small_random_cases_match_brute_force_optimum(self):
        rng = random.Random(18)
        for _ in range(120):
            options = {i: [j for j in range(4) if rng.random() < .45] for i in range(4)}
            result = match_slots(options)
            best = max(sum(value is not None for value in selection)
                       for selection in itertools.product(*([None] + options[i] for i in options))
                       if len([value for value in selection if value is not None]) == len(set(value for value in selection if value is not None)))
            self.assertEqual(len(result), best)
            self.assertEqual(len(set(result.values())), len(result))
            self.assertTrue(all(candidate in options[slot] for slot, candidate in result.items()))
            self.assertEqual(result, match_slots(options))

    def test_preferred_candidate_is_chosen_over_repeated_candidate(self):
        options = {"guitar": ["repeat", "fresh"], "drums": ["repeat"]}
        self.assertEqual(match_slots(options, preferred={"fresh"}), {"guitar": "fresh", "drums": "repeat"})
        self.assertEqual(match_slots({"guitar": ["repeat", "fresh"]}, preferred={"fresh"}), {"guitar": "fresh"})

    def test_preferred_matching_matches_exhaustive_optimum(self):
        rng = random.Random(203)
        for _ in range(120):
            options = {i: [j for j in range(4) if rng.random() < .5] for i in range(4)}
            preferred = {j for j in range(4) if rng.random() < .5}
            result = match_slots(options, preferred=preferred)
            best = max((len(chosen), len(set(chosen) & preferred))
                       for selection in itertools.product(*([None] + options[i] for i in options))
                       for chosen in [[x for x in selection if x is not None]]
                       if len(chosen) == len(set(chosen)))
            self.assertEqual((len(result), len(set(result.values()) & preferred)), best)
