#!/usr/bin/env python3
"""Recompute retained results after excluding the source-inconsistent Ge family."""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from router_family_uncertainty import paired_bootstrap, paired_scalar_bootstrap, triage_metrics

EXCLUDED = "PB1-M-H515"
DRAWS, SEED = 10000, 20260830


def summary(rows):
    returned = [r for r in rows if r["measurement_status"] == "terminal"]
    return {"requested": len(rows), "returned": len(returned),
            "correct": sum(r["expected_decision"] == r["actual_decision"] for r in returned),
            "metrics": triage_metrics([(r["expected_decision"], r["actual_decision"]) for r in returned])}


def paired(rows, candidate, baseline):
    selected = [r for r in rows if r["condition"] in {candidate, baseline} and r["mother_id"] != EXCLUDED]
    expected = {r["sample_id"]: r["expected_decision"] for r in selected}
    mothers = {r["sample_id"]: r["mother_id"] for r in selected}
    groups = {condition: [r for r in selected if r["condition"] == condition] for condition in (candidate, baseline)}
    decisions = {condition: {(r["sample_id"], "r1"): {"terminal_decision": r["actual_decision"]}
                  for r in group if r["measurement_status"] == "terminal"} for condition, group in groups.items()}
    chemistry = paired_bootstrap(expected, decisions[candidate], decisions[baseline], mothers, DRAWS, SEED)
    cost = {condition: {(r["sample_id"], "r1"): float(r["priced_cost_usd"]) for r in group}
            for condition, group in groups.items()}
    return {"chemistry": chemistry, "cost": paired_scalar_bootstrap(cost[candidate], cost[baseline], mothers, DRAWS, SEED)}


def evaluate(primary, wording):
    kept = [r for r in primary if r["mother_id"] != EXCLUDED]
    conditions = sorted({r["condition"] for r in primary})
    report = {
        "analysis_role": "source-integrity sensitivity; original labels and predictions retained",
        "excluded_family": EXCLUDED, "primary_requested_per_condition": 99,
        "primary_source_publications": 33,
        "source": {"doi": "10.1002/smll.202511982", "section": "4.2",
                   "reported_mass_g": 25.03, "reported_amount_mmol": 60,
                   "molar_mass_g_per_mol": 214.45,
                   "molar_mass_authority": "https://webbook.nist.gov/cgi/cbook.cgi?ID=C10038989",
                   "mass_implied_amount_mmol": 25.03 / 214.45 * 1000,
                   "amount_implied_mass_g": 60 / 1000 * 214.45,
                   "interpretation": "The published source contains the pair. Actual charge cannot be chosen from it; no corrected value or new label is asserted."},
        "primary": {c: summary([r for r in kept if r["condition"] == c]) for c in conditions},
        "primary_router_vs_sol": paired(primary, "MEOR-S-Terra-S-Sol-v2", "S-Sol"),
        "wording_excluding_family": {}, "bootstrap_draws": DRAWS, "bootstrap_seed": SEED,
    }
    for condition in wording["conditions"]:
        report["wording_excluding_family"][condition] = {
            variant: summary([r for r in wording["rows"] if r["condition"] == condition
                              and r["variant"] == variant and r["mother_id"] != EXCLUDED])
            for variant in ("original", "reworded")}
    return report


def main():
    with (ROOT / "results_public/h3_heldout_r1/runs.csv").open() as handle:
        primary = list(csv.DictReader(handle))
    wording = json.loads((ROOT / "results_public/correction_studies_20261001/wording_pair/summary.json").read_text())
    report = evaluate(primary, wording)
    out = ROOT / "results_public/correction_studies_20261001/source_quantity_sensitivity"
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("primary", "wording_excluding_family")}, indent=2))


if __name__ == "__main__":
    main()
