"""Fetch Safety Data Sheets (SDS) for common lab reagents.

Data pipeline (per reagent):
  1. Try Sigma-Aldrich product page via DuckDuckGo search (optional, often rate-limited)
  2. Fall back to PubChem PUG REST (CID lookup) + PUG View (full compound record)
     - Extracts: CAS number, GHS hazard codes, flash point, LD50, handling notes

Output: data/knowledge_base/supplier_sds/base/{reagent_name}.json with the schema:
  {
    "name": "acetone",
    "supplier": "pubchem",
    "cas_number": "67-64-1",
    "cid": 180,
    "ghs_hazard_codes": ["H225", "H319", "H336"],
    "signal_word": "Danger",
    "flash_point_c": -18.0,
    "ld50_oral_rat_mg_kg": null,
    "storage_class": null,
    "handling_notes": ["Fireproof. Separated from ...", "..."],
    "url": "https://pubchem.ncbi.nlm.nih.gov/compound/180",
    "fetched_at": "2026-03-26T..."
  }

Usage:
  uv run python scripts/scrape_supplier_sds.py --reagents "ethanol,acetone,hexane" --out data/knowledge_base/supplier_sds/base/
  uv run python scripts/scrape_supplier_sds.py --reagents-file data/reagent_list.txt --out data/knowledge_base/supplier_sds/base/
  uv run python scripts/scrape_supplier_sds.py --top-100 --out data/knowledge_base/supplier_sds/base/

Requires: httpx (for PubChem API); ddgs (optional, for Sigma-Aldrich search).
"""

import argparse
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

# ---------------------------------------------------------------------------
# 100 most common academic chemistry lab reagents
# ---------------------------------------------------------------------------

TOP_100_REAGENTS = [
    "ethanol", "methanol", "acetone", "hexane", "dichloromethane",
    "chloroform", "diethyl ether", "ethyl acetate", "tetrahydrofuran", "toluene",
    "acetonitrile", "dimethyl sulfoxide", "dimethylformamide", "acetic acid", "hydrochloric acid",
    "sulfuric acid", "nitric acid", "sodium hydroxide", "potassium hydroxide", "ammonia",
    "hydrogen peroxide", "sodium chloride", "potassium chloride", "sodium carbonate", "sodium bicarbonate",
    "calcium chloride", "magnesium sulfate", "ammonium chloride", "sodium sulfate", "potassium permanganate",
    "iodine", "bromine", "phosphoric acid", "formic acid", "oxalic acid",
    "sodium borohydride", "lithium aluminum hydride", "triethylamine", "pyridine", "benzene",
    "tert-butanol", "isopropanol", "n-butanol", "acetaldehyde", "formaldehyde",
    "sodium azide", "lead nitrate", "mercury chloride", "cadmium chloride", "chromium trioxide",
    "benzaldehyde", "styrene", "aniline", "phenol", "cyclohexanone",
    "diisopropylethylamine", "boron trifluoride", "titanium tetrachloride", "zinc chloride", "ferric chloride",
    "copper sulfate", "silver nitrate", "palladium on carbon", "platinum oxide", "nickel chloride",
    "sodium metal", "potassium metal", "n-butyllithium", "tert-butyllithium", "phenyl lithium",
    "grignard reagent methylmagnesium bromide", "ethylmagnesium bromide", "phenylmagnesium bromide",
    "trimethylsilyl chloride", "tert-butyldimethylsilyl chloride", "pivaloyl chloride", "oxalyl chloride",
    "thionyl chloride", "phosphorus pentachloride", "phosphorus oxychloride",
    "acetic anhydride", "trifluoroacetic acid", "methanesulfonic acid", "p-toluenesulfonic acid",
    "triflylimide", "sodium hydride", "potassium tert-butoxide", "cesium carbonate",
    "1-hydroxybenzotriazole", "HATU", "HBTU", "DCC", "EDC",
    "Boc anhydride", "Fmoc chloride", "cbz chloride",
    "dimethyl sulfate", "diazomethane", "methyl iodide", "allyl bromide", "benzyl bromide",
    "sodium cyanide", "potassium cyanide", "hydrofluoric acid", "perchloric acid",
]

