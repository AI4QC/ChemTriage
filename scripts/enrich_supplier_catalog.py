"""Bulk-enrich supplier fallback records via a unified supplier adapter registry.

Usage:
  uv run python scripts/enrich_supplier_catalog.py --supplier tci
  uv run python scripts/enrich_supplier_catalog.py --supplier fisher --limit 20 --ingest
  uv run python scripts/enrich_supplier_catalog.py --supplier fisher --names-file captures/fisher_priority_batch1.txt
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path

from chemconsensus.tools.catalog_target_policy import resolve_catalog_target_policy
from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools import supplier_pipeline
from chemconsensus.tools.supplier_adapters import (
    generate_supplier_name_variants,
    get_supplier_canonical_name,
    refresh_supplier_candidate_from_existing_record,
)


_AUTO_HIGH_VALUE_TOKENS = {
    "acid",
    "azide",
    "borohydride",
    "bromide",
    "carbonate",
    "chloride",
    "chromate",
    "chromium",
    "cyanide",
    "dichromate",
    "hydride",
    "hydroxide",
    "iodide",
    "lead",
    "mercury",
    "metal",
    "nickel",
    "nitrate",
    "oxid",
    "oxide",
    "palladium",
    "permanganate",
    "periodate",
    "phosphorus",
    "potassium",
    "selenium",
    "silver",
    "sodium",
    "sulfate",
    "sulfide",
    "thionyl",
    "titanium",
    "triflic",
}
_AUTO_LOW_YIELD_TOKENS = {
    "benzene",
    "binap",
    "boc",
    "butanol",
    "catalyst",
    "cbz",
    "dess",
    "dibal",
    "dppf",
    "diazomethane",
    "fmoc",
    "grubbs",
    "hatu",
    "hbtu",
    "heptane",
    "hexane",
    "hoveyda",
    "mtbe",
    "molecular",
    "pentane",
    "rhodium",
    "ruthenium",
    "samarium",
    "selectride",
    "selenium",
    "sieves",
    "solvent",
    "styrene",
    "titanium",
    "toluene",
    "tributyltin",
    "trimethylsilyl",
    "triflic",
}
_AUTO_BATCH_HISTORY_ENV = "CHEMCONSENSUS_SUPPLIER_AUTO_BATCH_HISTORY"
_REFERENCE_SUPPLIER_WEIGHTS: dict[str, dict[str, int]] = {
    "acros-organics": {
        "fisher-scientific": 3,
        "sigma-aldrich": 1,
        "tci": 0,
    },
    "alfa-aesar": {
        "fisher-scientific": 3,
        "sigma-aldrich": 1,
        "tci": 0,
    },
    "fisher-scientific": {
        "sigma-aldrich": 2,
        "acros-organics": 2,
        "alfa-aesar": 2,
        "tci": 1,
    },
    "sigma-aldrich": {
        "fisher-scientific": 2,
        "acros-organics": 1,
        "alfa-aesar": 1,
        "tci": 1,
    },
    "tci": {
        "sigma-aldrich": 1,
        "fisher-scientific": 1,
        "acros-organics": 1,
        "alfa-aesar": 1,
    },
}


def _default_input_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "supplier_sds"


def _default_output_dir(supplier: str) -> Path:
    slug = supplier.strip().lower().replace("-", "_")
    return Path(__file__).resolve().parent.parent / "data" / f"supplier_sds_{slug}"


def _repo_data_root() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def _paired_output_dir(supplier: str, *, output_dir: Path | None = None) -> Path | None:
    if output_dir is not None and output_dir.parent.resolve() != _repo_data_root().resolve():
        return None
    canonical = get_supplier_canonical_name(supplier)
    root = _repo_data_root()
    if canonical == "acros-organics":
        return root / "supplier_sds_alfa"
    if canonical == "alfa-aesar":
        return root / "supplier_sds_acros"
    return None


def _resolve_auto_batch_history_path(*, output_dir: Path, explicit: str = "") -> Path | None:
    if explicit:
        return Path(explicit)
    if env_path := os.environ.get(_AUTO_BATCH_HISTORY_ENV):
        return Path(env_path)
    if output_dir.parent.resolve() == _repo_data_root().resolve():
        return _repo_data_root() / "cache" / "supplier_auto_batch_history.json"
    return None


def _empty_auto_batch_history() -> dict[str, object]:
    return {"suppliers": {}}


def _load_auto_batch_history(path: Path | None) -> dict[str, object]:
    if path is None or not path.exists():
        return _empty_auto_batch_history()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_auto_batch_history()
    if not isinstance(payload, dict):
        return _empty_auto_batch_history()
    suppliers = payload.get("suppliers")
    if not isinstance(suppliers, dict):
        return _empty_auto_batch_history()
    return payload


def _get_supplier_history_state(history: dict[str, object], supplier: str) -> dict[str, object]:
    suppliers = history.setdefault("suppliers", {})
    if not isinstance(suppliers, dict):
        suppliers = {}
        history["suppliers"] = suppliers
    canonical = get_supplier_canonical_name(supplier)
    state = suppliers.setdefault(canonical, {"names": {}, "tokens": {}})
    if not isinstance(state, dict):
        state = {"names": {}, "tokens": {}}
        suppliers[canonical] = state
    state.setdefault("names", {})
    state.setdefault("tokens", {})
    return state


def _persist_auto_batch_history(path: Path | None, history: dict[str, object]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _update_auto_batch_history(path: Path | None, *, supplier: str, report: dict[str, object]) -> None:
    if path is None:
        return
    history = _load_auto_batch_history(path)
    state = _get_supplier_history_state(history, supplier)
    names = state.setdefault("names", {})
    tokens = state.setdefault("tokens", {})
    if not isinstance(names, dict) or not isinstance(tokens, dict):
        return

    for item in report.get("items", []):
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").strip().lower()
        if status not in {"enriched", "not_found"}:
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        slug = slugify_record_name(name)
        name_state = names.setdefault(
            slug,
            {
                "attempts": 0,
                "hits": 0,
                "misses": 0,
                "consecutive_misses": 0,
                "last_status": "",
            },
        )
        if not isinstance(name_state, dict):
            continue
        name_state["attempts"] = int(name_state.get("attempts", 0)) + 1
        if status == "enriched":
            name_state["hits"] = int(name_state.get("hits", 0)) + 1
            name_state["consecutive_misses"] = 0
        else:
            name_state["misses"] = int(name_state.get("misses", 0)) + 1
            name_state["consecutive_misses"] = int(name_state.get("consecutive_misses", 0)) + 1
        name_state["last_status"] = status

        for token in set(slug.split("_")):
            token_state = tokens.setdefault(token, {"attempts": 0, "hits": 0, "misses": 0})
            if not isinstance(token_state, dict):
                continue
            token_state["attempts"] = int(token_state.get("attempts", 0)) + 1
            if status == "enriched":
                token_state["hits"] = int(token_state.get("hits", 0)) + 1
            else:
                token_state["misses"] = int(token_state.get("misses", 0)) + 1

    _persist_auto_batch_history(path, history)


def _reference_supplier_score(slug: str, *, supplier: str, output_dir: Path) -> int:
    if output_dir.parent.resolve() != _repo_data_root().resolve():
        return 0
    canonical = get_supplier_canonical_name(supplier)
    weights = _REFERENCE_SUPPLIER_WEIGHTS.get(canonical, {})
    root = _repo_data_root()
    supplier_dirs = {
        "sigma-aldrich": root / "supplier_sds_sigma",
        "fisher-scientific": root / "supplier_sds_fisher",
        "tci": root / "supplier_sds_tci",
        "acros-organics": root / "supplier_sds_acros",
        "alfa-aesar": root / "supplier_sds_alfa",
    }
    score = 0
    for supplier_name, directory in supplier_dirs.items():
        if supplier_name == canonical:
            continue
        if (directory / f"{slug}.json").exists():
            score += weights.get(supplier_name, 1)
    return score


def _count_output_tokens(directory: Path | None) -> Counter[str]:
    counter: Counter[str] = Counter()
    if directory is None or not directory.exists():
        return counter
    for path in directory.glob("*.json"):
        for token in set(path.stem.split("_")):
            counter[token] += 1
    return counter


def _build_token_yield_priors(source_files: list[Path], *, supplier: str, output_dir: Path) -> dict[str, int]:
    total_counts: Counter[str] = Counter()
    for path in source_files:
        for token in set(path.stem.split("_")):
            total_counts[token] += 1

    own_counts = _count_output_tokens(output_dir)
    sibling_counts = _count_output_tokens(_paired_output_dir(supplier, output_dir=output_dir))

    priors: dict[str, int] = {}
    for token, total in total_counts.items():
        if total <= 0:
            continue
        own_hits = own_counts.get(token, 0)
        sibling_hits = sibling_counts.get(token, 0)
        own_ratio = own_hits / total
        sibling_ratio = sibling_hits / total

        if own_hits >= 4 and own_ratio >= 0.5:
            priors[token] = 3
        elif own_hits >= 2 and own_ratio >= 0.4:
            priors[token] = 2
        elif own_hits >= 1 and own_ratio >= 0.5:
            priors[token] = 1
        elif own_hits == 0 and sibling_hits >= 3 and sibling_ratio >= 0.5:
            priors[token] = 1

    return priors


def _build_auto_batch_context(
    source_files: list[Path],
    *,
    supplier: str,
    output_dir: Path,
    history_path: Path | None,
) -> dict[str, object]:
    history = _load_auto_batch_history(history_path)
    supplier_state = _get_supplier_history_state(history, supplier)
    return {
        "token_priors": _build_token_yield_priors(source_files, supplier=supplier, output_dir=output_dir),
        "name_history": supplier_state.get("names", {}),
        "token_history": supplier_state.get("tokens", {}),
    }


def _has_existing_supplier_variant(path: Path, *, supplier: str, output_dir: Path) -> bool:
    try:
        fallback_record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        fallback_record = {"name": path.stem.replace("_", " ")}
    name = str(fallback_record.get("name") or path.stem.replace("_", " ")).strip()
    canonical_variants = {
        slugify_record_name(variant)
        for variant in generate_supplier_name_variants(supplier, name, fallback_record=fallback_record)
    }
    canonical_variants.add(path.stem)
    sibling_dir = _paired_output_dir(supplier, output_dir=output_dir)

    for variant_slug in canonical_variants:
        if (output_dir / f"{variant_slug}.json").exists():
            return True
        if sibling_dir is not None and (sibling_dir / f"{variant_slug}.json").exists():
            return True
    return False


def _score_auto_batch_path(
    path: Path,
    *,
    supplier: str,
    output_dir: Path,
    context: dict[str, object] | None = None,
) -> tuple[int, str]:
    slug = path.stem
    name = slug.replace("_", " ")
    tokens = set(slug.replace("_", " ").split())
    score = 0

    if _has_existing_supplier_variant(path, supplier=supplier, output_dir=output_dir):
        score -= 12
    elif not (output_dir / path.name).exists():
        score += 6
    else:
        score -= 8

    sibling_dir = _paired_output_dir(supplier, output_dir=output_dir)
    if sibling_dir is not None and not (sibling_dir / path.name).exists():
        score += 3

    score += sum(1 for token in tokens if token in _AUTO_HIGH_VALUE_TOKENS)
    score -= sum(1 for token in tokens if token in _AUTO_LOW_YIELD_TOKENS)

    try:
        fallback_record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        fallback_record = {"name": name}
    variants = generate_supplier_name_variants(supplier, name, fallback_record=fallback_record)
    if len({variant.lower() for variant in variants}) > 1:
        score += 2

    reference_score = _reference_supplier_score(slug, supplier=supplier, output_dir=output_dir)
    score += min(reference_score, 5)

    if any(token in tokens for token in {"palladium", "rhodium", "ruthenium", "platinum"}):
        score += 2
    if any(token in tokens for token in {"cyanide", "hydride", "azide", "borohydride"}):
        score += 2
    if reference_score <= 1 and any(token in tokens for token in _AUTO_LOW_YIELD_TOKENS):
        score -= 4

    context = context or {}
    token_priors = context.get("token_priors", {})
    if isinstance(token_priors, dict):
        score += sum(int(token_priors.get(token, 0)) for token in tokens)

    name_history = context.get("name_history", {})
    if isinstance(name_history, dict):
        name_state = name_history.get(slug, {})
        if isinstance(name_state, dict):
            hits = int(name_state.get("hits", 0))
            misses = int(name_state.get("misses", 0))
            consecutive_misses = int(name_state.get("consecutive_misses", 0))
            score += min(hits, 2) * 3
            score -= min(misses, 3) * 3
            if consecutive_misses >= 1:
                score -= 4
            if misses >= 2 and hits == 0:
                score -= 2
            if consecutive_misses >= 2:
                score -= 4 + min(consecutive_misses - 2, 2) * 2

    token_history = context.get("token_history", {})
    if isinstance(token_history, dict):
        token_bonus = 0
        token_penalty = 0
        for token in tokens:
            token_state = token_history.get(token, {})
            if not isinstance(token_state, dict):
                continue
            attempts = int(token_state.get("attempts", 0))
            hits = int(token_state.get("hits", 0))
            if attempts < 3:
                continue
            hit_rate = hits / attempts if attempts else 0.0
            if hit_rate >= 0.66:
                token_bonus += 1
            elif hit_rate <= 0.2:
                token_penalty += 1
        score += min(token_bonus, 3)
        score -= min(token_penalty, 2)

    return score, slug


def _select_auto_batch_paths(
    source_files: list[Path],
    *,
    supplier: str,
    output_dir: Path,
    batch_size: int,
    history_path: Path | None = None,
) -> list[Path]:
    eligible_source_files: list[Path] = []
    for path in source_files:
        try:
            fallback_record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            fallback_record = {"name": path.stem.replace("_", " ")}
        reagent_name = str(fallback_record.get("name") or path.stem.replace("_", " ")).strip()
        if resolve_catalog_target_policy(reagent_name, fallback_record):
            continue
        eligible_source_files.append(path)

    context = _build_auto_batch_context(
        eligible_source_files,
        supplier=supplier,
        output_dir=output_dir,
        history_path=history_path,
    )
    ranked = sorted(
        eligible_source_files,
        key=lambda path: _score_auto_batch_path(
            path,
            supplier=supplier,
            output_dir=output_dir,
            context=context,
        ),
        reverse=True,
    )
    return ranked[:batch_size]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bulk-enrich current reagent records with supplier catalog metadata.")
    parser.add_argument("--supplier", required=True, help="Supplier adapter key, e.g. sigma, tci, alfa, fisher, millipore, acros.")
    parser.add_argument("--input-dir", default=str(_default_input_dir()), help="Directory containing fallback supplier JSON records.")
    parser.add_argument("--output-dir", default="", help="Directory to write supplier-enriched JSON records.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of records to process.")
    parser.add_argument("--names-file", default="", help="Optional newline-delimited reagent names to prioritize/process in the given order.")
    parser.add_argument("--auto-batch", type=int, default=0, help="Auto-select a high-value batch of missing reagents for this supplier.")
    parser.add_argument("--history-file", default="", help="Optional JSON file used to persist auto-batch hit/miss history.")
    parser.add_argument("--ingest", action="store_true", help="Ingest the written records into safety_guidelines.")
    parser.add_argument("--report", default="", help="Optional path for a JSON summary report.")
    parser.add_argument("--only-missing", action="store_true", help="Only process fallback records without an enriched file.")
    parser.add_argument("--snapshot-dir", default="", help="Optional directory for raw HTML snapshots.")
    parser.add_argument("--registry-path", default="", help="Optional path for the supplier URL registry.")
    parser.add_argument("--no-registry", action="store_true", help="Disable registry lookup/update for this run.")
    parser.add_argument("--no-snapshot-cache", action="store_true", help="Disable snapshot replay and cache writes for this run.")
    parser.add_argument("--max-results", type=int, default=8, help="Max discovery results to inspect for each reagent.")
    parser.add_argument(
        "--min-completeness",
        choices=("sparse", "partial", "complete"),
        default="sparse",
        help="Minimum completeness status required before writing a supplier record.",
    )
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir(args.supplier)
    output_dir.mkdir(parents=True, exist_ok=True)
    history_path = _resolve_auto_batch_history_path(output_dir=output_dir, explicit=args.history_file)
    snapshot_dir = Path(args.snapshot_dir) if args.snapshot_dir else None
    registry_path = Path(args.registry_path) if args.registry_path else None

    source_files = sorted(input_dir.glob("*.json"))
    if args.names_file:
        requested_names = [
            line.strip()
            for line in Path(args.names_file).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        files_by_slug = {path.stem: path for path in source_files}
        prioritized: list[Path] = []
        seen_paths: set[Path] = set()
        for name in requested_names:
            path = files_by_slug.get(slugify_record_name(name))
            if path and path not in seen_paths:
                prioritized.append(path)
                seen_paths.add(path)
        source_files = prioritized
    elif args.auto_batch > 0:
        source_files = _select_auto_batch_paths(
            source_files,
            supplier=args.supplier,
            output_dir=output_dir,
            batch_size=args.auto_batch,
            history_path=history_path,
        )
    if args.only_missing:
        source_files = [path for path in source_files if not (output_dir / path.name).exists()]
    if args.limit > 0:
        source_files = source_files[: args.limit]

    report: dict[str, object] = {
        "supplier": args.supplier,
        "processed": 0,
        "enriched": 0,
        "not_found": 0,
        "blocked": 0,
        "rejected": 0,
        "items": [],
    }
    written_paths: list[Path] = []

    for source_file in source_files:
        fallback_record = json.loads(source_file.read_text(encoding="utf-8"))
        name = str(fallback_record.get("name") or source_file.stem.replace("_", " ")).strip()
        existing_path = output_dir / source_file.name
        seed_candidate = None
        if existing_path.exists():
            try:
                existing_record = json.loads(existing_path.read_text(encoding="utf-8"))
            except Exception:
                existing_record = None
            if isinstance(existing_record, dict):
                seed_candidate = refresh_supplier_candidate_from_existing_record(args.supplier, existing_record)
        pipeline_result = supplier_pipeline.run_supplier_pipeline(
            args.supplier,
            name,
            fallback_dir=input_dir,
            seed_candidate=seed_candidate,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
            prefer_registry=not args.no_registry,
            prefer_snapshot=not args.no_snapshot_cache,
            max_results=args.max_results,
        )
        report["processed"] = int(report["processed"]) + 1
        normalized_record = pipeline_result.get("normalized_record")
        if not isinstance(normalized_record, dict):
            target_policy = pipeline_result.get("target_policy")
            if isinstance(target_policy, dict):
                report["blocked"] = int(report["blocked"]) + 1
                report["items"].append(
                    {
                        "name": name,
                        "status": "blocked",
                        "pipeline_status": pipeline_result.get("pipeline_status"),
                        "classification": target_policy.get("classification"),
                        "reason": target_policy.get("reason"),
                    }
                )
                continue
            report["not_found"] = int(report["not_found"]) + 1
            report["items"].append(
                {
                    "name": name,
                    "status": "not_found",
                    "pipeline_status": pipeline_result.get("pipeline_status"),
                }
            )
            continue

        completeness_status = str(pipeline_result.get("completeness", {}).get("status") or "").strip().lower()
        if not supplier_pipeline.meets_min_completeness(completeness_status, args.min_completeness):
            report["rejected"] = int(report["rejected"]) + 1
            report["items"].append(
                {
                    "name": name,
                    "status": "rejected",
                    "pipeline_status": pipeline_result.get("pipeline_status"),
                    "completeness_status": completeness_status,
                    "required_min_completeness": args.min_completeness,
                }
            )
            continue

        merged = supplier_pipeline.annotate_supplier_record_with_pipeline_metadata(
            normalized_record,
            pipeline_result,
        )
        destination = output_dir / f"{slugify_record_name(name)}.json"
        destination.write_text(json.dumps(merged, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written_paths.append(destination)
        report["enriched"] = int(report["enriched"]) + 1
        report["items"].append(
            {
                "name": name,
                "status": "enriched",
                "product_code": merged.get("product_code"),
                "product_url": merged.get("product_url"),
                "pipeline_status": pipeline_result.get("pipeline_status"),
                "completeness_status": merged.get("crawl_completeness_status"),
                "completeness_score": merged.get("crawl_completeness_score"),
            }
        )

    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    _update_auto_batch_history(history_path, supplier=args.supplier, report=report)

    if args.ingest and written_paths:
        from chemconsensus.tools.rag import add_document

        for path in written_paths:
            add_document(str(path), category="supplier_sds")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
