"""Fetch thermodynamic data from NIST Chemistry WebBook for known reagents.

Extracts: enthalpy of formation, heat capacity, boiling point, vapor pressure.
Outputs JSON files to data/knowledge_base/thermo/nist/ for ChromaDB ingestion.

Usage:
  uv run python scripts/fetch_nist_thermo.py --sds-dir data/knowledge_base/supplier_sds/base/ --out data/knowledge_base/thermo/nist/
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

NIST_SEARCH_URL = "https://webbook.nist.gov/cgi/cbook.cgi"


def _fetch_nist_data(cas: str, name: str, client: httpx.Client) -> dict | None:
    """Fetch thermodynamic data from NIST WebBook by CAS number."""
    params = {
        "ID": cas,
        "Units": "SI",
        "Mask": "1",  # Thermodynamic data
        "Type": "JANAFG",  # Gas phase
    }
    try:
        resp = client.get(NIST_SEARCH_URL, params=params)
        if resp.status_code != 200:
            return None
        html = resp.text
    except Exception as exc:
        logger.warning(f"NIST fetch failed for {name} ({cas}): {exc}")
        return None

    result: dict = {"name": name, "cas": cas, "source": "NIST WebBook"}

    # Extract enthalpy of formation (ΔfH°)
    hf_match = re.search(
        r'f</sub>H.?(?:gas|liquid).*?(-?\d+\.?\d*)\s*(?:±\s*\d+\.?\d*)?\s*kJ/mol',
        html, re.DOTALL
    )
    if hf_match:
        result["enthalpy_formation_kj_mol"] = float(hf_match.group(1))

    # Extract heat capacity (Cp)
    cp_match = re.search(
        r'C<sub>p</sub>.*?(\d+\.?\d*)\s*J/mol', html, re.DOTALL
    )
    if cp_match:
        result["heat_capacity_j_mol_k"] = float(cp_match.group(1))

    # Extract boiling point
    bp_match = re.search(
        r'(?:Boiling|boiling)\s*(?:point|Point|Pt\.?).*?(\d+\.?\d*)\s*(?:°?\s*C|K)',
        html, re.DOTALL
    )
    if bp_match:
        val = float(bp_match.group(1))
        # If > 200, likely Kelvin
        if val > 200:
            val = round(val - 273.15, 1)
        result["boiling_point_c"] = val

    # Try alternative page for phase change data
    params2 = {"ID": cas, "Units": "SI", "Mask": "4", "Type": "ANTOINE"}
    try:
        resp2 = client.get(NIST_SEARCH_URL, params=params2)
        if resp2.status_code == 200:
            html2 = resp2.text
            # Antoine equation parameters for vapor pressure
            antoine_match = re.search(
                r'Antoine.*?(\d+\.?\d+)\s+(\d+\.?\d+)\s+(-?\d+\.?\d+)',
                html2, re.DOTALL
            )
            if antoine_match:
                result["antoine_A"] = float(antoine_match.group(1))
                result["antoine_B"] = float(antoine_match.group(2))
                result["antoine_C"] = float(antoine_match.group(3))
    except Exception:
        pass

    # Only return if we got at least one useful field
    useful_keys = {"enthalpy_formation_kj_mol", "heat_capacity_j_mol_k",
                   "boiling_point_c", "antoine_A"}
    if any(k in result for k in useful_keys):
        return result
    return None


def main():
    parser = argparse.ArgumentParser(description="Fetch NIST thermodynamic data")
    parser.add_argument("--sds-dir", type=Path, default=Path("data/knowledge_base/supplier_sds/base"))
    parser.add_argument("--out", type=Path, default=Path("data/knowledge_base/thermo/nist"))
    parser.add_argument("--rate-limit", type=float, default=0.5)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    # Load CAS numbers from existing SDS files
    reagents: list[tuple[str, str, str]] = []  # (name, cas, filename)
    for fpath in sorted(args.sds_dir.glob("*.json")):
        with open(fpath) as fh:
            sds = json.load(fh)
        cas = sds.get("cas_number")
        name = sds.get("name", fpath.stem)
        if cas:
            reagents.append((name, cas, fpath.stem))

    logger.info(f"Found {len(reagents)} reagents with CAS numbers")

    fetched = 0
    with httpx.Client(timeout=20, follow_redirects=True) as client:
        for i, (name, cas, stem) in enumerate(reagents):
            out_file = args.out / f"{stem}.json"
            if out_file.exists():
                continue

            data = _fetch_nist_data(cas, name, client)
            if data:
                with open(out_file, "w") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                fetched += 1
                logger.info(f"  [{i+1}/{len(reagents)}] {name}: OK")
            else:
                logger.debug(f"  [{i+1}/{len(reagents)}] {name}: no data")

            time.sleep(args.rate_limit)

            if (i + 1) % 30 == 0:
                logger.info(f"Progress: {i+1}/{len(reagents)}, fetched: {fetched}")

    logger.info(f"Done. Fetched thermodynamic data for {fetched}/{len(reagents)} reagents")


if __name__ == "__main__":
    main()
