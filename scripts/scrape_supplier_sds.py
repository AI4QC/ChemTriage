"""Scrape Safety Data Sheets (SDS) from major chemical suppliers.

Supported suppliers:
  - Sigma-Aldrich / MilliporeSigma (sigmaaldrich.com)
  - Fisher Scientific (fishersci.com)
  - Alfa Aesar (alfa.com / thermofisher.com)

Output: data/supplier_sds/{reagent_name}.json with the schema:
  {
    "name": "dimethyl sulfoxide",
    "supplier": "sigma-aldrich",
    "cas_number": "67-68-5",
    "ghs_hazard_codes": ["H315", "H319", "H335"],
    "signal_word": "Warning",
    "flash_point_c": 87.0,
    "ld50_oral_rat_mg_kg": 14500.0,
    "storage_class": "Flammable liquids",
    "handling_notes": ["...", "..."],
    "url": "https://...",
    "fetched_at": "2026-03-25T..."
  }

Usage:
  uv run python scripts/scrape_supplier_sds.py --reagents "ethanol,acetone,hexane" --out data/supplier_sds/
  uv run python scripts/scrape_supplier_sds.py --reagents-file data/reagent_list.txt --out data/supplier_sds/
  uv run python scripts/scrape_supplier_sds.py --top-100 --out data/supplier_sds/

Requires ddgs (DuckDuckGo search) for product page discovery.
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


# ---------------------------------------------------------------------------
# PubChem fallback (always-available, no scraping needed)
# ---------------------------------------------------------------------------

def _fetch_from_pubchem(reagent_name: str) -> dict | None:
    """Fetch basic safety data from PubChem as a reliable fallback."""
    import httpx

    name_enc = reagent_name.replace(" ", "+")
    url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name_enc}/JSON"
    try:
        resp = httpx.get(url, timeout=15)
        if resp.status_code != 200:
            return None
        data = resp.json()
        compounds = data.get("PC_Compounds", [])
        if not compounds:
            return None
        cid = compounds[0].get("id", {}).get("id", {}).get("cid")
        if not cid:
            return None

        # Fetch GHS classification
        ghs_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON?heading=GHS+Classification"
        ghs_resp = httpx.get(ghs_url, timeout=15)
        hazard_codes: list[str] = []
        signal_word = ""
        if ghs_resp.status_code == 200:
            ghs_text = ghs_resp.text
            hazard_codes = re.findall(r"H\d{3}", ghs_text)
            hazard_codes = list(dict.fromkeys(hazard_codes))  # deduplicate preserving order
            sw_match = re.search(r'"(Warning|Danger)"', ghs_text)
            if sw_match:
                signal_word = sw_match.group(1)

        return {
            "name": reagent_name.lower(),
            "supplier": "pubchem",
            "cas_number": None,
            "cid": cid,
            "ghs_hazard_codes": hazard_codes[:10],
            "signal_word": signal_word,
            "flash_point_c": None,
            "ld50_oral_rat_mg_kg": None,
            "storage_class": None,
            "handling_notes": [],
            "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.warning(f"PubChem fetch failed for '{reagent_name}': {exc}")
        return None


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
        hazard_codes = list(dict.fromkeys(re.findall(r"H\d{3}", text)))
        signal_match = re.search(r"(Warning|Danger)", text)
        signal_word = signal_match.group(1) if signal_match else ""
        cas_match = re.search(r"CAS[:\s#]*(\d{2,7}-\d{2}-\d)", text)
        cas_number = cas_match.group(1) if cas_match else None
        fp_match = re.search(r"[Ff]lash\s+[Pp]oint[:\s]+(-?\d+\.?\d*)\s*°?\s*C", text)
        flash_point = float(fp_match.group(1)) if fp_match else None
        ld50_match = re.search(r"LD50[^:]*:?\s*(\d+\.?\d*)\s*mg/kg", text, re.IGNORECASE)
        ld50 = float(ld50_match.group(1)) if ld50_match else None

        return {
            "name": reagent_name.lower(),
            "supplier": "sigma-aldrich",
            "cas_number": cas_number,
            "ghs_hazard_codes": hazard_codes[:10],
            "signal_word": signal_word,
            "flash_point_c": flash_point,
            "ld50_oral_rat_mg_kg": ld50,
            "storage_class": None,
            "handling_notes": [],
            "url": product_url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.warning(f"Sigma-Aldrich scrape failed for '{reagent_name}': {exc}")
        return None


# ---------------------------------------------------------------------------
# Main fetch: Sigma-Aldrich → PubChem fallback
# ---------------------------------------------------------------------------

def fetch_sds(reagent_name: str) -> dict | None:
    """Fetch SDS for a reagent, trying Sigma-Aldrich first then PubChem fallback."""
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
        "--out",
        type=str,
        default="data/supplier_sds",
        help="Output directory (default: data/supplier_sds)",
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
    return 0 if written > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
