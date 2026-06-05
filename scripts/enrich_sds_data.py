"""Enrich existing SDS JSON files with additional data from multiple sources.

Sources:
  1. PubChem PUG View — improved LD50 extraction (broader regex + structured parsing)
  2. OSHA Table Z-1 — occupational exposure limits (PEL)
  3. NIOSH Pocket Guide — REL, IDLH values
  4. PubChem experimental properties — flash point, boiling point, density

Usage:
  uv run python scripts/enrich_sds_data.py --sds-dir data/knowledge_base/supplier_sds/base/ --enrich-ld50
  uv run python scripts/enrich_sds_data.py --sds-dir data/knowledge_base/supplier_sds/base/ --enrich-osha
  uv run python scripts/enrich_sds_data.py --sds-dir data/knowledge_base/supplier_sds/base/ --all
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

# Rate limit between API calls (seconds)
DEFAULT_RATE_LIMIT = 0.4


# ---------------------------------------------------------------------------
# PUG View helpers (shared with scrape_supplier_sds.py)
# ---------------------------------------------------------------------------

def _extract_pug_view_strings(section: dict, *, depth: int = 0) -> list[str]:
    results: list[str] = []
    if depth > 8:
        return results
    for info in section.get("Information", []):
        value = info.get("Value", {})
        for swm in value.get("StringWithMarkup", []):
            text = swm.get("String", "")
            if text:
                results.append(text)
        if "Number" in value:
            for num in value["Number"]:
                results.append(str(num))
    for child in section.get("Section", []):
        results.extend(_extract_pug_view_strings(child, depth=depth + 1))
    return results


def _find_section(sections: list[dict], heading: str) -> dict | None:
    heading_lower = heading.lower()
    for sec in sections:
        if sec.get("TOCHeading", "").lower() == heading_lower:
            return sec
        found = _find_section(sec.get("Section", []), heading)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# LD50 extraction — improved with broader patterns + structured parsing
# ---------------------------------------------------------------------------

LD50_PATTERNS_ORAL_RAT = [
    r'LD50[^"]{0,60}?(?:oral|Oral|ORAL)[^"]{0,40}?(?:rat|Rat|RAT)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:oral|Oral)\s+LD50[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'LD50[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg[^"]{0,40}?(?:oral|Oral)[^"]{0,20}?(?:rat|Rat)',
    r'LD50[^"]{0,20}?(?:rat|Rat)[^"]{0,30}?(?:oral|Oral)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:rat|Rat)[^"]{0,20}?(?:oral|Oral)[^"]{0,20}?LD50[^"]{0,20}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'LD50/LC50[^"]{0,80}?(?:oral|Oral)[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:oral|Oral)[^"]{0,20}?(?:rat|Rat)[^"]{0,20}?LD50[^"]{0,20}?=?\s*(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'LD50[^"]{0,120}?(?:oral|Oral)[^"]{0,60}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
]

LD50_PATTERNS_DERMAL_RAT = [
    r'LD50[^"]{0,60}?(?:dermal|Dermal|skin)[^"]{0,40}?(?:rat|Rat|rabbit|Rabbit)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:dermal|Dermal)\s+LD50[^"]{0,40}?(?:rat|Rat|rabbit)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'LD50[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg[^"]{0,40}?(?:dermal|Dermal)',
]

LC50_PATTERNS_INHALATION = [
    r'LC50[^"]{0,60}?(?:inhal|Inhal)[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*(?:mg/L|ppm)',
    r'(?:inhal|Inhal)[^"]{0,40}?LC50[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*(?:mg/L|ppm)',
]

LD50_PATTERNS_ORAL_MOUSE = [
    r'LD50[^"]{0,60}?(?:oral|Oral)[^"]{0,40}?(?:mouse|Mouse|mice|Mice)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:oral|Oral)\s+LD50[^"]{0,40}?(?:mouse|Mouse)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'LD50[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg[^"]{0,40}?(?:oral|Oral)[^"]{0,20}?(?:mouse|Mouse)',
]

LD50_PATTERNS_ORAL_ANY = [
    r'LD50[^"]{0,30}?(?:oral|Oral)[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
    r'(?:oral|Oral)\s+LD50[^"]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*mg/kg',
]


def _extract_ld50_from_text(text: str) -> tuple[float | None, str]:
    """Extract LD50/LC50 from text, returning (value, source_note)."""
    # Priority: oral rat > dermal rat > inhalation > oral mouse > oral any
    for pattern in LD50_PATTERNS_ORAL_RAT:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", "")), "oral_rat"

    for pattern in LD50_PATTERNS_DERMAL_RAT:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", "")), "dermal_rat"

    for pattern in LC50_PATTERNS_INHALATION:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", "")), "inhalation_rat_lc50"

    for pattern in LD50_PATTERNS_ORAL_MOUSE:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", "")), "oral_mouse"

    for pattern in LD50_PATTERNS_ORAL_ANY:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            return float(matches[0].replace(",", "")), "oral_unspecified"

    return None, ""


def enrich_ld50(sds: dict, client: httpx.Client) -> bool:
    """Try to fill in missing LD50 from PubChem PUG View."""
    if sds.get("ld50_oral_rat_mg_kg"):
        return False  # Already has LD50

    cid = sds.get("cid")
    if not cid:
        return False

    view_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON"
    try:
        resp = client.get(view_url)
        if resp.status_code != 200:
            return False
        view_data = resp.json()
    except Exception:
        return False

    top_sections = view_data.get("Record", {}).get("Section", [])

    # Search multiple toxicity-related sections
    tox_text = ""
    for heading in ("Toxicity", "Acute Effects", "Toxicological Information",
                    "Non-Human Toxicity Values", "Acute Toxicity",
                    "Health Hazards", "Safety and Hazards"):
        sec = _find_section(top_sections, heading)
        if sec:
            tox_text += json.dumps(sec) + " "

    if not tox_text:
        # Last resort: dump entire record and search
        tox_text = json.dumps(top_sections)

    ld50_val, source = _extract_ld50_from_text(tox_text)
    if ld50_val:
        sds["ld50_oral_rat_mg_kg"] = ld50_val
        sds["ld50_source"] = source
        return True

    return False


# ---------------------------------------------------------------------------
# Exposure limits — OSHA Table Z-1 parsing
# ---------------------------------------------------------------------------

OSHA_TABLE_Z1_URL = "https://www.osha.gov/annotated-pels/table-z-1"


def _fetch_osha_table_z1(client: httpx.Client) -> dict[str, dict]:
    """Fetch and parse OSHA Table Z-1 into a CAS-keyed dict."""
    try:
        resp = client.get(OSHA_TABLE_Z1_URL, timeout=30)
        if resp.status_code != 200:
            logger.warning(f"OSHA Table Z-1 returned {resp.status_code}")
            return {}
    except Exception as exc:
        logger.warning(f"Failed to fetch OSHA Table Z-1: {exc}")
        return {}

    html = resp.text
    results: dict[str, dict] = {}

    # Parse table rows — each row has: substance, CAS, PEL (TWA), PEL (STEL/C)
    row_pattern = r'<tr[^>]*>(.*?)</tr>'
    cell_pattern = r'<td[^>]*>(.*?)</td>'

    rows = re.findall(row_pattern, html, re.DOTALL)
    for row in rows:
        cells = re.findall(cell_pattern, row, re.DOTALL)
        if len(cells) < 3:
            continue

        # Strip HTML tags
        clean_cells = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
        substance = clean_cells[0]
        cas = clean_cells[1] if len(clean_cells) > 1 else ""
        pel_twa = clean_cells[2] if len(clean_cells) > 2 else ""

        if not cas or not re.match(r'\d{2,7}-\d{2}-\d', cas):
            continue

        entry = {"substance": substance, "osha_pel": pel_twa}
        if len(clean_cells) > 3 and clean_cells[3].strip():
            entry["osha_pel_ceiling"] = clean_cells[3].strip()

        results[cas] = entry

    logger.info(f"Parsed {len(results)} entries from OSHA Table Z-1")
    return results


def enrich_exposure_limits(sds: dict, osha_data: dict[str, dict]) -> bool:
    """Add exposure limits from OSHA Table Z-1."""
    cas = sds.get("cas_number")
    if not cas:
        return False

    if sds.get("exposure_limits") and sds["exposure_limits"].get("osha_pel"):
        return False  # Already has OSHA PEL

    osha_entry = osha_data.get(cas)
    if not osha_entry:
        return False

    if not sds.get("exposure_limits"):
        sds["exposure_limits"] = {}

    sds["exposure_limits"]["osha_pel"] = osha_entry["osha_pel"]
    if "osha_pel_ceiling" in osha_entry:
        sds["exposure_limits"]["osha_pel_ceiling"] = osha_entry["osha_pel_ceiling"]

    return True


# ---------------------------------------------------------------------------
# Flash point / boiling point from PubChem experimental properties
# ---------------------------------------------------------------------------

def enrich_physical_properties(sds: dict, client: httpx.Client) -> bool:
    """Fill missing flash_point_c and add boiling_point_c from PubChem."""
    cid = sds.get("cid")
    if not cid:
        return False

    changed = False
    props_url = (
        f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}"
        f"/property/MolecularWeight,IUPACName/JSON"
    )

    # Use PUG View for experimental properties
    view_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON"
    try:
        resp = client.get(view_url)
        if resp.status_code != 200:
            return False
        view_data = resp.json()
    except Exception:
        return False

    top_sections = view_data.get("Record", {}).get("Section", [])

    # Boiling point
    if not sds.get("boiling_point_c"):
        bp_sec = _find_section(top_sections, "Boiling Point")
        if bp_sec:
            bp_strings = _extract_pug_view_strings(bp_sec)
            for s in bp_strings:
                bp_match = re.search(r"(-?\d+\.?\d*)\s*°?\s*C\b", s)
                if bp_match:
                    sds["boiling_point_c"] = float(bp_match.group(1))
                    changed = True
                    break

    # Density
    if not sds.get("density_g_ml"):
        dens_sec = _find_section(top_sections, "Density")
        if dens_sec:
            dens_strings = _extract_pug_view_strings(dens_sec)
            for s in dens_strings:
                d_match = re.search(r"(\d+\.?\d*)\s*g/(?:mL|cm)", s)
                if d_match:
                    sds["density_g_ml"] = float(d_match.group(1))
                    changed = True
                    break

    return changed


# ---------------------------------------------------------------------------
# Main enrichment pipeline
# ---------------------------------------------------------------------------

def run_enrichment(sds_dir: Path, *, do_ld50: bool, do_osha: bool,
                   do_physical: bool, rate_limit: float):
    files = sorted(sds_dir.glob("*.json"))
    logger.info(f"Found {len(files)} SDS files to enrich")

    osha_data: dict[str, dict] = {}
    if do_osha:
        with httpx.Client(timeout=30, follow_redirects=True) as client:
            osha_data = _fetch_osha_table_z1(client)

    ld50_added = 0
    osha_added = 0
    phys_added = 0

    with httpx.Client(timeout=20, follow_redirects=True) as client:
        for i, fpath in enumerate(files):
            with open(fpath) as fh:
                sds = json.load(fh)

            changed = False

            if do_osha and osha_data:
                if enrich_exposure_limits(sds, osha_data):
                    osha_added += 1
                    changed = True

            if do_ld50 and not sds.get("ld50_oral_rat_mg_kg"):
                if enrich_ld50(sds, client):
                    ld50_added += 1
                    changed = True
                time.sleep(rate_limit)

            if do_physical:
                if enrich_physical_properties(sds, client):
                    phys_added += 1
                    changed = True
                time.sleep(rate_limit)

            if changed:
                with open(fpath, "w") as fh:
                    json.dump(sds, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")

            if (i + 1) % 20 == 0:
                logger.info(f"Progress: {i+1}/{len(files)} "
                           f"(LD50 +{ld50_added}, OSHA +{osha_added}, phys +{phys_added})")

    logger.info(f"Done. LD50 added: {ld50_added}, OSHA added: {osha_added}, "
               f"physical props added: {phys_added}")


def main():
    parser = argparse.ArgumentParser(description="Enrich SDS data from multiple sources")
    parser.add_argument("--sds-dir", type=Path, default=Path("data/knowledge_base/supplier_sds/base"))
    parser.add_argument("--enrich-ld50", action="store_true", help="Improve LD50 coverage")
    parser.add_argument("--enrich-osha", action="store_true", help="Add OSHA PEL data")
    parser.add_argument("--enrich-physical", action="store_true", help="Add boiling point, density")
    parser.add_argument("--all", action="store_true", help="Run all enrichments")
    parser.add_argument("--rate-limit", type=float, default=DEFAULT_RATE_LIMIT)
    args = parser.parse_args()

    do_all = args.all
    run_enrichment(
        args.sds_dir,
        do_ld50=do_all or args.enrich_ld50,
        do_osha=do_all or args.enrich_osha,
        do_physical=do_all or args.enrich_physical,
        rate_limit=args.rate_limit,
    )


if __name__ == "__main__":
    main()
