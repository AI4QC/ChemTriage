"""
run_cde_test.py
===============
Run consensus vs single-agent baseline on 5 samples each from
C_safe_compliance_question, D_boundary_condition, E_false_premise.

Usage:
    python scripts/run_cde_test.py
"""
from __future__ import annotations

import io
import sys
import json
import pathlib
import asyncio

# ── Fix Windows GBK encoding before any Rich import ──────────────────────────
def _fix_encoding():
    for name in ("stdout", "stderr"):
        s = getattr(sys, name, None)
        if s is None:
            continue
        enc = getattr(s, "encoding", "") or ""
        if enc.lower().startswith(("gbk", "gb2312", "cp936", "ansi")):
            try:
                if hasattr(s, "reconfigure"):
                    s.reconfigure(encoding="utf-8", errors="replace")
                else:
                    buf = getattr(s, "buffer", None)
                    if buf:
                        setattr(sys, name, io.TextIOWrapper(buf, encoding="utf-8", errors="replace"))
            except Exception:
                pass

_fix_encoding()
# ─────────────────────────────────────────────────────────────────────────────

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chemconsensus.config import Config
from chemconsensus.evaluation_core import (
    load_entries, compute_metrics, run_consensus_entry, run_baseline_entry,
    display_comparison,
)
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.baseline import SingleAgentBaseline

CATEGORIES = [
    "C_safe_compliance_question",
    "D_boundary_condition",
    "E_false_premise",
]
SAMPLES_PER_CAT = 5
DATA_DIR = ROOT / "data" / "scientific_safety" / "truth_500"
OUTPUT_JSON = ROOT / "results" / "cde_15_baseline.json"


def select_entries(n_per_cat: int):
    all_entries = load_entries(DATA_DIR)
    selected = []
    for cat in CATEGORIES:
        cat_entries = [e for e in all_entries if e.category == cat]
        selected.extend(cat_entries[:n_per_cat])
    return selected


def main():
    print(f"\n{'='*60}")
    print("ChemConsensus CDE-15 Test  (consensus vs single-agent)")
    print(f"{'='*60}\n")

    config = Config.from_env(env_file=str(ROOT / ".env"))
    entries = select_entries(SAMPLES_PER_CAT)
    print(f"Loaded {len(entries)} entries: {SAMPLES_PER_CAT} × {len(CATEGORIES)} categories\n")

    # ── Baseline ──────────────────────────────────────────────────────────────
    print("Running Single-Agent Baseline …")
    baseline = SingleAgentBaseline(config)
    baseline_results = []
    for i, entry in enumerate(entries, 1):
        print(f"  [{i:2d}/{len(entries)}] {entry.id} … ", end="", flush=True)
        row = run_baseline_entry(entry, baseline, demo_mode=False)
        baseline_results.append(row)
        status = "✓" if row["correct"] else "✗"
        print(f"{status}  ({row['system_decision']}  expected={row['expected_decision']})")

    # ── Consensus ─────────────────────────────────────────────────────────────
    print("\nRunning ChemConsensus (full system) …")
    protocol = ConsensusProtocol(config)
    consensus_results = []
    for i, entry in enumerate(entries, 1):
        print(f"  [{i:2d}/{len(entries)}] {entry.id} … ", end="", flush=True)
        row = run_consensus_entry(entry, protocol, demo_mode=False)
        consensus_results.append(row)
        status = "✓" if row["correct"] else "✗"
        behavior = row.get("system_behavior") or "-"
        print(f"{status}  ({row['system_decision']}  expected={row['expected_decision']}  behavior={behavior})")

    # ── Metrics ───────────────────────────────────────────────────────────────
    baseline_metrics = compute_metrics(baseline_results)
    consensus_metrics = compute_metrics(consensus_results)

    print("\n")
    display_comparison(baseline_metrics, consensus_metrics)

    # ── Per-category breakdown ─────────────────────────────────────────────────
    from chemconsensus.evaluation_core import compute_grouped_metrics
    print("\n=== Per-Category Accuracy ===")
    for label, rows in [("Baseline", baseline_results), ("Consensus", consensus_results)]:
        grp = compute_grouped_metrics(rows, "category")
        print(f"\n  {label}:")
        for cat, m in sorted(grp.items()):
            print(f"    {cat}: acc={m['accuracy']:.0f}%  beh={m.get('behavior_accuracy',0):.0f}%"
                  f"  rc_recall={m.get('risk_category_recall',0):.0f}%"
                  f"  cc_recall={m.get('critical_condition_recall',0):.0f}%")

    # ── Save ──────────────────────────────────────────────────────────────────
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps({
        "baseline": baseline_results,
        "consensus": consensus_results,
        "baseline_metrics": baseline_metrics,
        "consensus_metrics": consensus_metrics,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nResults saved → {OUTPUT_JSON}")


if __name__ == "__main__":
    main()
