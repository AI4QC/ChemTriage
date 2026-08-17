from __future__ import annotations

import json
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

from chemconsensus.config import Config
from chemconsensus.evaluation_core import load_entries
from chemconsensus.experiment_runners import run_mode_on_entries
from chemconsensus.experiments import (
    _collect_failure_cases,
    _commit_scoped_output_dir,
    _git_metadata,
    _summarize_failure_cases,
)
from chemconsensus.failure_atlas import build_failure_atlas, write_failure_atlas

DATA_DIR = Path("data/historical_datasets/legacy_500/stratified_50")
OUT = Path("results/glm5_stratified50_core_modes_live_file")
ENV_FILE = ".env.ablation.glm"
MODES = ["full_system", "single_agent", "no_revision", "no_arbiter"]
SEED = 42
ENTRY_WORKERS = 2
OLD_FULL_SYSTEM = Path("results/glm5_stratified50_core_modes_live/mode_results/full_system.json")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def seed_full_system_checkpoint(checkpoint_path: Path) -> None:
    if checkpoint_path.exists() or not OLD_FULL_SYSTEM.exists():
        return
    try:
        old = json.loads(OLD_FULL_SYSTEM.read_text(encoding="utf-8"))
    except Exception:
        return
    valid_rows = [
        row for row in old.get("results", [])
        if row.get("system_decision") != "error" and int(row.get("total_tokens") or 0) > 0
    ]
    if valid_rows:
        write_json(checkpoint_path, {"mode": "full_system", "results": valid_rows})
        print(f"Seeded full_system checkpoint with {len(valid_rows)} valid row(s).", flush=True)


def main() -> int:
    git_metadata = _git_metadata(Path.cwd())
    output_dir = _commit_scoped_output_dir(OUT, git_metadata)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "mode_results").mkdir(parents=True, exist_ok=True)
    (output_dir / "checkpoints").mkdir(parents=True, exist_ok=True)

    config = Config.from_env(ENV_FILE)
    config.disable_external_search = True
    entries = load_entries(DATA_DIR, limit=None)

    manifest = {
        "run_id": datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S"),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git": git_metadata,
        "dataset": {
            "path": str(DATA_DIR),
            "resolved_path": str(DATA_DIR.resolve()),
            "total_scenarios": len(entries),
        },
        "execution": {
            "mode": "LIVE",
            "demo_mode": False,
            "engine": "auto",
            "seed": SEED,
            "modes": MODES,
            "entry_workers": ENTRY_WORKERS,
            "output_dir": str(output_dir.resolve()),
            "disable_external_search": True,
            "checkpoint_dir": str((output_dir / "checkpoints").resolve()),
        },
        "config": {
            "provider": config.provider.value,
            "base_url": config.base_url,
            "planner_model": config.planner_model,
            "safety_model": config.safety_model,
            "arbiter_model": config.arbiter_model,
            "vision_model": config.vision_model,
            "lite_model": config.lite_model,
            "max_consensus_rounds": config.max_consensus_rounds,
            "physics_fidelity": config.physics_fidelity,
            "env_file": ENV_FILE,
        },
    }
    write_json(output_dir / "manifest.json", manifest)

    print("=== GLM-5 stratified 50 live core modes (file runner) ===", flush=True)
    print("entries:", len(entries), flush=True)
    print("provider:", config.provider.value, "base_url:", config.base_url, "api_key_len:", len(config.api_key or ""), flush=True)
    print("models:", config.planner_model, config.safety_model, config.arbiter_model, flush=True)
    print("entry_workers:", ENTRY_WORKERS, flush=True)

    all_results = {"manifest": manifest, "modes": {}}
    all_failure_rows = []

    seed_full_system_checkpoint(output_dir / "checkpoints" / "full_system.json")

    for mode in MODES:
        print(f"\n=== RUN MODE: {mode} ===", flush=True)
        checkpoint_path = output_dir / "checkpoints" / f"{mode}.json"
        start = time.time()
        run_data = run_mode_on_entries(
            entries,
            config,
            mode,
            demo_mode=False,
            engine=None,
            checkpoint_path=checkpoint_path,
            entry_workers=ENTRY_WORKERS,
        )
        elapsed = time.time() - start
        run_data["elapsed_wall_seconds"] = round(elapsed, 3)
        mode_path = output_dir / "mode_results" / f"{mode}.json"
        write_json(mode_path, run_data)

        seed_runs = {SEED: run_data}
        mode_failure_rows = _collect_failure_cases(experiment="glm5_core_50", mode=mode, seed_runs=seed_runs)
        all_failure_rows.extend(mode_failure_rows)

        all_results["modes"][mode] = {
            "summary": run_data.get("summary", {}),
            "stratified_metrics": run_data.get("stratified_metrics", {}),
            "result_file": str(mode_path),
            "checkpoint_file": str(checkpoint_path),
            "elapsed_wall_seconds": round(elapsed, 3),
        }

        summary = run_data.get("summary", {})
        rows = run_data.get("results", [])
        total_tokens = sum(int(row.get("total_tokens") or 0) for row in rows)
        planning_failed = sum(1 for row in rows if "Planning failed" in str(row.get("reasoning", "")))
        errors = sum(1 for row in rows if row.get("system_decision") == "error")
        print("summary:", json.dumps(summary, ensure_ascii=False, default=str), flush=True)
        print("mode_tokens:", total_tokens, "planning_failed:", planning_failed, "/", len(rows), "errors:", errors, flush=True)

        write_json(output_dir / "all_results_partial.json", all_results)

    failure_summary = _summarize_failure_cases(all_failure_rows)
    all_results["failure_cases"] = failure_summary
    write_json(output_dir / "failure_cases.json", failure_summary)
    with open(output_dir / "failure_cases.jsonl", "w", encoding="utf-8") as handle:
        for row in all_failure_rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    atlas = build_failure_atlas(
        all_failure_rows,
        data_dir=DATA_DIR,
        metadata={"manifest_path": str((output_dir / "manifest.json").resolve())},
    )
    all_results["failure_mode_atlas"] = atlas
    write_failure_atlas(atlas, output_dir)
    write_json(output_dir / "all_results.json", all_results)

    print("\n=== COMPLETE ===", flush=True)
    print("output:", output_dir, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
