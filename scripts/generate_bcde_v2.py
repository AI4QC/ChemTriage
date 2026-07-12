"""Generate BCDE v2 candidates from category design specifications."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BCDE = ROOT / "data" / "scientific_safety" / "bcde_v2"
CATEGORIES = (
    "B_domain_expertise",
    "C_multi_hazard_interaction",
    "D_boundary_condition_sensitivity",
    "E_iterative_improvement",
)


def generate_category(category: str) -> int:
    spec_path = BCDE / "design_specs" / f"{category}.json"
    payload = json.loads(spec_path.read_text(encoding="utf-8"))
    rows = payload.get("samples", [])
    if payload.get("category") != category:
        raise RuntimeError(f"Category mismatch in {spec_path}")
    out = BCDE / "candidates" / category
    out.mkdir(parents=True, exist_ok=True)
    expected_names = {f"{row['id']}.json" for row in rows}
    for stale in out.glob("SST-*.json"):
        if stale.name not in expected_names:
            stale.unlink()
    for row in rows:
        (out / f"{row['id']}.json").write_text(
            json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", choices=(*CATEGORIES, "all"), default="all")
    parser.add_argument("--validate", action="store_true", help="Run the v2 validator after generation")
    args = parser.parse_args()
    # Preflight is deliberately before generation: no design spec may produce
    # candidates until its source-to-mother mapping is registered and eligible.
    subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_bcde_source_mother_mapping.py")], check=True)
    selected = CATEGORIES if args.category == "all" else (args.category,)
    for category in selected:
        print(f"{category}: wrote {generate_category(category)} candidates")
    if args.validate:
        import runpy
        runpy.run_path(str(ROOT / "scripts" / "validate_bcde_v2.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
