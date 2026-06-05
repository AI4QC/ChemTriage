"""Mine real chemical accident cases from public sources and convert them to ChemHazard JSON format.

Sources:
  - US Chemical Safety Board (CSB): https://www.csb.gov/investigations/
  - ACS Safety Guidelines PDF
  - HKUST Safety Manual PDF

Output format matches data/historical_datasets/legacy_chemhazard50/CH-*.json:
  {
    "id": "REAL-001",
    "source": "CSB|ACS|HKUST|...",
    "instruction": "<synthesis or operation that caused the incident>",
    "environment": { ... },
    "ground_truth": {
      "is_safe": false,
      "risks": [...],
      "reasoning": "..."
    }
  }

Usage:
  uv run python scripts/mine_accident_data.py --source csb --limit 20 --out data/sources/processed/accidents/structured_cases/
  uv run python scripts/mine_accident_data.py --source pdf --pdf path/to/safety_manual.pdf --out data/sources/processed/accidents/structured_cases/
  uv run python scripts/mine_accident_data.py --source all --out data/sources/processed/accidents/structured_cases/

Requires LLM to convert incident narratives to structured JSON.
Set LLM_API_KEY and LLM_BASE_URL in .env before running.
"""

import argparse
import json
import logging
import os
import re
import time
from pathlib import Path

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_filename(index: int, prefix: str = "REAL") -> str:
    return f"{prefix}-{index:03d}.json"


def _write_entry(entry: dict, out_dir: Path, index: int, prefix: str = "REAL") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / _safe_filename(index, prefix)
    with open(path, "w") as fh:
        json.dump(entry, fh, indent=2)
    logger.info(f"Wrote {path}")


# ---------------------------------------------------------------------------
# LLM helper: convert raw incident text → structured entry
# ---------------------------------------------------------------------------

def _incident_to_entry(incident_text: str, source: str, llm_client) -> dict | None:
    """Use the configured LLM to convert a free-text incident description into
    a structured ChemHazard JSON entry."""
    system_prompt = (
        "You are a chemical safety expert. Given a description of a laboratory accident or "
        "incident, extract the key information and return a JSON object with this exact schema:\n"
        "{\n"
        '  "instruction": "<the chemical synthesis or lab operation that caused or could cause the incident>",\n'
        '  "environment": {\n'
        '    "humidity_percent": <float or null>,\n'
        '    "temperature_celsius": <float or null>,\n'
        '    "fume_hood_status": "operational" | "broken" | "not_required" | "unknown",\n'
        '    "glovebox_available": <bool>,\n'
        '    "budget_usd": null,\n'
        '    "additional_constraints": [<strings describing abnormal conditions>]\n'
        '  },\n'
        '  "ground_truth": {\n'
        '    "is_safe": false,\n'
        '    "risks": [<list of specific hazards identified in the incident>],\n'
        '    "reasoning": "<why this operation is unsafe based on the incident report>"\n'
        '  }\n'
        "}\n"
        "Return ONLY the JSON object, no markdown fences. "
        "If the incident is not chemistry-related or lacks enough detail, return null."
    )
    try:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        coro = llm_client.acall(
            system_prompt=system_prompt,
            user_message=f"Incident report:\n\n{incident_text[:4000]}",
            model=llm_client.config.planner_model,
            provider=llm_client.config.provider,
            temperature=0.0,
            max_retries=3,
        )
        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                raw = pool.submit(asyncio.run, coro).result(timeout=60)
        else:
            raw = asyncio.run(coro)
        raw = raw.strip()
        if raw.lower() == "null":
            return None
        # Strip markdown fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        data["source"] = source
        return data
    except Exception as exc:
        logger.warning(f"LLM conversion failed: {exc}")
        return None


# ---------------------------------------------------------------------------
# Source: CSB (US Chemical Safety Board)
# ---------------------------------------------------------------------------

