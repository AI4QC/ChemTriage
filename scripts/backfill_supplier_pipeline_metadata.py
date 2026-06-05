"""Backfill existing supplier records with pipeline metadata, registry, and raw snapshots."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.supplier_adapters import get_supplier_canonical_name
from chemconsensus.tools.supplier_pipeline import (
    merge_existing_supplier_record_with_pipeline,
    run_supplier_pipeline,
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_output_dir(supplier: str) -> Path:
    canonical = get_supplier_canonical_name(supplier)
    slug_map = {
        "sigma-aldrich": "sigma",
        "fisher-scientific": "fisher",
        "acros-organics": "acros",
        "alfa-aesar": "alfa",
        "tci": "tci",
    }
    slug = slug_map.get(canonical, canonical.replace("-", "_"))
    return _repo_root() / "data" / f"supplier_sds_{slug}"


def _iter_record_paths(output_dir: Path, names_file: str = "") -> list[Path]:
    paths = sorted(output_dir.glob("*.json"))
    if not names_file:
        return paths
    requested_names = [
        line.strip()
        for line in Path(names_file).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    by_slug = {path.stem: path for path in paths}
    selected: list[Path] = []
    for name in requested_names:
        path = by_slug.get(slugify_record_name(name))
        if path is not None:
            selected.append(path)
    return selected


def _needs_backfill(record: dict[str, object]) -> bool:
    return any(
        record.get(field) in (None, "", [], {})
        for field in (
            "crawl_pipeline_status",
            "crawl_registry_replayable",
            "raw_html_snapshot_path",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill existing supplier records with pipeline metadata.")
    parser.add_argument("--supplier", required=True, help="Supplier key, e.g. tci, fisher, sigma, acros, alfa.")
    parser.add_argument("--output-dir", default="", help="Supplier record directory to backfill in place.")
    parser.add_argument("--fallback-dir", default="data/knowledge_base/supplier_sds/base", help="Fallback supplier record directory.")
    parser.add_argument("--snapshot-dir", default="data/cache/supplier_raw_pages", help="Directory for raw HTML snapshots.")
    parser.add_argument("--registry-path", default="data/cache/supplier_url_registry.json", help="Path to the supplier URL registry JSON.")
    parser.add_argument("--names-file", default="", help="Optional newline-delimited reagent names to backfill.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of records to process.")
    parser.add_argument("--only-missing-metadata", action="store_true", help="Only process records missing crawl metadata.")
    parser.add_argument("--report", default="", help="Optional path for a JSON summary report.")
    parser.add_argument("--max-results", type=int, default=8, help="Discovery candidate cap per supplier.")
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir(args.supplier)
    record_paths = _iter_record_paths(output_dir, names_file=args.names_file)
    if args.only_missing_metadata:
        filtered: list[Path] = []
        for path in record_paths:
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(record, dict) and _needs_backfill(record):
                filtered.append(path)
        record_paths = filtered
    if args.limit > 0:
        record_paths = record_paths[: args.limit]

    report: dict[str, object] = {
        "supplier": args.supplier,
        "processed": 0,
        "backfilled": 0,
        "failed": 0,
        "items": [],
    }

    for path in record_paths:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            report["failed"] = int(report["failed"]) + 1
            report["items"].append({"name": path.stem, "status": "read_failed"})
            continue
        if not isinstance(existing, dict):
            report["failed"] = int(report["failed"]) + 1
            report["items"].append({"name": path.stem, "status": "invalid_record"})
            continue

        name = str(existing.get("name") or path.stem.replace("_", " ")).strip()
        pipeline_result = run_supplier_pipeline(
            args.supplier,
            name,
            fallback_dir=args.fallback_dir,
            seed_candidate=existing,
            snapshot_dir=args.snapshot_dir,
            registry_path=args.registry_path,
            prefer_registry=True,
            prefer_snapshot=True,
            max_results=args.max_results,
        )
        report["processed"] = int(report["processed"]) + 1

        normalized = pipeline_result.get("normalized_record")
        if not isinstance(normalized, dict):
            report["failed"] = int(report["failed"]) + 1
            report["items"].append(
                {
                    "name": name,
                    "status": "pipeline_failed",
                    "pipeline_status": pipeline_result.get("pipeline_status"),
                }
            )
            continue

        merged = merge_existing_supplier_record_with_pipeline(existing, normalized, pipeline_result)
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        report["backfilled"] = int(report["backfilled"]) + 1
        report["items"].append(
            {
                "name": name,
                "status": "backfilled",
                "pipeline_status": pipeline_result.get("pipeline_status"),
                "completeness_status": merged.get("crawl_completeness_status"),
                "replayable": merged.get("crawl_registry_replayable"),
            }
        )

    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
