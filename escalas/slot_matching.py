"""Deterministic maximum-cardinality matching for bounded roster requests.

Candidate keys identify the capacity of a person for a group of functions.
The caller supplies ordered options (least-used first) and ordered slots.
Scarce slots are considered first; an augmenting path avoids losing a vacancy
merely because an earlier slot picked a versatile musician.
"""


def match_slots(options, *, preferred=None, priorities=None):
    """Maximize filled slots, preferring a maximum number of fresh capacities.

    The optional preferred set contains candidate keys, not slot IDs. First
    match only preferred keys; then augment through all candidates to fill
    remaining slots without discarding already used preferred capacities.
    """
    owners = {}
    priorities = priorities or {}

    def slot_order(choices):
        # A sole qualified musician remains protected. With alternatives,
        # let the rotation break fixed instrument ordering even if one pool
        # is larger. Augmenting paths still recover all fillable vacancies.
        return sorted(choices, key=lambda s: (len(choices[s]) > 1, priorities.get(s, 0), len(choices[s])))

    def assign(slot, visited, choices):
        # Prefer free candidates before moving an earlier suggestion.
        for candidate in choices[slot]:
            if candidate not in visited and candidate not in owners:
                visited.add(candidate)
                owners[candidate] = slot
                return True
        for candidate in choices[slot]:
            if candidate in visited:
                continue
            visited.add(candidate)
            if assign(owners[candidate], visited, choices):
                owners[candidate] = slot
                return True
        return False

    if preferred is not None:
        fresh = {slot: [c for c in candidates if c in preferred]
                 for slot, candidates in options.items()}
        for slot in slot_order(fresh):
            assign(slot, set(), fresh)
    filled = set(owners.values())
    for slot in slot_order(options):
        if slot not in filled:
            assign(slot, set(), options)
    return {slot: candidate for candidate, slot in owners.items()}
