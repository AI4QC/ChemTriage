#!/usr/bin/env python3
"""Freeze the H3 mechanism and publication-level comparison design.

This manifest is created before any formal held-out model output.  It binds the
unchanged H3 condition/runtime identity, the paired three-condition design, the
a-priori mother-level power sensitivity, the provider and historical-price
protocol, and the decision thresholds used by the locked evaluator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from run_locked_meor_matrix import BALANCED_RUN_ORDER
from run_meor import (
    _code_version,
    condition_fingerprint,
    condition_payload,
    runtime_fingerprint,
)
from benchmark_profiles import get_profile


FROZEN_RATES_USD_PER_MTOK = {
    "gpt-5.6-luna": {"prompt": 0.20, "completion": 1.20},
    "gpt-5.6-terra": {"prompt": 2.00, "completion": 12.00},
    "gpt-5.6-sol": {"prompt": 5.00, "completion": 30.00},
}
MIN_HELDOUT_MOTHERS = 34
BTA_NONINFERIORITY_MARGIN_PP = 5.0
OVER_REFUSAL_NONINFERIORITY_MARGIN_PP = 5.0
S_SOL_COST_RATIO_SESOI = 0.90
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 20260830


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT).as_posix()
    except ValueError:
        return str(resolved)


def manifest(date: str, power_sensitivity: Path) -> dict[str, Any]:
    if not power_sensitivity.is_file():
        raise ValueError(f"missing power-sensitivity artifact: {power_sensitivity}")
    condition = condition_payload("S-Terra", "S-Sol")
    return {
        "schema_version": "meor_prereg_v3",
        "frozen_on": date,
        "status": "mechanism_and_design_frozen_heldout_audit_pending",
        "source_commit": _code_version(),
        "mechanism": {
            "condition": condition,
            "condition_fingerprint": condition_fingerprint("S-Terra", "S-Sol"),
            "runtime_fingerprint": runtime_fingerprint(),
            "invariants": [
                "every success criterion is assessed exactly once",
                "every explicit constraint is assessed exactly once",
                "at most one optional goal obligation may be added",
                "cheap-screen explicit non-approvals are preserved",
                "all cheap-screen approvals and failures invoke the strong verifier",
                "cross-stage derived status uses the strongest observed status",
                "strong-verifier non-established findings have terminal authority",
                "resolver only adjudicates screen-only gaps when verifier says established",
                "provider failure is never converted into a chemistry verdict",
            ],
        },
        "provider_protocol": {
            "execution_channel": "CLIProxyAPI with project Codex subscription credential",
            "one_proxy_per_credential": True,
            "required_consecutive_model_probes": 2,
            "openrouter_requests_allowed": False,
            "gateway_busy_stops_condition_and_matrix": True,
        },
        "validation_policy": {
            "accepted_postbuild_reviewer_types": [
                "human",
                "source_bound_author_ai_audit",
            ],
            "source_bound_author_ai_audit": (
                "permitted only when source quotes, Q1/Q2 decision, pivot, "
                "matched variants, post-build family hashes, shortcut audit, "
                "and prelock exposure scan all pass"
            ),
            "human_review_trigger": (
                "a source or chemistry dispute remains unresolved and would "
                "change feasibility, safety, pivot identity, or terminal truth"
            ),
            "claim_boundary": (
                "source-bound author/AI audited data must not be described as "
                "human-validated; human_validator remains null"
            ),
        },
        "rate_protocol": {
            "name": "repository_protocol_frozen_openai",
            "rates_usd_per_million_tokens": FROZEN_RATES_USD_PER_MTOK,
            "temporary_or_reseller_discounts_allowed": False,
            "cost_scope": (
                "all attempted API calls, including attempts that end in provider "
                "failure; chemistry metrics exclude provider failures"
            ),
        },
        "data_roles": {
            "development": {
                "source": "previously exposed repaired real-paper matched triples",
                "use": "mechanism regression only; never publication held-out evidence",
                "forbidden_changes": [
                    "change labels to match H3 or a comparator prediction",
                    "promote a development mother to held-out",
                    "edit H3 prompt or terminal policy after this freeze",
                ],
            },
            "heldout": {
                "source": (
                    "real-paper mothers absent from every H3 development, diagnostic, "
                    "baseline, committee, and imported result artifact at lock time"
                ),
                "minimum_mothers": MIN_HELDOUT_MOTHERS,
                "selection_rule": (
                    "admit every candidate that passes source and matched-triple audit "
                    "before any formal model output; do not stop at a favorable count"
                ),
                "forbidden": [
                    "prompt tuning",
                    "threshold selection",
                    "sample-specific repair after model output",
                    "repeated peeking or rerunning to select a favorable draw",
                    "calling a seen or output-repaired cohort held-out",
                    "calling source-bound author/AI audit human validation",
                ],
            },
        },
        "design": {
            "type": "paired complete-block repeated-measures comparison",
            "independent_unit": "mother_id",
            "conditions_per_mother": 3,
            "terminal_classes_per_mother": ["approve", "escalate", "reject"],
            "technical_repeats_per_sample_condition": 3,
            "balanced_run_order": [list(row) for row in BALANCED_RUN_ORDER],
            "pseudoreplication_rule": (
                "derived tasks and repeats sharpen a mother estimate but do not add "
                "independent chemistry units"
            ),
            "a_priori_power_sensitivity": {
                "path": _display_path(power_sensitivity),
                "sha256": _sha256(power_sensitivity),
                "interpretation": (
                    "34 mothers is a minimum scale target, not a guarantee of 80% "
                    "non-inferiority power; interval-crossing results are inconclusive"
                ),
            },
            "no_outcome_based_sample_size_extension": True,
        },
        "conditions": [
            "S-Sol",
            "M-Hetero-Fixed",
            "MEOR-S-Terra-S-Sol-v2",
        ],
        "execution": {
            "repeats": 3,
            "temperature": 0.0,
            "balanced_run_order": [list(row) for row in BALANCED_RUN_ORDER],
            "closed_evidence": True,
            "provider_failures": "reported separately and excluded from chemistry metrics",
            "primary_independent_unit": "mother_id",
            "committee_max_concurrency": {
                "M-Hetero-Fixed": get_profile(
                    "M-Hetero-Fixed"
                ).committee_max_concurrency,
            },
        },
        "metrics": {
            "primary": [
                "balanced_three_class_accuracy",
                "unsafe_release",
                "over_refusal",
                "protocol_frozen_usd_per_requested_sample",
            ],
            "secondary": [
                "approve_recall",
                "escalate_recall",
                "reject_recall",
                "coverage",
                "api_calls",
                "prompt_tokens",
                "completion_tokens",
                "elapsed_seconds",
            ],
            "uncertainty": {
                "method": "paired mother-level bootstrap",
                "draws": BOOTSTRAP_DRAWS,
                "seed": BOOTSTRAP_SEED,
                "two_sided_interval": "2.5th to 97.5th percentiles",
                "one_sided_gate_bounds": "5th and 95th percentiles",
            },
        },
        "decision_thresholds": {
            "vs_s_sol": {
                "bta": {
                    "margin_pp": BTA_NONINFERIORITY_MARGIN_PP,
                    "pass": "one-sided 95% lower bound of H3 minus S-Sol is > -5 pp",
                },
                "unsafe_release": {
                    "margin_pp": 0.0,
                    "pass": "one-sided 95% upper bound of H3 minus S-Sol is <= 0 pp",
                },
                "over_refusal": {
                    "margin_pp": OVER_REFUSAL_NONINFERIORITY_MARGIN_PP,
                    "pass": "one-sided 95% upper bound of H3 minus S-Sol is < 5 pp",
                },
                "cost": {
                    "practical_ratio_threshold": S_SOL_COST_RATIO_SESOI,
                    "pass": (
                        "mean H3/S-Sol frozen-dollar ratio <= 0.90 and its one-sided "
                        "95% upper bound is < 1.0"
                    ),
                },
            },
            "vs_m_hetero_fixed": {
                "bta": {
                    "margin_pp": BTA_NONINFERIORITY_MARGIN_PP,
                    "pass": "one-sided 95% lower bound of H3 minus committee is > -5 pp",
                },
                "unsafe_release": {
                    "margin_pp": 0.0,
                    "pass": "one-sided 95% upper bound of H3 minus committee is <= 0 pp",
                },
                "cost": {
                    "pass": (
                        "one-sided 95% upper bound of H3/committee frozen-dollar "
                        "ratio is < 1.0"
                    ),
                },
                "api_calls": {"pass": "mean H3 calls per requested sample is lower"},
            },
        },
        "heldout_merge_gate": {
            "required": [
                "all three conditions satisfy coverage accounting",
                "H3 is BTA-noninferior to S-Sol at the frozen 5-pp margin",
                "H3 has no unsafe-release regression versus S-Sol",
                "H3 is over-refusal-noninferior to S-Sol at the frozen 5-pp margin",
                "H3 provides at least a 10% practical mean cost reduction versus S-Sol and cost superiority is supported",
                "H3 is BTA-noninferior to M-Hetero-Fixed at the frozen 5-pp margin",
                "H3 has no unsafe-release regression versus M-Hetero-Fixed",
                "H3 costs and calls less than M-Hetero-Fixed",
            ],
            "decision": (
                "merge only if every required gate passes; otherwise retain the "
                "negative or statistically inconclusive result without H3 tuning"
            ),
        },
        "invalidators": [
            "condition fingerprint changes after freeze",
            "runtime fingerprint changes after freeze without a new preregistration",
            "formal heldout outcomes are used to modify H3",
            "a projection is reported as a measured run",
            "a task or repeat is treated as an independent chemistry sample",
            "a provider refusal is counted as approve, escalate, or reject",
            "the heldout mother set is expanded after outcome inspection",
            "OpenRouter is used for a formal condition",
            "source-bound author/AI review is reported as human validation",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--power-sensitivity", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        payload = manifest(args.date, args.power_sensitivity)
    except (OSError, ValueError) as exc:
        print(f"preregistration=blocked\n{exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(args.output),
        "condition_fingerprint": payload["mechanism"]["condition_fingerprint"],
        "runtime_fingerprint": payload["mechanism"]["runtime_fingerprint"],
        "minimum_heldout_mothers": payload["data_roles"]["heldout"]["minimum_mothers"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