# Additional reagents commonly found in university chemistry labs
EXTENDED_REAGENTS = [
    # Solvents
    "pentane", "heptane", "petroleum ether", "xylene", "carbon tetrachloride",
    "1,4-dioxane", "2-propanol", "methyl tert-butyl ether", "diglyme",
    "1,2-dichloroethane", "nitromethane", "carbon disulfide", "dimethylacetamide",
    "N-methyl-2-pyrrolidone", "2-butanone", "diethylene glycol",
    # Acids & bases
    "triflic acid", "hydrobromic acid", "periodic acid", "chromic acid",
    "sodium methoxide", "potassium carbonate", "lithium hydroxide",
    "triethylamine hydrochloride", "DBU", "DMAP",
    # Oxidizers & reductants
    "sodium periodate", "m-CPBA", "Dess-Martin periodinane", "Jones reagent",
    "osmium tetroxide", "selenium dioxide", "TEMPO",
    "sodium cyanoborohydride", "DIBAL-H", "L-selectride",
    "samarium diiodide", "tin chloride",
    # Catalysts & ligands
    "Grubbs catalyst", "Hoveyda-Grubbs catalyst",
    "triphenylphosphine", "BINAP", "DPPF",
    "palladium acetate", "palladium chloride",
    "rhodium acetate", "ruthenium chloride",
    # Cross-coupling reagents
    "phenylboronic acid", "potassium trifluoroborate",
    "tributyltin hydride", "hexamethyldisilazane",
    # Common lab chemicals
    "glycerol", "sucrose", "citric acid", "tartaric acid",
    "urea", "thiourea", "imidazole", "EDTA",
    "sodium thiosulfate", "potassium iodide",
    "barium chloride", "lithium chloride",
    "celite", "silica gel", "molecular sieves",
    # Staining & indicators
    "potassium dichromate", "ninhydrin", "bromophenol blue",
    # Gases & volatile
    "diethylamine", "morpholine", "piperidine", "pyrrolidine",
    "acrolein", "acrylonitrile", "vinyl chloride",
    "ethylene oxide", "propylene oxide",
]


# ---------------------------------------------------------------------------
# PubChem PUG View — primary data source
# ---------------------------------------------------------------------------

def _extract_pug_view_strings(section: dict, *, depth: int = 0) -> list[str]:
    """Recursively extract all StringWithMarkup values from a PUG View section."""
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
    """Find a PUG View section by its TOCHeading (case-insensitive)."""
    heading_lower = heading.lower()
    for sec in sections:
        if sec.get("TOCHeading", "").lower() == heading_lower:
            return sec
        found = _find_section(sec.get("Section", []), heading)
        if found:
            return found
    return None


