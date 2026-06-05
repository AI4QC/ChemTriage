"""Unified supplier crawler health report."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from chemconsensus.paths import DATA_ROOT, SUPPLIER_SDS_DIR
from chemconsensus.tools.supplier_live_smoke import (
    load_live_smoke_cases,
    run_live_smoke_cases,
    summarize_live_smoke_results,
)
from chemconsensus.tools.supplier_name_hint_coverage import summarize_supplier_name_hint_coverage
from chemconsensus.tools.supplier_reproducibility import summarize_supplier_reproducibility
from chemconsensus.tools.supplier_target_coverage import summarize_supplier_target_coverage

_NON_SUPPLIER_NAMES = {"base", "supplier_sds"}


def _default_data_root() -> Path:
    return DATA_ROOT


def _default_live_smoke_baseline() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "captures" / "supplier_live_smoke_baseline.json"


def _default_fallback_dir() -> Path:
    return SUPPLIER_SDS_DIR / "base"


def build_supplier_health_report(
    *,
    coverage_summary: Mapping[str, Any],
    name_hint_summary: Mapping[str, Any],
    reproducibility_summary: Mapping[str, Any],
    live_smoke_payload: Mapping[str, Any],
) -> dict[str, Any]:
    smoke_summary = live_smoke_payload.get("summary") if isinstance(live_smoke_payload, Mapping) else {}
    if not isinstance(smoke_summary, Mapping):
        smoke_summary = {}
    smoke_available = bool(live_smoke_payload.get("available", True)) if isinstance(live_smoke_payload, Mapping) else True
    smoke_reason = ""
    if isinstance(live_smoke_payload, Mapping):
        smoke_reason = str(live_smoke_payload.get("reason") or "").strip()
    suppliers = reproducibility_summary.get("suppliers") if isinstance(reproducibility_summary, Mapping) else {}
    if not isinstance(suppliers, Mapping):
        suppliers = {}
    supplier_summaries = {
        str(name): summary
        for name, summary in suppliers.items()
        if str(name) not in _NON_SUPPLIER_NAMES
    }

    replayable_suppliers: list[str] = []
    partial_suppliers: list[dict[str, Any]] = []
    for supplier_name, supplier_summary in supplier_summaries.items():
        if not isinstance(supplier_summary, Mapping):
            continue
        total = int(supplier_summary.get("total_records") or 0)
        counts = supplier_summary.get("counts")
        if not isinstance(counts, Mapping):
            counts = {}
        replayable = int(counts.get("replayable_true") or 0)
        completeness = supplier_summary.get("completeness_counts")
        if not isinstance(completeness, Mapping):
            completeness = {}
        partial = int(completeness.get("partial") or 0)
        sparse = int(completeness.get("sparse") or 0)
        if total and replayable == total:
            replayable_suppliers.append(str(supplier_name))
        if partial or sparse:
            partial_suppliers.append(
                {
                    "supplier": str(supplier_name),
                    "partial": partial,
                    "sparse": sparse,
                    "total": total,
                }
            )

    blocked_details = coverage_summary.get("blocked_target_details")
    if not isinstance(blocked_details, list):
        blocked_details = []

    health = {
        "headline": {
            "resolved_targets": int(coverage_summary.get("resolved_targets") or 0),
            "total_targets": int(coverage_summary.get("total_targets") or 0),
            "resolved_rate": (coverage_summary.get("rates") or {}).get("resolved"),
            "name_hint_ready_records": int(name_hint_summary.get("ready_records") or 0),
            "name_hint_total_records": int(name_hint_summary.get("total_records") or 0),
            "live_smoke_passed": int(smoke_summary.get("passed") or 0),
            "live_smoke_total": int(smoke_summary.get("total") or 0),
            "live_smoke_available": smoke_available,
            "live_smoke_reason": smoke_reason or None,
            "live_smoke_pass_rate": round(
                (int(smoke_summary.get("passed") or 0) / int(smoke_summary.get("total") or 1)),
                3,
            ) if int(smoke_summary.get("total") or 0) else None,
            "replayable_suppliers": len(replayable_suppliers),
            "supplier_count": len(supplier_summaries),
        },
        "coverage": dict(coverage_summary),
        "name_hints": dict(name_hint_summary),
        "reproducibility": dict(reproducibility_summary),
        "live_smoke": dict(live_smoke_payload),
        "attention_items": {
            "blocked_targets": blocked_details,
            "partial_suppliers": sorted(partial_suppliers, key=lambda item: (-item["partial"], -item["sparse"], item["supplier"])),
            "missing_name_hints": list(name_hint_summary.get("missing_details") or []),
            "replayable_suppliers": sorted(replayable_suppliers),
        },
    }
    return health


def summarize_supplier_health_report(
    *,
    data_root: str | Path | None = None,
    live_smoke_baseline: str | Path | None = None,
    fallback_dir: str | Path | None = None,
    existing_data_root: str | Path | None = None,
) -> dict[str, Any]:
    resolved_data_root = Path(data_root) if data_root is not None else _default_data_root()
    resolved_baseline = Path(live_smoke_baseline) if live_smoke_baseline is not None else _default_live_smoke_baseline()
    resolved_fallback_dir = Path(fallback_dir) if fallback_dir is not None else _default_fallback_dir()
    resolved_existing_data_root = Path(existing_data_root) if existing_data_root is not None else resolved_data_root

    coverage_summary = summarize_supplier_target_coverage(resolved_data_root)
    name_hint_summary = summarize_supplier_name_hint_coverage(resolved_data_root)
    reproducibility_summary = summarize_supplier_reproducibility(resolved_data_root)
    live_smoke_payload: dict[str, Any]
    try:
        smoke_cases = load_live_smoke_cases(resolved_baseline)
    except FileNotFoundError:
        live_smoke_payload = {
            "summary": summarize_live_smoke_results([]),
            "results": [],
            "available": False,
            "reason": f"baseline not found: {resolved_baseline}",
        }
    else:
        smoke_results = run_live_smoke_cases(
            smoke_cases,
            base_dir=resolved_fallback_dir,
            existing_data_root=resolved_existing_data_root,
        )
        live_smoke_payload = {
            "summary": summarize_live_smoke_results(smoke_results),
            "results": smoke_results,
            "available": True,
        }
    return build_supplier_health_report(
        coverage_summary=coverage_summary,
        name_hint_summary=name_hint_summary,
        reproducibility_summary=reproducibility_summary,
        live_smoke_payload=live_smoke_payload,
    )


def render_supplier_health_report_markdown(report: Mapping[str, Any]) -> str:
    headline = report.get("headline")
    if not isinstance(headline, Mapping):
        headline = {}
    attention = report.get("attention_items")
    if not isinstance(attention, Mapping):
        attention = {}
    smoke = report.get("live_smoke")
    if not isinstance(smoke, Mapping):
        smoke = {}
    smoke_summary = smoke.get("summary")
    if not isinstance(smoke_summary, Mapping):
        smoke_summary = {}
    smoke_available = bool(smoke.get("available", headline.get("live_smoke_available", True)))
    smoke_reason = str(smoke.get("reason") or headline.get("live_smoke_reason") or "").strip()

    lines = [
        "# Supplier Crawler Health",
        "",
        f"- Resolved targets: {headline.get('resolved_targets', 0)}/{headline.get('total_targets', 0)}",
        f"- Name-hint ready fallback records: {headline.get('name_hint_ready_records', 0)}/{headline.get('name_hint_total_records', 0)}",
        f"- Replayable suppliers: {headline.get('replayable_suppliers', 0)}/{headline.get('supplier_count', 0)}",
    ]
    if smoke_available:
        lines.extend(
            [
                f"- Live smoke: {headline.get('live_smoke_passed', 0)}/{headline.get('live_smoke_total', 0)} passed",
                f"- False positives: {smoke_summary.get('false_positives', 0)}",
                f"- False negatives: {smoke_summary.get('false_negatives', 0)}",
                f"- False blocks: {smoke_summary.get('false_blocks', 0)}",
            ]
        )
    else:
        reason_suffix = f" ({smoke_reason})" if smoke_reason else ""
        lines.append(f"- Live smoke: unavailable{reason_suffix}")

    blocked_targets = attention.get("blocked_targets")
    if isinstance(blocked_targets, list) and blocked_targets:
        lines.extend(["", "## Blocked Targets", ""])
        for item in blocked_targets:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or item.get("slug") or "").strip()
            reason = str(item.get("reason") or "").strip()
            suggested = [str(value).strip() for value in item.get("suggested_targets") or [] if str(value).strip()]
            lines.append(f"- {name}")
            if reason:
                lines.append(f"  - Reason: {reason}")
            if suggested:
                lines.append(f"  - Suggested targets: {', '.join(suggested)}")

    missing_name_hints = attention.get("missing_name_hints")
    if isinstance(missing_name_hints, list) and missing_name_hints:
        lines.extend(["", "## Missing Name Hints", ""])
        for item in missing_name_hints[:25]:
            if not isinstance(item, Mapping):
                continue
            lines.append(f"- {item.get('name')}: {item.get('missing')}")

    partial_suppliers = attention.get("partial_suppliers")
    if isinstance(partial_suppliers, list) and partial_suppliers:
        lines.extend(["", "## Partial Suppliers", ""])
        for item in partial_suppliers:
            if not isinstance(item, Mapping):
                continue
            supplier = str(item.get("supplier") or "").strip()
            partial = int(item.get("partial") or 0)
            sparse = int(item.get("sparse") or 0)
            total = int(item.get("total") or 0)
            lines.append(f"- {supplier}: partial={partial}, sparse={sparse}, total={total}")

    per_supplier = smoke_summary.get("per_supplier")
    if isinstance(per_supplier, Mapping) and per_supplier:
        lines.extend(["", "## Live Smoke By Supplier", ""])
        for supplier in sorted(per_supplier):
            item = per_supplier.get(supplier)
            if not isinstance(item, Mapping):
                continue
            lines.append(
                f"- {supplier}: passed={item.get('passed', 0)}/{item.get('total', 0)}, "
                f"false_negatives={item.get('false_negatives', 0)}, false_positives={item.get('false_positives', 0)}"
            )

    return "\n".join(lines) + "\n"
