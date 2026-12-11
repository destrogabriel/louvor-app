"""Deterministic maximum-cardinality matching for bounded roster requests.

Candidate keys identify the capacity of a person for a group of functions.
The caller supplies ordered options (least-used first) and ordered slots.
Scarce slots are considered first; an augmenting path avoids losing a vacancy
merely because an earlier slot picked a versatile musician.
"""


def match_slots(options):
    owners = {}

    def assign(slot, visited):
        # Prefer free candidates before moving an earlier suggestion.
        for candidate in options[slot]:
            if candidate not in visited and candidate not in owners:
                visited.add(candidate)
                owners[candidate] = slot
                return True
        for candidate in options[slot]:
            if candidate in visited:
                continue
            visited.add(candidate)
            if assign(owners[candidate], visited):
                owners[candidate] = slot
                return True
        return False

    for slot in sorted(options, key=lambda item: len(options[item])):
        assign(slot, set())
    return {slot: candidate for candidate, slot in owners.items()}
