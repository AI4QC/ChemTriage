"""Helpers for live supplier discovery smoke benchmarks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from chemconsensus.paths import SUPPLIER_SDS_DIR
from chemconsensus.tools.supplier_pipeline import run_supplier_pipeline
from chemconsensus.tools.supplier_adapters import get_supplier_canonical_name, refresh_supplier_candidate_from_existing_record


def _is_populated(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    return True


def load_live_smoke_cases(path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("live smoke baseline must be a JSON array")
    cases: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        supplier = str(item.get("supplier") or "").strip()
        slug = str(item.get("slug") or "").strip()
        expected_status = str(item.get("expected_status") or "").strip().lower()
        if not supplier or not slug or expected_status not in {"hit", "miss", "blocked"}:
            continue
        normalized = dict(item)
        normalized["supplier"] = supplier
        normalized["slug"] = slug
        normalized["expected_status"] = expected_status
        cases.append(normalized)
    return cases


def load_fallback_record(base_dir: str | Path, slug: str) -> dict[str, Any]:
    path = Path(base_dir) / f"{slug}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _default_existing_supplier_dir(data_root: str | Path, supplier: str) -> Path | None:
    canonical = get_supplier_canonical_name(supplier)
    canonical_name = {
        "sigma-aldrich": "sigma",
        "fisher-scientific": "fisher",
        "tci": "tci",
        "acros-organics": "acros",
        "alfa-aesar": "alfa",
    }.get(canonical)
    legacy_name = {
        "sigma": "supplier_sds_sigma",
        "fisher": "supplier_sds_fisher",
        "tci": "supplier_sds_tci",
        "acros": "supplier_sds_acros",
        "alfa": "supplier_sds_alfa",
    }.get(canonical_name or "")
    if not canonical_name:
        return None
    root = Path(data_root)
    for candidate in (
        root / "knowledge_base" / "supplier_sds" / canonical_name,
        SUPPLIER_SDS_DIR / canonical_name,
        root / str(legacy_name),
    ):
        if candidate.is_dir():
            return candidate
    return root / "knowledge_base" / "supplier_sds" / canonical_name


def load_existing_seed_candidate(
    supplier: str,
    slug: str,
    *,
    data_root: str | Path,
) -> dict[str, Any] | None:
    supplier_dir = _default_existing_supplier_dir(data_root, supplier)
    if supplier_dir is None:
        return None
    record_path = supplier_dir / f"{slug}.json"
    if not record_path.exists():
        return None
    try:
        supplier_record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(supplier_record, Mapping):
        return None
    refreshed = refresh_supplier_candidate_from_existing_record(supplier, supplier_record)
    if refreshed:
        refreshed["_trusted_seed"] = True
        if _is_populated(supplier_record.get("raw_html_snapshot_path")):
            refreshed["html_path"] = supplier_record.get("raw_html_snapshot_path")
        if _is_populated(supplier_record.get("raw_html_snapshot_meta_path")):
            refreshed["meta_path"] = supplier_record.get("raw_html_snapshot_meta_path")
        return refreshed

    product_url = str(supplier_record.get("product_url") or "").strip()
    if not product_url:
        return None
    candidate = {
        "supplier": get_supplier_canonical_name(supplier),
        "product_url": product_url,
    }
    for key in (
        "name",
        "query_name",
        "product_code",
        "product_title",
        "cas_number",
        "search_query",
        "search_variant",
        "supplier_search_query",
        "supplier_search_variant",
    ):
        value = supplier_record.get(key)
        if value not in (None, "", [], {}):
            candidate[key] = value
    if _is_populated(supplier_record.get("raw_html_snapshot_path")):
        candidate["html_path"] = supplier_record.get("raw_html_snapshot_path")
    if _is_populated(supplier_record.get("raw_html_snapshot_meta_path")):
        candidate["meta_path"] = supplier_record.get("raw_html_snapshot_meta_path")
    candidate["_trusted_seed"] = True
    return candidate


def evaluate_live_smoke_case(case: Mapping[str, Any], pipeline_result: Mapping[str, Any] | None) -> dict[str, Any]:
    expected_status = str(case.get("expected_status") or "").strip().lower()
    pipeline_result = pipeline_result or {}
    record = pipeline_result.get("normalized_record") if isinstance(pipeline_result, Mapping) else None
    if not isinstance(record, Mapping):
        record = {}

    discovery = pipeline_result.get("discovery") if isinstance(pipeline_result, Mapping) else None
    pipeline_status = str((pipeline_result or {}).get("pipeline_status") or "").strip().lower()
    if pipeline_status in {"target_unavailable", "target_overbroad"} or (
        isinstance(discovery, Mapping)
        and str(discovery.get("status") or "").strip().lower() == "target_policy_blocked"
    ):
        actual_status = "blocked"
    elif record:
        actual_status = "hit"
    else:
        actual_status = "miss"

    title = str((record or {}).get("product_title") or "").strip()
    review_actual = bool((record or {}).get("needs_review"))
    expected_review = case.get("expected_review")
    review_checked = expected_review is not None and actual_status == "hit"
    title_needles = [str(value).lower().strip() for value in case.get("expected_title_contains", []) if str(value).strip()]
    title_match = True
    if title_needles and actual_status == "hit":
        title_lower = title.lower()
        title_match = all(needle in title_lower for needle in title_needles)
    elif title_needles and actual_status == "miss":
        title_match = False

    status_pass = actual_status == expected_status and (expected_status != "hit" or title_match)
    review_pass = None
    if review_checked:
        review_pass = review_actual is bool(expected_review)
    overall_pass = status_pass and (review_pass is not False)

    return {
        "supplier": str(case.get("supplier") or "").strip(),
        "slug": str(case.get("slug") or "").strip(),
        "expected_status": expected_status,
        "actual_status": actual_status,
        "expected_review": expected_review,
        "actual_review": review_actual if actual_status == "hit" else None,
        "title_match": title_match if actual_status == "hit" else None,
        "passed": overall_pass,
        "status_pass": status_pass,
        "review_pass": review_pass,
        "false_positive": expected_status == "miss" and actual_status == "hit",
        "false_negative": expected_status == "hit" and actual_status != "hit",
        "false_block": expected_status != "blocked" and actual_status == "blocked",
        "true_block": expected_status == "blocked" and actual_status == "blocked",
        "true_hit": expected_status == "hit" and actual_status == "hit" and title_match,
        "product_title": title or None,
        "product_url": (record or {}).get("product_url"),
        "product_code": (record or {}).get("product_code"),
        "target_policy": (pipeline_result or {}).get("target_policy"),
        "pipeline_status": (pipeline_result or {}).get("pipeline_status"),
    }


def summarize_live_smoke_results(results: list[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for result in results if result.get("passed"))
    expected_hits = [result for result in results if result.get("expected_status") == "hit"]
    expected_misses = [result for result in results if result.get("expected_status") == "miss"]
    expected_blocked = [result for result in results if result.get("expected_status") == "blocked"]
    review_cases = [result for result in results if result.get("expected_review") is not None]
    summary = {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "true_hits": sum(1 for result in results if result.get("true_hit")),
        "true_blocks": sum(1 for result in results if result.get("true_block")),
        "false_positives": sum(1 for result in results if result.get("false_positive")),
        "false_negatives": sum(1 for result in results if result.get("false_negative")),
        "false_blocks": sum(1 for result in results if result.get("false_block")),
        "review_checked": len(review_cases),
        "review_hits": sum(1 for result in review_cases if result.get("review_pass") is True),
        "review_misses": sum(1 for result in review_cases if result.get("review_pass") is False),
        "hit_rate": round(sum(1 for result in expected_hits if result.get("true_hit")) / len(expected_hits), 3) if expected_hits else None,
        "false_positive_rate": round(sum(1 for result in expected_misses if result.get("false_positive")) / len(expected_misses), 3) if expected_misses else None,
        "blocked_rate": round(sum(1 for result in expected_blocked if result.get("true_block")) / len(expected_blocked), 3) if expected_blocked else None,
        "review_hit_rate": round(sum(1 for result in review_cases if result.get("review_pass") is True) / len(review_cases), 3) if review_cases else None,
        "per_supplier": {},
    }

    suppliers = sorted({str(result.get("supplier") or "").strip() for result in results if str(result.get("supplier") or "").strip()})
    for supplier in suppliers:
        supplier_results = [result for result in results if result.get("supplier") == supplier]
        supplier_expected_hits = [result for result in supplier_results if result.get("expected_status") == "hit"]
        supplier_expected_misses = [result for result in supplier_results if result.get("expected_status") == "miss"]
        supplier_expected_blocked = [result for result in supplier_results if result.get("expected_status") == "blocked"]
        supplier_review = [result for result in supplier_results if result.get("expected_review") is not None]
        summary["per_supplier"][supplier] = {
            "total": len(supplier_results),
            "passed": sum(1 for result in supplier_results if result.get("passed")),
            "true_hits": sum(1 for result in supplier_results if result.get("true_hit")),
            "true_blocks": sum(1 for result in supplier_results if result.get("true_block")),
            "false_positives": sum(1 for result in supplier_results if result.get("false_positive")),
            "false_negatives": sum(1 for result in supplier_results if result.get("false_negative")),
            "false_blocks": sum(1 for result in supplier_results if result.get("false_block")),
            "review_hits": sum(1 for result in supplier_review if result.get("review_pass") is True),
            "hit_rate": round(sum(1 for result in supplier_expected_hits if result.get("true_hit")) / len(supplier_expected_hits), 3) if supplier_expected_hits else None,
            "false_positive_rate": round(sum(1 for result in supplier_expected_misses if result.get("false_positive")) / len(supplier_expected_misses), 3) if supplier_expected_misses else None,
            "blocked_rate": round(sum(1 for result in supplier_expected_blocked if result.get("true_block")) / len(supplier_expected_blocked), 3) if supplier_expected_blocked else None,
            "review_hit_rate": round(sum(1 for result in supplier_review if result.get("review_pass") is True) / len(supplier_review), 3) if supplier_review else None,
        }
    return summary


def run_live_smoke_cases(
    cases: list[Mapping[str, Any]],
    *,
    base_dir: str | Path,
    existing_data_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for case in cases:
        slug = str(case.get("slug") or "").strip()
        supplier = str(case.get("supplier") or "").strip()
        fallback = load_fallback_record(base_dir, slug)
        seed_candidate = None
        if existing_data_root is not None:
            seed_candidate = load_existing_seed_candidate(supplier, slug, data_root=existing_data_root)
        pipeline_result = run_supplier_pipeline(
            supplier,
            str(fallback.get("name") or slug).strip(),
            fallback_dir=base_dir,
            seed_candidate=seed_candidate,
        )
        results.append(evaluate_live_smoke_case(case, pipeline_result))
    return results
