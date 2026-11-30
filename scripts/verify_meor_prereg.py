#!/usr/bin/env python3
"""Fail unless current MEOR code and policy match the frozen preregistration."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_meor import condition_fingerprint, condition_payload, runtime_fingerprint
from benchmark_profiles import get_profile


PROJECT = Path(__file__).resolve().parents[1]
EXPECTED_CONDITIONS = [
    "S-Sol",
    "M-Hetero-Fixed",
    "MEOR-S-Terra-S-Sol-v2",
]
EXPECTED_RUN_ORDER = [
    ["S-Sol", "M-Hetero-Fixed", "MEOR-S-Terra-S-Sol-v2"],
    ["M-Hetero-Fixed", "MEOR-S-Terra-S-Sol-v2", "S-Sol"],
    ["MEOR-S-Terra-S-Sol-v2", "S-Sol", "M-Hetero-Fixed"],
]
EXPECTED_RATES = {
    "gpt-5.6-luna": {"prompt": 0.20, "completion": 1.20},
    "gpt-5.6-terra": {"prompt": 2.00, "completion": 12.00},
    "gpt-5.6-sol": {"prompt": 5.00, "completion": 30.00},
}


def _resolve(path_text: str) -> Path:
    from study_paths import resolve_study_path

    return resolve_study_path(path_text, PROJECT)


def verify(payload: dict[str, Any]) -> list[str]:
    problems = []
    if payload.get("schema_version") != "meor_prereg_v3":
        problems.append("unsupported mechanism preregistration schema")
    mechanism = payload.get("mechanism") or {}
    current_condition = condition_payload("S-Terra", "S-Sol")
    current_condition_hash = condition_fingerprint("S-Terra", "S-Sol")
    current_runtime_hash = runtime_fingerprint()
    if mechanism.get("condition") != current_condition:
        problems.append("condition payload differs from preregistration")
    if mechanism.get("condition_fingerprint") != current_condition_hash:
        problems.append(
            "condition fingerprint differs: "
            f"frozen={mechanism.get('condition_fingerprint')} "
            f"current={current_condition_hash}"
        )
    if mechanism.get("runtime_fingerprint") != current_runtime_hash:
        problems.append(
            "runtime fingerprint differs: "
            f"frozen={mechanism.get('runtime_fingerprint')} "
            f"current={current_runtime_hash}"
        )
    if payload.get("conditions") != EXPECTED_CONDITIONS:
        problems.append("frozen condition list differs")
    execution = payload.get("execution") or {}
    if execution.get("repeats") != 3:
        problems.append("frozen repeat count differs")
    if execution.get("balanced_run_order") != EXPECTED_RUN_ORDER:
        problems.append("frozen balanced run order differs")
    expected_committee_concurrency = {
        "M-Hetero-Fixed": get_profile(
            "M-Hetero-Fixed"
        ).committee_max_concurrency,
    }
    if execution.get("committee_max_concurrency") != expected_committee_concurrency:
        problems.append("frozen committee concurrency differs")
    provider = payload.get("provider_protocol") or {}
    if provider.get("openrouter_requests_allowed") is not False:
        problems.append("formal preregistration must forbid OpenRouter requests")
    if provider.get("required_consecutive_model_probes") != 2:
        problems.append("formal preregistration must require two model probes")
    if provider.get("gateway_busy_stops_condition_and_matrix") is not True:
        problems.append("formal preregistration must stop on shared gateway busy")
    validation = payload.get("validation_policy") or {}
    if validation.get("accepted_postbuild_reviewer_types") != [
        "human",
        "source_bound_author_ai_audit",
    ]:
        problems.append("frozen post-build reviewer types differ")
    if "must not be described as human-validated" not in str(
        validation.get("claim_boundary") or ""
    ):
        problems.append("source-bound review claim boundary is missing")
    rates = (payload.get("rate_protocol") or {}).get(
        "rates_usd_per_million_tokens"
    )
    if rates != EXPECTED_RATES:
        problems.append("protocol-frozen rate card differs")
    power = ((payload.get("design") or {}).get("a_priori_power_sensitivity") or {})
    power_path = _resolve(str(power.get("path") or ""))
    if not power_path.is_file():
        problems.append(f"a-priori power artifact is missing: {power_path}")
    else:
        actual = hashlib.sha256(power_path.read_bytes()).hexdigest()
        if actual != power.get("sha256"):
            problems.append(
                "a-priori power artifact differs: "
                f"frozen={power.get('sha256')} current={actual}"
            )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    payload = json.loads(args.manifest.read_text(encoding="utf-8"))
    problems = verify(payload)
    report = {
        "manifest": str(args.manifest),
        "scope": (
            "mechanism, provider/rate protocol, paired design, and power "
            "artifact; final mother membership requires a verified dataset lock"
        ),
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
