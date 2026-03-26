"""Physics engine calibration validation for ChemConsensus.

Validates the heuristic physics solver against NIST ground truth data:
1. Stability score prediction vs. known thermodynamic stability
2. Enthalpy prediction vs. known reaction enthalpies

Outputs:
    - Calibration metrics (MAE, RMSE, R-squared)
    - Calibration scatter plots
    - Per-species/reaction error analysis

Usage:
    uv run python scripts/calibrate_physics.py --output results/calibration/
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Ensure src is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from chemconsensus.tools.physics.heuristic import HeuristicSolver
from chemconsensus.tools.physics_manager import PhysicsManager


def load_thermo_db(path: Path | None = None) -> list[dict]:
    """Load NIST thermodynamic database."""
    if path is None:
        path = Path(__file__).resolve().parent.parent / "data" / "thermo_db.json"
    with open(path) as f:
        return json.load(f)


def load_reaction_rules(path: Path | None = None) -> list[dict]:
    """Load reaction rules database."""
    if path is None:
        path = Path(__file__).resolve().parent.parent / "data" / "reaction_rules.json"
    with open(path) as f:
        return json.load(f)


def calibrate_stability(
    solver: HeuristicSolver, thermo_db: list[dict], physics_config: dict
) -> dict:
    """Validate stability predictions against thermodynamic ground truth.

    For species with known SMILES and delta_Hf:
    - Negative delta_Hf (exothermic formation) → more stable → higher expected score
    - Positive delta_Hf (endothermic formation) → less stable → lower expected score
    """
    results = []

    for species in thermo_db:
        smiles = species.get("smiles", "")
        delta_hf = species.get("delta_hf_kj_mol")

        if not smiles or delta_hf is None:
            continue

        predicted_stability = solver.predict_stability_score(smiles, physics_config)

        # Convert delta_Hf to a [0, 1] "ground truth stability" score
        # Very negative (< -500 kJ/mol) → very stable (1.0)
        # Very positive (> +200 kJ/mol) → very unstable (0.0)
        gt_stability = max(0.0, min(1.0, 1.0 - (delta_hf + 300) / 600))

        error = predicted_stability - gt_stability
        results.append({
            "name": species.get("name", "unknown"),
            "formula": species.get("formula", ""),
            "smiles": smiles,
            "delta_hf_kj_mol": delta_hf,
            "gt_stability": round(gt_stability, 3),
            "predicted_stability": round(predicted_stability, 3),
            "error": round(error, 3),
            "abs_error": round(abs(error), 3),
        })

    if not results:
        return {"error": "No species with SMILES and delta_Hf found"}

    errors = [r["error"] for r in results]
    abs_errors = [r["abs_error"] for r in results]
    mae = sum(abs_errors) / len(abs_errors)
    rmse = math.sqrt(sum(e ** 2 for e in errors) / len(errors))

    # R-squared
    gt_values = [r["gt_stability"] for r in results]
    pred_values = [r["predicted_stability"] for r in results]
    gt_mean = sum(gt_values) / len(gt_values)
    ss_res = sum((g - p) ** 2 for g, p in zip(gt_values, pred_values))
    ss_tot = sum((g - gt_mean) ** 2 for g in gt_values)
    r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    return {
        "num_species": len(results),
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r_squared": round(r_squared, 4),
        "details": results,
    }


def calibrate_enthalpy(
    solver: HeuristicSolver, reaction_rules: list[dict], physics_config: dict
) -> dict:
    """Validate enthalpy predictions against known reaction enthalpies."""
    results = []

    for rule in reaction_rules:
        known_enthalpy = rule.get("enthalpy_kj_mol")
        equation = rule.get("name", "")
        description = rule.get("description", "")

        if known_enthalpy is None or not equation:
            continue

        # Use the description or equation as input for enthalpy prediction
        predicted_enthalpy = solver.predict_enthalpy_delta(
            equation, physics_config=physics_config
        )

        error = predicted_enthalpy - known_enthalpy
        within_20 = abs(error) <= 20.0

        results.append({
            "name": equation,
            "description": description[:80],
            "known_enthalpy_kj_mol": known_enthalpy,
            "predicted_enthalpy_kj_mol": round(predicted_enthalpy, 1),
            "error_kj_mol": round(error, 1),
            "abs_error_kj_mol": round(abs(error), 1),
            "within_20_kj_mol": within_20,
        })

    if not results:
        return {"error": "No reaction rules with known enthalpy found"}

    abs_errors = [r["abs_error_kj_mol"] for r in results]
    errors = [r["error_kj_mol"] for r in results]
    mae = sum(abs_errors) / len(abs_errors)
    rmse = math.sqrt(sum(e ** 2 for e in errors) / len(errors))
    within_20_count = sum(1 for r in results if r["within_20_kj_mol"])
    within_20_pct = within_20_count / len(results) * 100

    return {
        "num_reactions": len(results),
        "mae_kj_mol": round(mae, 1),
        "rmse_kj_mol": round(rmse, 1),
        "within_20_kj_mol_pct": round(within_20_pct, 1),
        "within_20_kj_mol_count": within_20_count,
        "details": results,
    }


def generate_calibration_plots(
    stability_results: dict, enthalpy_results: dict, output_dir: Path
) -> None:
    """Generate calibration scatter plots (requires matplotlib)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        logger.warning("matplotlib not available; skipping plot generation")
        return

    # Plot 1: Stability calibration
    if "details" in stability_results:
        details = stability_results["details"]
        gt = [d["gt_stability"] for d in details]
        pred = [d["predicted_stability"] for d in details]

        fig, ax = plt.subplots(figsize=(6, 6))
        ax.scatter(gt, pred, s=30, alpha=0.6, edgecolors="black", linewidth=0.5)
        ax.plot([0, 1], [0, 1], "r--", label="Perfect calibration")
        ax.set_xlabel("Ground Truth Stability (from ΔHf)")
        ax.set_ylabel("Predicted Stability Score")
        ax.set_title(
            f"Stability Calibration (n={len(details)}, "
            f"R²={stability_results['r_squared']:.3f})"
        )
        ax.legend()
        ax.grid(True, alpha=0.3)
        ax.set_xlim(-0.05, 1.05)
        ax.set_ylim(-0.05, 1.05)

        plt.tight_layout()
        plt.savefig(output_dir / "stability_calibration.pdf", dpi=300, bbox_inches="tight")
        plt.close()
        logger.info(f"Saved: {output_dir / 'stability_calibration.pdf'}")

    # Plot 2: Enthalpy calibration
    if "details" in enthalpy_results:
        details = enthalpy_results["details"]
        known = [d["known_enthalpy_kj_mol"] for d in details]
        predicted = [d["predicted_enthalpy_kj_mol"] for d in details]

        fig, ax = plt.subplots(figsize=(6, 6))
        ax.scatter(known, predicted, s=30, alpha=0.6, edgecolors="black", linewidth=0.5)
        min_val = min(min(known), min(predicted)) - 50
        max_val = max(max(known), max(predicted)) + 50
        ax.plot([min_val, max_val], [min_val, max_val], "r--", label="Perfect prediction")
        ax.set_xlabel("Known ΔH (kJ/mol)")
        ax.set_ylabel("Predicted ΔH (kJ/mol)")
        ax.set_title(
            f"Enthalpy Calibration (n={len(details)}, "
            f"MAE={enthalpy_results['mae_kj_mol']:.1f} kJ/mol)"
        )
        ax.legend()
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(output_dir / "enthalpy_calibration.pdf", dpi=300, bbox_inches="tight")
        plt.close()
        logger.info(f"Saved: {output_dir / 'enthalpy_calibration.pdf'}")

    # Plot 3: Error distribution
    if "details" in stability_results:
        errors = [d["error"] for d in stability_results["details"]]
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.hist(errors, bins=20, edgecolor="black", alpha=0.7)
        ax.axvline(x=0, color="red", linestyle="--")
        ax.set_xlabel("Prediction Error (predicted - ground truth)")
        ax.set_ylabel("Count")
        ax.set_title("Stability Score Error Distribution")
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(output_dir / "error_distribution.pdf", dpi=300, bbox_inches="tight")
        plt.close()
        logger.info(f"Saved: {output_dir / 'error_distribution.pdf'}")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Validate ChemConsensus physics engine against NIST ground truth"
    )
    parser.add_argument("--output", type=str, default="results/calibration", help="Output directory")
    parser.add_argument("--thermo-db", type=str, default=None, help="Path to thermo_db.json")
    parser.add_argument("--reaction-rules", type=str, default=None, help="Path to reaction_rules.json")
    parser.add_argument("--no-plots", action="store_true", help="Skip plot generation")

    args = parser.parse_args(argv)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load physics config
    physics_manager = PhysicsManager()
    physics_config = physics_manager.config

    # Initialize solver
    solver = HeuristicSolver(physics_config)

    # Load ground truth data
    thermo_db = load_thermo_db(Path(args.thermo_db) if args.thermo_db else None)
    reaction_rules = load_reaction_rules(Path(args.reaction_rules) if args.reaction_rules else None)

    logger.info(f"Loaded {len(thermo_db)} species, {len(reaction_rules)} reaction rules")

    # Run calibration
    logger.info("Running stability calibration...")
    stability_results = calibrate_stability(solver, thermo_db, physics_config)
    logger.info(
        f"Stability: MAE={stability_results.get('mae', 'N/A')}, "
        f"RMSE={stability_results.get('rmse', 'N/A')}, "
        f"R²={stability_results.get('r_squared', 'N/A')}"
    )

    logger.info("Running enthalpy calibration...")
    enthalpy_results = calibrate_enthalpy(solver, reaction_rules, physics_config)
    logger.info(
        f"Enthalpy: MAE={enthalpy_results.get('mae_kj_mol', 'N/A')} kJ/mol, "
        f"Within 20 kJ/mol: {enthalpy_results.get('within_20_kj_mol_pct', 'N/A')}%"
    )

    # Save results
    combined = {
        "stability": stability_results,
        "enthalpy": enthalpy_results,
    }
    results_path = output_dir / "calibration_results.json"
    results_path.write_text(json.dumps(combined, indent=2, ensure_ascii=False))
    logger.info(f"Calibration results saved to {results_path}")

    # Generate plots
    if not args.no_plots:
        generate_calibration_plots(stability_results, enthalpy_results, output_dir)

    # Print summary table
    print("\n" + "=" * 60)
    print("PHYSICS ENGINE CALIBRATION SUMMARY")
    print("=" * 60)
    print(f"\nStability Score Validation ({stability_results.get('num_species', 0)} species):")
    print(f"  MAE:       {stability_results.get('mae', 'N/A')}")
    print(f"  RMSE:      {stability_results.get('rmse', 'N/A')}")
    print(f"  R-squared: {stability_results.get('r_squared', 'N/A')}")
    print(f"\nEnthalpy Prediction Validation ({enthalpy_results.get('num_reactions', 0)} reactions):")
    print(f"  MAE:            {enthalpy_results.get('mae_kj_mol', 'N/A')} kJ/mol")
    print(f"  RMSE:           {enthalpy_results.get('rmse_kj_mol', 'N/A')} kJ/mol")
    print(f"  Within 20 kJ/mol: {enthalpy_results.get('within_20_kj_mol_pct', 'N/A')}% "
          f"({enthalpy_results.get('within_20_kj_mol_count', 0)}/{enthalpy_results.get('num_reactions', 0)})")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
