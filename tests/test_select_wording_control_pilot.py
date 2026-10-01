from __future__ import annotations

from scripts.select_wording_control_pilot import select_pilot


def test_selection_is_seeded_stratified_and_result_blind() -> None:
    per_mother = {
        **{f"R{i}": "reagent" for i in range(6)},
        **{f"V{i}": "vessel" for i in range(5)},
        **{f"A{i}": "atmosphere" for i in range(4)},
    }
    quotas = {"reagent": 3, "vessel": 2, "atmosphere": 1}

    first = select_pilot(per_mother, quotas, seed=17)
    second = select_pilot(per_mother, quotas, seed=17)

    assert first == second
    assert first["selection_uses_system_results"] is False
    assert first["mother_count"] == 6
    assert first["category_counts"] == quotas