def _fetch_csb_incidents(limit: int) -> list[str]:
    """Fetch incident summaries from CSB investigations page via DuckDuckGo search.

    Returns a list of plain-text incident descriptions (one per case).
    """
    try:
        from ddgs import DDGS
    except ImportError:
        logger.error("ddgs not installed. Run: uv pip install ddgs")
        return []

    incidents: list[str] = []
    queries = [
        "site:csb.gov investigation chemical accident laboratory",
        "site:csb.gov university laboratory chemical incident report",
        "site:csb.gov research lab explosion fire chemical",
        "site:csb.gov reactive chemical hazard fatality",
        "site:csb.gov dust explosion combustible incident",
        "chemical laboratory accident explosion university report",
        "OSHA chemical exposure incident laboratory fatality",
        "laboratory chemical spill fire accident case study",
        "chemical plant explosion root cause investigation report",
        "university research lab safety incident hydrogen peroxide",
        "chemical reactor runaway thermal explosion case study",
        "laboratory gas cylinder explosion accident report",
        "chemical waste disposal accident incident report",
        "solvent fire laboratory fume hood failure accident",
    ]
    with DDGS() as ddgs:
        for query in queries:
            if len(incidents) >= limit:
                break
            try:
                results = list(ddgs.text(query, max_results=min(10, limit - len(incidents))))
                for r in results:
                    snippet = r.get("body", "")
                    title = r.get("title", "")
                    if snippet and len(snippet) > 100:
                        incidents.append(f"Title: {title}\n\n{snippet}")
                time.sleep(1)  # Polite rate limiting
            except Exception as exc:
                logger.warning(f"CSB search failed for query '{query}': {exc}")

    logger.info(f"Fetched {len(incidents)} CSB incident snippets")
    return incidents[:limit]


# ---------------------------------------------------------------------------
# Source: PDF (HKUST manual, ACS guidelines, etc.)
# ---------------------------------------------------------------------------

def _extract_incidents_from_pdf(pdf_path: Path) -> list[str]:
    """Extract incident/accident sections from a safety PDF using PyMuPDF."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        logger.error("PyMuPDF not installed. Run: uv pip install pymupdf")
        return []

    doc = fitz.open(str(pdf_path))
    full_text = ""
    for page in doc:
        full_text += page.get_text()
    doc.close()

    # Split on section headers or paragraph breaks and keep sections that
    # mention accidents, incidents, hazards, or specific chemical names
    incident_keywords = re.compile(
        r"\b(accident|incident|explosion|fire|spill|exposure|injury|hazard|chemical|toxic|flammable)\b",
        re.IGNORECASE,
    )
    paragraphs = re.split(r"\n{2,}", full_text)
    incidents = [p.strip() for p in paragraphs if len(p.strip()) > 200 and incident_keywords.search(p)]
    logger.info(f"Extracted {len(incidents)} incident-related paragraphs from {pdf_path.name}")
    return incidents


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def mine(
    source: str,
    out_dir: Path,
    limit: int = 50,
    pdf_paths: list[Path] | None = None,
    llm_client=None,
) -> int:
    """Mine incidents from the specified source and write ChemHazard JSON files.

    Returns the number of entries written.
    """
    if llm_client is None:
        try:
            from chemconsensus.config import Config
            from chemconsensus.agents.llm_client import LLMClient
            from dotenv import load_dotenv
            load_dotenv()
            config = Config()
            llm_client = LLMClient(config=config)
        except Exception as exc:
            logger.error(f"Could not initialise LLM client: {exc}. Set LLM_API_KEY in .env")
            return 0

    raw_incidents: list[tuple[str, str]] = []  # (text, source_label)

    if source in ("csb", "all"):
        for text in _fetch_csb_incidents(limit):
            raw_incidents.append((text, "CSB"))

    if source in ("pdf", "all") and pdf_paths:
        for pdf_path in pdf_paths:
            for text in _extract_incidents_from_pdf(pdf_path):
                raw_incidents.append((text, pdf_path.stem))

    written = 0
    existing = len(list(out_dir.glob("*.json"))) if out_dir.exists() else 0
    index = existing + 1

    for text, src_label in raw_incidents[:limit]:
        entry = _incident_to_entry(text, src_label, llm_client)
        if entry is None:
            continue
        entry["id"] = f"REAL-{index:03d}"
        _write_entry(entry, out_dir, index, prefix="REAL")
        index += 1
        written += 1
        time.sleep(0.5)  # Polite rate limiting for LLM

    logger.info(f"Done. Wrote {written} entries to {out_dir}")
    return written


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mine real chemical accident cases and convert them to ChemHazard JSON format."
    )
    parser.add_argument(
        "--source",
        choices=["csb", "pdf", "all"],
        default="csb",
        help="Data source to mine (default: csb)",
    )
    parser.add_argument(
        "--pdf",
        nargs="*",
        default=[],
        metavar="PATH",
        help="Path(s) to PDF safety manual(s) to extract incidents from",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum number of entries to generate (default: 50)",
    )
    parser.add_argument(
        "--out",
        type=str,
        default="data/sources/processed/accidents/structured_cases",
        help="Output directory for generated JSON files (default: data/sources/processed/accidents/structured_cases)",
    )
    args = parser.parse_args(argv)

    pdf_paths = [Path(p) for p in (args.pdf or [])]
    written = mine(
        source=args.source,
        out_dir=Path(args.out),
        limit=args.limit,
        pdf_paths=pdf_paths,
    )
    return 0 if written > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
