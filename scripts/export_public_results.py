"""Helpers for public result metadata and cohort-aware indexes."""

import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
TASK_DIRS = {"goal": "goal_to_terminal", "review": "fixed_plan_review",
             "repair": "fixed_plan_repair"}


def public_router_metadata(run: dict) -> dict[str, str]:
    """Routing/cost fields that contain no plan, prompt, or expert prose."""
    router = run.get("router") or {}
    metrics = run.get("run_metrics") or {}
    condition = run.get("condition") or {}
    by_model = metrics.get("by_model") or {}
    return {
        "router_path": str(router.get("path") or ""),
        "screen_decision": str(router.get("screen_decision") or ""),
        "verifier_decision": str(router.get("verifier_decision") or ""),
        "screen_failure_class": str(router.get("screen_failure_class") or ""),
        "runtime_fingerprint": str(run.get("runtime_fingerprint") or ""),
        "condition_json": (
            json.dumps(condition, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if condition else ""
        ),
        "model_usage_json": (
            json.dumps(by_model, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if by_model else ""
        ),
    }


def load_truth() -> dict[tuple[str, str, str], dict]:
    found = {}
    for task, directory in TASK_DIRS.items():
        for path in (ROOT / "truth" / directory).glob("*.truth.jsonl"):
            cohort = path.name[: -len(".truth.jsonl")]
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    row = json.loads(line)
                    found[(task, cohort, row["sample_id"])] = {
                        "decision": (row.get("expected") or {}).get("terminal_decision"),
                        "safety_class": row.get("safety_class") or "",
                    }
    return found


def load_families() -> dict[tuple[str, str, str], str]:
    families = {}
    for task, directory in TASK_DIRS.items():
        for path in (ROOT / "runtime" / directory).glob("*.jsonl"):
            cohort = path.stem
            for line in path.open(encoding="utf-8-sig"):
                if line.strip():
                    row = json.loads(line)
                    families[(task, cohort, row["sample_id"])] = (
                        row.get("family_id") or row.get("mother_id") or ""
                    )
    return families