def _fetch_from_pubchem(reagent_name: str) -> dict | None:
    """Fetch comprehensive safety data from PubChem PUG REST + PUG View APIs.

    Extracts CAS number, GHS codes, flash point, LD50, and handling notes
    from the full compound record rather than just GHS classification.
    """
    import httpx
    from urllib.parse import quote

    if not reagent_name or not reagent_name.strip():
        logger.warning("Empty reagent name, skipping PubChem lookup")
        return None

    name_enc = quote(reagent_name, safe="")
    cid_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name_enc}/cids/JSON"

    with httpx.Client(timeout=20) as client:
        # Step 1: Resolve name → CID via PUG REST
        try:
            resp = client.get(cid_url)
            if resp.status_code != 200:
                return None
            cids = resp.json().get("IdentifierList", {}).get("CID", [])
            if not cids:
                return None
            cid = cids[0]
        except Exception as exc:
            logger.warning(f"PubChem CID lookup failed for '{reagent_name}': {exc}")
            return None

        # Step 2: Fetch full PUG View record (contains all safety data)
        view_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON"
        try:
            view_resp = client.get(view_url)
            if view_resp.status_code != 200:
                logger.warning(f"PUG View unavailable for CID {cid}")
                return {
                    "name": reagent_name.lower(),
                    "supplier": "pubchem",
                    "cas_number": None,
                    "cid": cid,
                    "ghs_hazard_codes": [],
                    "signal_word": "",
                    "flash_point_c": None,
                    "ld50_oral_rat_mg_kg": None,
                    "storage_class": None,
                    "handling_notes": [],
                    "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                }
            view_data = view_resp.json()
        except Exception as exc:
            logger.warning(f"PUG View fetch failed for CID {cid}: {exc}")
            return None

    try:
        top_sections = view_data.get("Record", {}).get("Section", [])

        # --- CAS Number ---
        cas_number = None
        cas_sec = _find_section(top_sections, "CAS")
        if cas_sec:
            cas_strings = _extract_pug_view_strings(cas_sec)
            for s in cas_strings:
                cas_match = re.match(r"\d{2,7}-\d{2}-\d\b", s)
                if cas_match:
                    cas_number = cas_match.group(0)
                    break

        # --- GHS Classification ---
        hazard_codes: list[str] = []
        signal_word = ""
        ghs_sec = _find_section(top_sections, "GHS Classification")
        if ghs_sec:
            ghs_text = json.dumps(ghs_sec)
            hazard_codes = list(dict.fromkeys(re.findall(r"\bH\d{3}\b",ghs_text)))
            sw_match = re.search(r'"(Warning|Danger)"', ghs_text)
            if sw_match:
                signal_word = sw_match.group(1)

        # --- Flash Point ---
        flash_point = None
        fp_sec = _find_section(top_sections, "Flash Point")
        if fp_sec:
            fp_strings = _extract_pug_view_strings(fp_sec)
            for s in fp_strings:
                # Try °C first
                fp_match = re.search(r"(-?\d+\.?\d*)\s*°?\s*C\b", s)
                if fp_match:
                    flash_point = float(fp_match.group(1))
                    break
                # Fall back to °F → convert to °C
                fp_f_match = re.search(r"(-?\d+\.?\d*)\s*°?\s*F\b", s)
                if fp_f_match:
                    flash_point = round((float(fp_f_match.group(1)) - 32) * 5 / 9, 1)
                    break

        # --- LD50 ---
        ld50_oral_rat = None
        tox_sec = _find_section(top_sections, "Toxicity")
        if not tox_sec:
            tox_sec = _find_section(top_sections, "Acute Effects")
        if not tox_sec:
            tox_sec = _find_section(top_sections, "Toxicological Information")
        if tox_sec:
            tox_text = json.dumps(tox_sec)
            # Try multiple LD50 patterns (PubChem formats vary widely):
            #   "LD50 Oral - rat - 5628 mg/kg"
            #   "LD50 (rat, oral) = 5628 mg/kg"
            #   "Oral LD50 Rat: 7060 mg/kg"
            #   "LD50: 27 mg/kg (oral, rat)"
            ld50_patterns = [
                r'LD50[^"]{0,60}?(?:oral|Oral)[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d+(?:[.,]\d+)?)\s*mg/kg',
                r'(?:oral|Oral)\s+LD50[^"]{0,40}?(?:rat|Rat)[^"]{0,30}?(\d+(?:[.,]\d+)?)\s*mg/kg',
                r'LD50[^"]{0,30}?(\d+(?:[.,]\d+)?)\s*mg/kg[^"]{0,40}?(?:oral|Oral)[^"]{0,20}?(?:rat|Rat)',
                r'LD50[^"]{0,20}?(?:rat|Rat)[^"]{0,30}?(?:oral|Oral)[^"]{0,30}?(\d+(?:[.,]\d+)?)\s*mg/kg',
            ]
            for pattern in ld50_patterns:
                ld50_matches = re.findall(pattern, tox_text, re.IGNORECASE)
                if ld50_matches:
                    ld50_oral_rat = float(ld50_matches[0].replace(",", ""))
                    break

        # --- Storage / Handling ---
        handling_notes: list[str] = []
        storage_class = None
        for heading in ("Storage", "Safe Storage", "Handling and Storage"):
            store_sec = _find_section(top_sections, heading)
            if store_sec:
                store_strings = _extract_pug_view_strings(store_sec)
                for s in store_strings:
                    clean = s.strip()
                    if 20 < len(clean) < 500 and clean not in handling_notes:
                        handling_notes.append(clean)
                break

        for heading in ("Cleanup and Disposal", "First Aid Measures", "Fire Fighting Measures"):
            aux_sec = _find_section(top_sections, heading)
            if aux_sec:
                aux_strings = _extract_pug_view_strings(aux_sec)
                for s in aux_strings:
                    clean = s.strip()
                    if 20 < len(clean) < 500 and clean not in handling_notes:
                        handling_notes.append(clean)

        handling_notes = handling_notes[:15]

    except Exception as exc:
        logger.warning(f"PUG View parsing failed for CID {cid}: {exc}")
        cas_number = None
        hazard_codes = []
        signal_word = ""
        flash_point = None
        ld50_oral_rat = None
        handling_notes = []
        storage_class = None

    return {
        "name": reagent_name.lower(),
        "supplier": "pubchem",
        "cas_number": cas_number,
        "cid": cid,
        "ghs_hazard_codes": hazard_codes[:10],
        "signal_word": signal_word,
        "flash_point_c": flash_point,
        "ld50_oral_rat_mg_kg": ld50_oral_rat,
        "storage_class": storage_class,
        "handling_notes": handling_notes,
        "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# Sigma-Aldrich product page scraper
# ---------------------------------------------------------------------------

def _scrape_sigma_aldrich(reagent_name: str) -> dict | None:
    """Attempt to scrape basic SDS info from Sigma-Aldrich product page."""
    try:
        from ddgs import DDGS
        import httpx

        query = f"site:sigmaaldrich.com {reagent_name} safety data sheet"
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=3))

        product_url = None
        for r in results:
            url = r.get("href", "")
            if "sigmaaldrich.com" in url and ("product" in url or "catalog" in url):
                product_url = url
                break

        if not product_url:
            return None

        resp = httpx.get(product_url, timeout=20, follow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 ChemConsensus-Safety-Research/1.0"
        })
        if resp.status_code != 200:
            return None

        text = resp.text

        # Try JSON-LD structured data first
        cas_number = None
        product_name = reagent_name
        jsonld_match = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', text, re.DOTALL)
        if jsonld_match:
            try:
                jsonld = json.loads(jsonld_match.group(1))
                if isinstance(jsonld, dict):
                    for prop in jsonld.get("additionalProperty", []):
                        if prop.get("name") == "CAS Number":
                            cas_number = prop.get("value")
                    product_name = jsonld.get("name", product_name)
            except:
                pass

        # Fallback to regex
        if not cas_number:
            cas_match = re.search(r"CAS[:\s#]*(\d{2,7}-\d{2}-\d)", text)
            cas_number = cas_match.group(1) if cas_match else None

        hazard_codes = list(dict.fromkeys(re.findall(r"\bH\d{3}\b",text)))
        signal_match = re.search(r"(Warning|Danger)", text)
        signal_word = signal_match.group(1) if signal_match else ""
        fp_match = re.search(r"[Ff]lash\s+[Pp]oint[:\s]+(-?\d+\.?\d*)\s*°?\s*C", text)
        flash_point = float(fp_match.group(1)) if fp_match else None
        ld50_match = re.search(r"LD50[^:]*:?\s*(\d+\.?\d*)\s*mg/kg", text, re.IGNORECASE)
        ld50 = float(ld50_match.group(1)) if ld50_match else None
        storage_match = re.search(r"Storage\s+[Cc]lass[:\s]+(\d+\.?\d*[A-Z]?)", text)
        storage_class = storage_match.group(1) if storage_match else None

        return {
            "name": product_name.lower(),
            "supplier": "sigma-aldrich",
            "cas_number": cas_number,
            "ghs_hazard_codes": hazard_codes[:10],
            "signal_word": signal_word,
            "flash_point_c": flash_point,
            "ld50_oral_rat_mg_kg": ld50,
            "storage_class": storage_class,
            "handling_notes": [],
            "url": product_url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.warning(f"Sigma-Aldrich scrape failed for '{reagent_name}': {exc}")
        return None


# ---------------------------------------------------------------------------
# Main fetch: Sigma-Aldrich → TCI → PubChem fallback
# ---------------------------------------------------------------------------


def fetch_sds(reagent_name: str) -> dict | None:
    """Fetch SDS for a reagent, trying Sigma-Aldrich first, then PubChem fallback."""
    entry = _scrape_sigma_aldrich(reagent_name)
    if entry and entry.get("ghs_hazard_codes"):
        return entry
    # Fallback to PubChem (always works, gives GHS codes)
    return _fetch_from_pubchem(reagent_name)


def scrape(
    reagent_names: list[str],
    out_dir: Path,
    skip_existing: bool = True,
    rate_limit_s: float = 2.0,
) -> int:
    """Scrape SDS for each reagent and write to out_dir.

    Returns the number of entries written.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written = 0

    for reagent_name in reagent_names:
        safe_name = re.sub(r"[^\w\-]", "_", reagent_name.lower().strip())
        out_path = out_dir / f"{safe_name}.json"

        if skip_existing and out_path.exists():
            logger.info(f"Skipping {reagent_name} (already cached)")
            continue

        logger.info(f"Fetching SDS for: {reagent_name}")
        entry = fetch_sds(reagent_name)

        if entry:
            with open(out_path, "w") as fh:
                json.dump(entry, fh, indent=2)
            written += 1
            logger.info(f"  → {out_path} ({len(entry.get('ghs_hazard_codes', []))} GHS codes)")
        else:
            logger.warning(f"  → No SDS data found for '{reagent_name}'")

        time.sleep(rate_limit_s)

    logger.info(f"Done. Wrote {written} SDS entries to {out_dir}")
    return written


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scrape Safety Data Sheets from Sigma-Aldrich / PubChem and store as JSON."
    )
    parser.add_argument(
        "--reagents",
        type=str,
        default=None,
        help="Comma-separated list of reagent names to fetch",
    )
    parser.add_argument(
        "--reagents-file",
        type=str,
        default=None,
        metavar="PATH",
        help="Text file with one reagent name per line",
    )
    parser.add_argument(
        "--top-100",
        action="store_true",
        help="Fetch SDS for the 100 most common academic lab reagents",
    )
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Fetch SDS for extended reagent list (~180 reagents: top-100 + additional)",
    )
    parser.add_argument(
        "--out",
        type=str,
        default="data/knowledge_base/supplier_sds/base",
        help="Output directory (default: data/knowledge_base/supplier_sds/base)",
    )
    parser.add_argument(
        "--no-skip",
        action="store_true",
        help="Re-fetch even if a cached file already exists",
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=2.0,
        metavar="SECONDS",
        help="Seconds to wait between requests (default: 2.0)",
    )
    args = parser.parse_args(argv)

    reagent_names: list[str] = []

    if args.top_100:
        reagent_names = list(TOP_100_REAGENTS)
    if args.extended:
        reagent_names = list(TOP_100_REAGENTS) + list(EXTENDED_REAGENTS)
    if args.reagents:
        reagent_names += [r.strip() for r in args.reagents.split(",") if r.strip()]
    if args.reagents_file:
        path = Path(args.reagents_file)
        if path.exists():
            reagent_names += [l.strip() for l in path.read_text().splitlines() if l.strip()]
        else:
            logger.error(f"Reagents file not found: {path}")
            return 1

    if not reagent_names:
        parser.error("Provide --reagents, --reagents-file, or --top-100")

    written = scrape(
        reagent_names=list(dict.fromkeys(reagent_names)),  # deduplicate
        out_dir=Path(args.out),
        skip_existing=not args.no_skip,
        rate_limit_s=args.rate_limit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
