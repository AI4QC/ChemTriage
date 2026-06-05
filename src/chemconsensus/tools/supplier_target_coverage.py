"""Supplier target coverage summaries across base reagents and supplier catalogs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from chemconsensus.paths import SUPPLIER_SDS_DIR
from chemconsensus.tools.catalog_target_policy import resolve_catalog_target_policy
from chemconsensus.tools.record_importer import slugify_record_name

_SUPPLIER_DIR_NAME_MAP = {
    "sigma": "supplier_sds_sigma",
    "fisher": "supplier_sds_fisher",
    "tci": "supplier_sds_tci",
    "acros": "supplier_sds_acros",
    "alfa": "supplier_sds_alfa",
}
_NON_SUPPLIER_DIR_NAMES = {"base", "supplier_sds"}


def _blocked_detail_from_target(target: Mapping[str, Any]) -> dict[str, Any]:
    policy = target.get("target_policy")
    if not isinstance(policy, Mapping):
        policy = {}
    return {
        "name": target.get("name"),
        "slug": target.get("slug"),
        "classification": policy.get("classification"),
        "pipeline_status": policy.get("pipeline_status"),
        "reason": policy.get("reason"),
        "suggested_targets": list(policy.get("suggested_targets") or []),
    }


def _build_action_items(
    *,
    blocked_targets: list[Mapping[str, Any]],
    missing_targets: list[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    action_items: list[dict[str, Any]] = []
    if blocked_targets:
        action_items.append(
            {
                "kind": "blocked_target_review",
                "count": len(blocked_targets),
                "targets": [str(item.get("slug") or "") for item in blocked_targets],
                "message": "Review blocked targets against suggested catalog-ready substitutes or narrower target definitions.",
            }
        )
    if missing_targets:
        action_items.append(
            {
                "kind": "missing_target_discovery",
                "count": len(missing_targets),
                "targets": [str(item.get("slug") or "") for item in missing_targets],
                "message": "Run supplier-specific discovery or broaden supplier coverage for unresolved missing targets.",
            }
        )
    return action_items


def summarize_supplier_target_coverage(
    data_root: str | Path,
    *,
    base_dir: str = "supplier_sds",
    supplier_dirs: Iterable[str] | None = None,
) -> dict[str, Any]:
    root = Path(data_root)
    base_path = root / base_dir
    if not base_path.is_dir():
        canonical_base = "base" if base_dir == "supplier_sds" else base_dir
        base_path = root / "knowledge_base" / "supplier_sds" / canonical_base
    if not base_path.is_dir():
        canonical_base = "base" if base_dir == "supplier_sds" else base_dir
        base_path = SUPPLIER_SDS_DIR / canonical_base
    if supplier_dirs is not None:
        supplier_dir_names = tuple(supplier_dirs)
    else:
        local_canonical_root = root / "knowledge_base" / "supplier_sds"
        local_legacy_dirs = sorted(path.name for path in root.glob("supplier_sds_*") if path.is_dir())
        if local_canonical_root.is_dir():
            supplier_dir_names = tuple(
                sorted(path.name for path in local_canonical_root.iterdir() if path.name not in _NON_SUPPLIER_DIR_NAMES)
            )
        elif local_legacy_dirs:
            supplier_dir_names = tuple(local_legacy_dirs)
        elif root.resolve() == SUPPLIER_SDS_DIR.parent.parent.resolve() and SUPPLIER_SDS_DIR.is_dir():
            supplier_dir_names = tuple(
                sorted(path.name for path in SUPPLIER_SDS_DIR.iterdir() if path.name not in _NON_SUPPLIER_DIR_NAMES)
            )
        else:
            supplier_dir_names = ()

    supplier_paths: dict[str, Path] = {}
    for dirname in supplier_dir_names:
        direct = root / dirname
        canonical = root / "knowledge_base" / "supplier_sds" / dirname
        global_canonical = SUPPLIER_SDS_DIR / dirname
        legacy = root / _SUPPLIER_DIR_NAME_MAP.get(dirname, dirname)
        for candidate in (direct, canonical, global_canonical, legacy):
            if candidate.is_dir():
                supplier_paths[dirname] = candidate
                break
    targets: list[dict[str, Any]] = []
    blocked_target_details: list[dict[str, Any]] = []
    missing_target_details: list[dict[str, Any]] = []
    covered_count = 0
    blocked_count = 0
    missing_count = 0
    policy_counts: dict[str, int] = {}

    for path in sorted(base_path.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        reagent_name = str(record.get("name") or path.stem.replace("_", " ")).strip()
        reagent_slug = slugify_record_name(reagent_name)
        covered_by = sorted(
            dirname
            for dirname, supplier_path in supplier_paths.items()
            if (supplier_path / f"{reagent_slug}.json").exists()
        )

        item: dict[str, Any] = {
            "name": reagent_name,
            "slug": reagent_slug,
            "covered_by": covered_by,
        }
        if covered_by:
            item["status"] = "covered"
            covered_count += 1
        else:
            policy = resolve_catalog_target_policy(reagent_name, record)
            if policy:
                item["status"] = "blocked"
                item["target_policy"] = policy
                blocked_target_details.append(_blocked_detail_from_target(item))
                blocked_count += 1
                classification = str(policy.get("classification") or "").strip()
                if classification:
                    policy_counts[classification] = policy_counts.get(classification, 0) + 1
            else:
                item["status"] = "missing"
                missing_target_details.append(
                    {
                        "name": reagent_name,
                        "slug": reagent_slug,
                    }
                )
                missing_count += 1
        targets.append(item)

    total = len(targets)
    resolved = covered_count + blocked_count
    return {
        "total_targets": total,
        "covered_targets": covered_count,
        "blocked_targets": blocked_count,
        "missing_targets": missing_count,
        "resolved_targets": resolved,
        "rates": {
            "covered": round(covered_count / total, 3) if total else 0.0,
            "blocked": round(blocked_count / total, 3) if total else 0.0,
            "missing": round(missing_count / total, 3) if total else 0.0,
            "resolved": round(resolved / total, 3) if total else 0.0,
        },
        "policy_counts": dict(sorted(policy_counts.items())),
        "supplier_dirs": list(supplier_dir_names),
        "blocked_target_details": blocked_target_details,
        "missing_target_details": missing_target_details,
        "action_items": _build_action_items(
            blocked_targets=blocked_target_details,
            missing_targets=missing_target_details,
        ),
        "targets": targets,
    }


def render_supplier_target_coverage_markdown(summary: Mapping[str, Any]) -> str:
    total = int(summary.get("total_targets") or 0)
    covered = int(summary.get("covered_targets") or 0)
    blocked = int(summary.get("blocked_targets") or 0)
    missing = int(summary.get("missing_targets") or 0)
    resolved = int(summary.get("resolved_targets") or 0)

    lines = [
        "# Supplier Target Coverage",
        "",
        f"- Total targets: {total}",
        f"- Covered targets: {covered}",
        f"- Blocked targets: {blocked}",
        f"- Missing targets: {missing}",
        f"- Resolved targets: {resolved}",
    ]

    blocked_details = summary.get("blocked_target_details")
    if isinstance(blocked_details, list) and blocked_details:
        lines.extend(["", "## Blocked Targets", ""])
        for item in blocked_details:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or item.get("slug") or "").strip()
            classification = str(item.get("classification") or "").strip()
            reason = str(item.get("reason") or "").strip()
            suggested = [str(value).strip() for value in item.get("suggested_targets") or [] if str(value).strip()]
            lines.append(f"- {name}: {classification or 'blocked'}")
            if reason:
                lines.append(f"  - Reason: {reason}")
            if suggested:
                lines.append(f"  - Suggested targets: {', '.join(suggested)}")

    missing_details = summary.get("missing_target_details")
    if isinstance(missing_details, list) and missing_details:
        lines.extend(["", "## Missing Targets", ""])
        for item in missing_details:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or item.get("slug") or "").strip()
            if name:
                lines.append(f"- {name}")

    action_items = summary.get("action_items")
    if isinstance(action_items, list) and action_items:
        lines.extend(["", "## Next Actions", ""])
        for item in action_items:
            if not isinstance(item, Mapping):
                continue
            message = str(item.get("message") or "").strip()
            targets = [str(value).strip() for value in item.get("targets") or [] if str(value).strip()]
            if message:
                lines.append(f"- {message}")
            if targets:
                lines.append(f"  - Targets: {', '.join(targets)}")

    return "\n".join(lines) + "\n"
