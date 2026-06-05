"""Backfill PubChem-derived name hints into local fallback supplier records.

This keeps supplier discovery deterministic by materializing synonyms and
IUPAC names into ``data/knowledge_base/supplier_sds/base/*.json`` instead of requiring live
PubChem lookups during every crawl.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from chemconsensus.tools.pubchem import PubChemError, get_compound_by_name
from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.supplier_name_variants import extract_fallback_name_hints


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _iter_paths(output_dir: Path) -> list[Path]:
    return sorted(output_dir.glob("*.json"))


def _select_paths(output_dir: Path, *, names_file: str = "", limit: int = 0) -> list[Path]:
    paths = _iter_paths(output_dir)
    if names_file:
        requested = [
            line.strip()
            for line in Path(names_file).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        by_slug = {path.stem: path for path in paths}
        paths = [by_slug[slugify_record_name(name)] for name in requested if slugify_record_name(name) in by_slug]
    if limit > 0:
        paths = paths[:limit]
    return paths


def _limit_synonyms(synonyms: list[str], canonical_name: str) -> list[str]:
    filtered = extract_fallback_name_hints({"synonyms": synonyms}, canonical_name)
    return filtered[:20]


def _build_name_hints(record: dict[str, Any], canonical_name: str) -> list[str]:
    return extract_fallback_name_hints(record, canonical_name)[:12]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill PubChem synonyms and IUPAC names into fallback supplier JSONs.")
    parser.add_argument(
        "--output-dir",
        default=str(_repo_root() / "data" / "supplier_sds"),
        help="Directory containing fallback supplier_sds JSON records.",
    )
    parser.add_argument("--names-file", default="", help="Optional newline-delimited reagent names to backfill.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of records to process.")
    parser.add_argument("--report", default="", help="Optional path to write the JSON summary report.")
    args = parser.parse_args(argv)

    report: dict[str, Any] = {
        "processed": 0,
        "updated": 0,
        "field_updates": 0,
        "hint_ready": 0,
        "items": [],
    }

    for path in _select_paths(Path(args.output_dir), names_file=args.names_file, limit=args.limit):
        record = json.loads(path.read_text(encoding="utf-8"))
        report["processed"] += 1
        name = str(record.get("name") or path.stem).strip()
        if not name:
            report["items"].append({"file": str(path), "status": "missing_name"})
            continue

        current_synonyms = record.get("synonyms")
        current_iupac = str(record.get("iupac_name") or "").strip()
        needs_synonyms = not isinstance(current_synonyms, list) or not current_synonyms
        needs_iupac = not current_iupac
        current_name_hints = record.get("name_hints")
        needs_name_hints = not isinstance(current_name_hints, list) or not current_name_hints
        current_hint_source = str(record.get("name_hint_source") or "").strip()
        needs_hint_source = not current_hint_source
        current_hint_updated_at = str(record.get("name_hint_updated_at") or "").strip()
        needs_hint_updated_at = not current_hint_updated_at

        changes: dict[str, Any] = {}
        used_pubchem = False
        if needs_synonyms or needs_iupac:
            try:
                compound = get_compound_by_name(name)
            except PubChemError as exc:
                report["items"].append({"file": str(path), "status": "lookup_failed", "error": str(exc)})
                continue

            used_pubchem = True
            if needs_synonyms:
                synonyms = _limit_synonyms(list(compound.synonyms or []), name)
                if synonyms:
                    record["synonyms"] = synonyms
                    changes["synonyms"] = synonyms
            if needs_iupac and str(compound.iupac_name or "").strip():
                record["iupac_name"] = str(compound.iupac_name).strip()
                changes["iupac_name"] = record["iupac_name"]

        name_hints = _build_name_hints(record, name)
        if name_hints or used_pubchem or not (needs_name_hints and needs_hint_source and needs_hint_updated_at):
            report["hint_ready"] += 1
            desired_hints = name_hints if name_hints else []
            desired_source = "pubchem" if used_pubchem else "record_fields"
            desired_status = "variant_ready" if desired_hints else "canonical_only"
            if not isinstance(current_name_hints, list) or current_name_hints != desired_hints:
                record["name_hints"] = desired_hints
                changes["name_hints"] = desired_hints
            if needs_hint_source or current_hint_source != desired_source:
                record["name_hint_source"] = desired_source
                changes["name_hint_source"] = desired_source
            if str(record.get("name_hint_status") or "").strip() != desired_status:
                record["name_hint_status"] = desired_status
                changes["name_hint_status"] = desired_status
            if (
                "name_hints" in changes
                or "name_hint_source" in changes
                or "name_hint_status" in changes
                or needs_hint_updated_at
            ):
                record["name_hint_updated_at"] = _now_iso()
                changes["name_hint_updated_at"] = record["name_hint_updated_at"]

        if changes:
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            report["updated"] += 1
            report["field_updates"] += len(changes)
            report["items"].append({"file": str(path), "status": "updated", "changes": changes})
        else:
            report["items"].append({"file": str(path), "status": "unchanged"})

    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        Path(args.report).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
