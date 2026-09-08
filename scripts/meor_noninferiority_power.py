#!/usr/bin/env python3
"""A-priori sensitivity for the mother-level H3 non-inferiority gate.

The formal benchmark is a paired repeated-measures design: every mother supplies
one approve, one escalate, and one reject sample; every system sees all three
samples in three technical repeats.  The mother, not the nine decisions below
it, is the independent unit.  This script simulates the exact planned one-sided
mother bootstrap gate instead of applying an independent-observation formula.

The model is deliberately a sensitivity model rather than a claim about future
accuracy.  ``discordance`` is the probability that H3 and S-Sol differ on one
technical decision.  Beta-binomial mother effects induce the requested
within-mother correlation in both whether the systems disagree and which system
wins a disagreement.  At ``true_bta_difference_pp=0`` the two systems have equal
marginal correctness; the simulation asks how often the lower one-sided 95%
bootstrap bound clears the chosen non-inferiority margin.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np


DEFAULT_SEED = 20260830
DEFAULT_SIMULATIONS = 2000
DEFAULT_BOOTSTRAP_DRAWS = 1000
DEFAULT_MARGIN_PP = 5.0
TECHNICAL_DECISIONS_PER_MOTHER = 9


def _beta_parameters(mean: float, rho: float) -> tuple[float, float] | None:
    if not 0 <= mean <= 1:
        raise ValueError("mean must be between zero and one")
    if not 0 <= rho < 1:
        raise ValueError("within-mother correlation must be in [0, 1)")
    if rho == 0:
        return None
    if mean in {0.0, 1.0}:
        return None
    concentration = 1.0 / rho - 1.0
    return mean * concentration, (1.0 - mean) * concentration


def _wilson_interval(successes: int, total: int) -> list[float]:
    if total < 1:
        raise ValueError("total must be positive")
    z = 1.959963984540054
    proportion = successes / total
    denominator = 1.0 + z * z / total
    center = (proportion + z * z / (2.0 * total)) / denominator
    half = z * math.sqrt(
        proportion * (1.0 - proportion) / total
        + z * z / (4.0 * total * total)
    ) / denominator
    return [center - half, center + half]


def _mother_probabilities(
    rng: np.random.Generator,
    *,
    simulations: int,
    mothers: int,
    mean: float,
    rho: float,
) -> np.ndarray:
    parameters = _beta_parameters(mean, rho)
    if parameters is None:
        return np.full((simulations, mothers, 1), mean, dtype=float)
    return rng.beta(*parameters, size=(simulations, mothers, 1))


def simulate_scenario(
    *,
    mothers: int,
    discordance: float,
    within_mother_rho: float,
    true_bta_difference_pp: float,
    margin_pp: float,
    simulations: int,
    bootstrap_draws: int,
    seed: int,
) -> dict[str, Any]:
    if mothers < 2:
        raise ValueError("at least two mothers are required")
    if not 0 <= discordance <= 1:
        raise ValueError("discordance must be between zero and one")
    if margin_pp <= 0:
        raise ValueError("non-inferiority margin must be positive")
    if simulations < 1 or bootstrap_draws < 1:
        raise ValueError("simulation and bootstrap counts must be positive")
    true_difference = true_bta_difference_pp / 100.0
    if discordance == 0:
        if true_difference != 0:
            raise ValueError("non-zero difference is impossible at zero discordance")
        per_mother = np.zeros((simulations, mothers), dtype=float)
    else:
        if abs(true_difference) > discordance:
            raise ValueError(
                "absolute true difference cannot exceed pair discordance"
            )
        h3_win_given_disagreement = (1.0 + true_difference / discordance) / 2.0
        rng = np.random.default_rng(seed)
        disagreement_probability = _mother_probabilities(
            rng,
            simulations=simulations,
            mothers=mothers,
            mean=discordance,
            rho=within_mother_rho,
        )
        h3_win_probability = _mother_probabilities(
            rng,
            simulations=simulations,
            mothers=mothers,
            mean=h3_win_given_disagreement,
            rho=within_mother_rho,
        )
        disagree = rng.random(
            (simulations, mothers, TECHNICAL_DECISIONS_PER_MOTHER)
        ) < disagreement_probability
        h3_wins = rng.random(
            (simulations, mothers, TECHNICAL_DECISIONS_PER_MOTHER)
        ) < h3_win_probability
        direction = np.where(disagree, np.where(h3_wins, 1.0, -1.0), 0.0)
        per_mother = 100.0 * direction.mean(axis=2)

    rng = np.random.default_rng(seed + 1)
    bootstrap_weights = rng.multinomial(
        mothers,
        np.full(mothers, 1.0 / mothers),
        size=bootstrap_draws,
    )
    bootstrap_means = per_mother @ bootstrap_weights.T / mothers
    lower_bounds = np.quantile(bootstrap_means, 0.05, axis=1)
    passes = lower_bounds > -margin_pp
    successes = int(passes.sum())
    return {
        "mothers": mothers,
        "discordance": discordance,
        "within_mother_rho": within_mother_rho,
        "true_bta_difference_pp": true_bta_difference_pp,
        "noninferiority_margin_pp": margin_pp,
        "simulations": simulations,
        "bootstrap_draws_per_simulation": bootstrap_draws,
        "gate_pass_probability": successes / simulations,
        "monte_carlo_ci95": _wilson_interval(successes, simulations),
        "estimator_sd_pp": float(np.std(per_mother.mean(axis=1), ddof=1)),
    }


def sensitivity_report(
    *,
    mother_counts: tuple[int, ...],
    discordances: tuple[float, ...],
    correlations: tuple[float, ...],
    true_difference_pp: float,
    margin_pp: float,
    simulations: int,
    bootstrap_draws: int,
    seed: int,
) -> dict[str, Any]:
    scenarios = []
    scenario_number = 0
    for mothers in mother_counts:
        for discordance in discordances:
            for rho in correlations:
                scenario_number += 1
                scenario_seed = int(np.random.SeedSequence([
                    seed,
                    mothers,
                    round(discordance * 1000),
                    round(rho * 1000),
                    round((true_difference_pp + 100) * 10),
                ]).generate_state(1)[0])
                scenarios.append(simulate_scenario(
                    mothers=mothers,
                    discordance=discordance,
                    within_mother_rho=rho,
                    true_bta_difference_pp=true_difference_pp,
                    margin_pp=margin_pp,
                    simulations=simulations,
                    bootstrap_draws=bootstrap_draws,
                    seed=scenario_seed,
                ))
    return {
        "schema_version": "meor_noninferiority_power_sensitivity_v1",
        "design": {
            "independent_unit": "mother_id",
            "classes_per_mother": 3,
            "technical_repeats_per_class": 3,
            "technical_decisions_per_mother": TECHNICAL_DECISIONS_PER_MOTHER,
            "planned_gate": (
                "lower one-sided 95% mother-bootstrap bound for "
                "BTA(H3)-BTA(S-Sol) greater than -margin"
            ),
        },
        "assumptions": {
            "true_bta_difference_pp": true_difference_pp,
            "interpretation": (
                "Sensitivity analysis, not a forecast: discordance and within-mother "
                "correlation are varied because no independent held-out estimate "
                "exists before the confirmatory run."
            ),
        },
        "simulation": {
            "seed": seed,
            "simulations_per_scenario": simulations,
            "bootstrap_draws_per_simulation": bootstrap_draws,
            "noninferiority_margin_pp": margin_pp,
        },
        "scenarios": scenarios,
    }


def _parse_csv(text: str, converter: type) -> tuple:
    return tuple(converter(part.strip()) for part in text.split(",") if part.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mothers", default="17,34,50")
    parser.add_argument("--discordance", default="0.10,0.20,0.30")
    parser.add_argument("--within-mother-rho", default="0,0.25,0.50")
    parser.add_argument("--true-difference-pp", type=float, default=0.0)
    parser.add_argument("--margin-pp", type=float, default=DEFAULT_MARGIN_PP)
    parser.add_argument("--simulations", type=int, default=DEFAULT_SIMULATIONS)
    parser.add_argument(
        "--bootstrap-draws", type=int, default=DEFAULT_BOOTSTRAP_DRAWS
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = sensitivity_report(
        mother_counts=_parse_csv(args.mothers, int),
        discordances=_parse_csv(args.discordance, float),
        correlations=_parse_csv(args.within_mother_rho, float),
        true_difference_pp=args.true_difference_pp,
        margin_pp=args.margin_pp,
        simulations=args.simulations,
        bootstrap_draws=args.bootstrap_draws,
        seed=args.seed,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(args.output),
        "scenarios": len(report["scenarios"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
