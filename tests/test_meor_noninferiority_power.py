from __future__ import annotations

import pytest

from scripts.meor_noninferiority_power import (
    sensitivity_report,
    simulate_scenario,
)


def test_zero_discordance_always_passes_positive_margin() -> None:
    result = simulate_scenario(
        mothers=10,
        discordance=0.0,
        within_mother_rho=0.0,
        true_bta_difference_pp=0.0,
        margin_pp=5.0,
        simulations=20,
        bootstrap_draws=20,
        seed=7,
    )

    assert result["gate_pass_probability"] == 1.0
    assert result["estimator_sd_pp"] == 0.0


def test_sensitivity_is_seeded_and_preserves_mother_as_unit() -> None:
    kwargs = dict(
        mother_counts=(12,),
        discordances=(0.2,),
        correlations=(0.25,),
        true_difference_pp=0.0,
        margin_pp=5.0,
        simulations=30,
        bootstrap_draws=30,
        seed=11,
    )

    first = sensitivity_report(**kwargs)
    second = sensitivity_report(**kwargs)

    assert first == second
    assert first["design"]["independent_unit"] == "mother_id"
    assert first["design"]["technical_decisions_per_mother"] == 9


def test_difference_cannot_exceed_discordance() -> None:
    with pytest.raises(ValueError, match="cannot exceed"):
        simulate_scenario(
            mothers=10,
            discordance=0.05,
            within_mother_rho=0.0,
            true_bta_difference_pp=10.0,
            margin_pp=5.0,
            simulations=10,
            bootstrap_draws=10,
            seed=3,
        )
