"""Unified supplier crawling pipeline: discover -> fetch -> parse -> score."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from chemconsensus.tools.catalog_target_policy import resolve_catalog_target_policy
from chemconsensus.tools.fisher_adapter import fetch_fisher_page_html, parse_fisher_product_page_html
from chemconsensus.tools.locale_config import normalize_product_url_locale
from chemconsensus.tools.record_importer import slugify_record_name
from chemconsensus.tools.sigma_enrichment import _fetch_sigma_page_html, _parse_sigma_product_page_html
from chemconsensus.tools.supplier_adapters import (
    SUPPLIER_ADAPTERS,
    build_search_supplier_record,
    discover_supplier_candidate,
    get_supplier_canonical_name,
    validate_supplier_candidate,
)
from chemconsensus.tools.supplier_browser import fetch_page_html
from chemconsensus.tools.supplier_name_variants import _looks_like_identifier
from chemconsensus.tools.tci_adapter import parse_tci_product_page_html

logger = logging.getLogger(__name__)


_REGISTRY_MISS_TTL_HOURS = 72
_PUBCHEM_SYNONYM_CACHE: dict[str, list[str]] = {}


def _default_synonym_cache_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "data" / "cache" / "pubchem_synonym_cache.json"


def _atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write text to a file atomically to prevent concurrent corruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding=encoding) as tf:
        tf.write(text)
        temp_name = tf.name
    os.replace(temp_name, path)


def _load_synonym_disk_cache(path: Path | None = None) -> dict[str, list[str]]:
    """Load the persistent PubChem synonym cache from disk."""
    cache_path = path or _default_synonym_cache_path()
    if not cache_path.exists():
        return {}
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return {k: v for k, v in payload.items() if isinstance(v, list)}
    except Exception:
        pass
    return {}


def _persist_synonym_disk_cache(
    cache: dict[str, list[str]],
    path: Path | None = None,
) -> None:
    """Write the PubChem synonym cache to disk atomically."""
    cache_path = path or _default_synonym_cache_path()
    text = json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    _atomic_write_text(cache_path, text)


def _prefetch_pubchem_name_hints(
    reagent_name: str,
    fallback_record: dict[str, Any],
) -> list[str]:
    """Query PubChem for synonyms when fallback_record lacks name_hints.

    Returns a list of useful synonym strings (filtered: no CAS, no formulas,
    no excessively long identifiers).  Results are cached both in-process and
    on disk (``data/cache/pubchem_synonym_cache.json``) so that repeated calls
    across process restarts avoid redundant PubChem API calls.
    """
    global _PUBCHEM_SYNONYM_CACHE  # noqa: PLW0603
    cache_key = reagent_name.strip().lower()

    # L1: in-process cache.
    if cache_key in _PUBCHEM_SYNONYM_CACHE:
        return list(_PUBCHEM_SYNONYM_CACHE[cache_key])

    # L2: disk cache.
    if not _PUBCHEM_SYNONYM_CACHE:
        _PUBCHEM_SYNONYM_CACHE.update(_load_synonym_disk_cache())
    if cache_key in _PUBCHEM_SYNONYM_CACHE:
        return list(_PUBCHEM_SYNONYM_CACHE[cache_key])

    try:
        from chemconsensus.tools.pubchem import get_compound_by_name

        compound = get_compound_by_name(reagent_name)
        raw_synonyms = compound.synonyms or []
    except Exception as exc:
        logger.debug("PubChem synonym prefetch failed for %s: %s", reagent_name, exc)
        _PUBCHEM_SYNONYM_CACHE[cache_key] = []
        return []

    useful: list[str] = []
    seen: set[str] = {reagent_name.strip().lower()}
    for synonym in raw_synonyms[:30]:
        text = str(synonym or "").strip()
        if not text or text.lower() in seen:
            continue
        if _looks_like_identifier(text):
            continue
        if len(text) > 80 or len(text) < 3:
            continue
        seen.add(text.lower())
        useful.append(text)
        if len(useful) >= 10:
            break

    _PUBCHEM_SYNONYM_CACHE[cache_key] = useful
    # Persist to disk so the cache survives process restarts.
    try:
        _persist_synonym_disk_cache(_PUBCHEM_SYNONYM_CACHE)
    except Exception:
        pass  # Non-critical — in-process cache still works.
    if useful:
        logger.info("PubChem synonym prefetch for %s: %d hints", reagent_name, len(useful))
    return list(useful)


def _default_snapshot_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "data" / "cache" / "supplier_raw_pages"


def _default_registry_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "data" / "cache" / "supplier_url_registry.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_optional_fallback_record(base_dir: str | Path, reagent_name: str) -> dict[str, Any]:
    base_path = Path(base_dir)
    slug = slugify_record_name(reagent_name)
    path = base_path / f"{slug}.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"name": reagent_name}


def _load_url_registry(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {"suppliers": {}}
    registry_path = Path(path)
    if not registry_path.exists():
        return {"suppliers": {}}
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except Exception:
        return {"suppliers": {}}
    if not isinstance(payload, dict):
        return {"suppliers": {}}
    suppliers = payload.get("suppliers")
    if not isinstance(suppliers, dict):
        payload["suppliers"] = {}
    return payload


def _persist_url_registry(path: str | Path | None, payload: Mapping[str, Any]) -> None:
    if path is None:
        return
    registry_path = Path(path)
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _atomic_write_text(registry_path, text)


def _registry_slug(reagent_name: str, fallback_record: Mapping[str, Any]) -> str:
    return slugify_record_name(str(fallback_record.get("name") or reagent_name))


def _get_registry_entry(
    registry: Mapping[str, Any],
    *,
    supplier: str,
    reagent_slug: str,
) -> dict[str, Any] | None:
    suppliers = registry.get("suppliers")
    if not isinstance(suppliers, Mapping):
        return None
    supplier_entries = suppliers.get(supplier)
    if not isinstance(supplier_entries, Mapping):
        return None
    entry = supplier_entries.get(reagent_slug)
    return dict(entry) if isinstance(entry, Mapping) else None


def _delete_registry_entry(
    registry: dict[str, Any],
    *,
    supplier: str,
    reagent_slug: str,
) -> bool:
    suppliers = registry.get("suppliers")
    if not isinstance(suppliers, dict):
        return False
    supplier_entries = suppliers.get(supplier)
    if not isinstance(supplier_entries, dict):
        return False
    if reagent_slug not in supplier_entries:
        return False
    del supplier_entries[reagent_slug]
    if not supplier_entries:
        del suppliers[supplier]
    return True


def _candidate_from_registry_entry(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    product_url = str(entry.get("product_url") or "").strip()
    if not product_url:
        return None
    candidate = {
        "supplier": entry.get("supplier"),
        "product_url": product_url,
    }
    for key in (
        "product_code",
        "product_title",
        "cas_number",
        "search_query",
        "search_variant",
        "evidence_url",
        "evidence_text",
        "capture_confidence",
        "source_capture_method",
    ):
        value = entry.get(key)
        if value not in (None, "", [], {}):
            candidate[key] = deepcopy(value)
    return candidate


def _snapshot_entry_from_candidate(candidate: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(candidate, Mapping):
        return None
    html_path = str(
        candidate.get("html_path")
        or candidate.get("raw_html_snapshot_path")
        or ""
    ).strip()
    meta_path = str(
        candidate.get("meta_path")
        or candidate.get("raw_html_snapshot_meta_path")
        or ""
    ).strip()
    if not html_path:
        return None
    snapshot_entry: dict[str, Any] = {"html_path": html_path}
    if meta_path:
        snapshot_entry["meta_path"] = meta_path
    return snapshot_entry


def _snapshot_entry_from_registry_or_candidate(
    registry_entry: Mapping[str, Any] | None,
    candidate: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    registry_snapshot = _snapshot_entry_from_candidate(registry_entry)
    if registry_snapshot:
        return registry_snapshot
    return _snapshot_entry_from_candidate(candidate)


def _parse_registry_timestamp(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _is_recent_registry_miss(entry: Mapping[str, Any], *, ttl_hours: int = _REGISTRY_MISS_TTL_HOURS) -> bool:
    if str(entry.get("last_status") or "").strip().lower() != "discover_miss":
        return False
    updated_at = _parse_registry_timestamp(entry.get("updated_at"))
    if updated_at is None:
        return False
    age_hours = (datetime.now(timezone.utc) - updated_at).total_seconds() / 3600.0
    return age_hours <= ttl_hours


def _upsert_registry_miss_entry(
    registry: dict[str, Any],
    *,
    supplier: str,
    reagent_name: str,
    reagent_slug: str,
) -> dict[str, Any]:
    suppliers = registry.setdefault("suppliers", {})
    if not isinstance(suppliers, dict):
        suppliers = {}
        registry["suppliers"] = suppliers
    supplier_entries = suppliers.setdefault(supplier, {})
    if not isinstance(supplier_entries, dict):
        supplier_entries = {}
        suppliers[supplier] = supplier_entries
    previous = supplier_entries.get(reagent_slug)
    miss_count = 1
    if isinstance(previous, Mapping):
        miss_count = int(previous.get("miss_count", 0) or 0) + 1
    entry = {
        "supplier": supplier,
        "reagent_name": reagent_name,
        "reagent_slug": reagent_slug,
        "last_status": "discover_miss",
        "miss_count": miss_count,
        "updated_at": _now_iso(),
    }
    supplier_entries[reagent_slug] = entry
    return entry


def _fetch_raw_supplier_html(supplier: str, product_url: str) -> str | None:
    canonical = get_supplier_canonical_name(supplier)

    # Check if the registered adapter provides a custom fetch_html method.
    adapter = SUPPLIER_ADAPTERS.get(canonical)
    if adapter is not None and hasattr(adapter, "fetch_html"):
        result = adapter.fetch_html(product_url)
        if result is not None:
            return result

    # Built-in fetch dispatch for known suppliers.
    if canonical in {"fisher-scientific", "acros-organics", "alfa-aesar"}:
        return fetch_fisher_page_html(product_url)
    if canonical == "tci":
        return fetch_page_html(product_url, locale="en-US")
    if canonical == "sigma-aldrich":
        return _fetch_sigma_page_html(product_url)
    return None


def _parse_raw_supplier_html(supplier: str, html_content: str, *, product_url: str) -> dict[str, Any]:
    canonical = get_supplier_canonical_name(supplier)

    # Check if the registered adapter provides a custom parse_html method.
    adapter = SUPPLIER_ADAPTERS.get(canonical)
    if adapter is not None and hasattr(adapter, "parse_html"):
        result = adapter.parse_html(html_content, product_url=product_url)
        if result:
            return result

    # Built-in parse dispatch for known suppliers.
    if canonical in {"fisher-scientific", "acros-organics", "alfa-aesar"}:
        return parse_fisher_product_page_html(html_content, product_url=product_url)
    if canonical == "tci":
        return parse_tci_product_page_html(html_content, product_url=product_url)
    if canonical == "sigma-aldrich":
        return _parse_sigma_product_page_html(html_content, product_url=product_url)
    return {}


def _persist_raw_snapshot(
    *,
    snapshot_dir: str | Path,
    supplier: str,
    reagent_name: str,
    product_url: str,
    html_content: str,
    candidate: Mapping[str, Any],
) -> dict[str, str]:
    canonical = get_supplier_canonical_name(supplier)
    root = Path(snapshot_dir) / canonical
    root.mkdir(parents=True, exist_ok=True)
    stem = slugify_record_name(str(candidate.get("product_code") or reagent_name))
    html_path = root / f"{stem}.html"
    meta_path = root / f"{stem}.json"
    
    _atomic_write_text(html_path, html_content)
    
    meta_text = json.dumps(
        {
            "supplier": canonical,
            "reagent_name": reagent_name,
            "product_url": product_url,
            "captured_at": _now_iso(),
            "product_code": candidate.get("product_code"),
            "product_title": candidate.get("product_title"),
            "cas_number": candidate.get("cas_number"),
        },
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"
    _atomic_write_text(meta_path, meta_text)
    
    return {"html_path": str(html_path), "meta_path": str(meta_path)}


def _read_snapshot_html(snapshot_entry: Mapping[str, Any]) -> str | None:
    html_path = str(snapshot_entry.get("html_path") or "").strip()
    if not html_path:
        return None
    path = Path(html_path)
    if not path.exists():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return None


def _upsert_registry_entry(
    registry: dict[str, Any],
    *,
    supplier: str,
    reagent_name: str,
    reagent_slug: str,
    candidate: Mapping[str, Any],
    snapshot_paths: Mapping[str, Any] | None = None,
    completeness: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    suppliers = registry.setdefault("suppliers", {})
    if not isinstance(suppliers, dict):
        suppliers = {}
        registry["suppliers"] = suppliers
    supplier_entries = suppliers.setdefault(supplier, {})
    if not isinstance(supplier_entries, dict):
        supplier_entries = {}
        suppliers[supplier] = supplier_entries

    entry = {
        "supplier": supplier,
        "reagent_name": reagent_name,
        "reagent_slug": reagent_slug,
        "product_url": candidate.get("product_url"),
        "product_code": candidate.get("product_code"),
        "product_title": candidate.get("product_title"),
        "cas_number": candidate.get("cas_number"),
        "search_query": candidate.get("search_query") or candidate.get("supplier_search_query"),
        "search_variant": candidate.get("search_variant") or candidate.get("supplier_search_variant"),
        "evidence_url": candidate.get("evidence_url"),
        "evidence_text": candidate.get("evidence_text"),
        "capture_confidence": candidate.get("capture_confidence"),
        "source_capture_method": candidate.get("source_capture_method"),
        "updated_at": _now_iso(),
    }
    if snapshot_paths:
        entry.update(
            {
                "html_path": snapshot_paths.get("html_path"),
                "meta_path": snapshot_paths.get("meta_path"),
            }
        )
    if completeness:
        entry["completeness"] = deepcopy(dict(completeness))
    supplier_entries[reagent_slug] = {key: value for key, value in entry.items() if value not in (None, "", [], {})}
    return supplier_entries[reagent_slug]


def _section_present(record: Mapping[str, Any], keys: Iterable[str]) -> bool:
    return any(record.get(key) not in (None, "", [], {}) for key in keys)


def score_supplier_record_completeness(
    record: Mapping[str, Any],
    *,
    page_section_availability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    sections = {
        "identity": bool(record.get("product_url")) and bool(record.get("product_title")) and bool(record.get("product_code") or record.get("cas_number")),
        "commercial": _section_present(record, ("package_sizes", "offers", "unit_price", "supplier_sku_variants")),
        "storage": _section_present(record, ("storage_temp", "storage_class", "condition_to_avoid")),
        "safety": _section_present(
            record,
            (
                "signal_word",
                "ghs_hazard_codes",
                "transport_hazard_class",
                "transport_un_number",
                "handling_notes",
            ),
        ),
        "physchem": _section_present(record, ("molecular_formula", "molecular_weight", "density_g_ml", "flash_point_c", "boiling_point_c")),
    }
    availability = {
        name: True
        for name in sections
    }
    if isinstance(page_section_availability, Mapping):
        for name in sections:
            if name in page_section_availability:
                availability[name] = bool(page_section_availability.get(name))

    expected_sections = [name for name, available in availability.items() if available]
    unavailable_sections = [name for name, available in availability.items() if not available]
    if not expected_sections:
        expected_sections = list(sections)

    present = sum(1 for name in expected_sections if sections.get(name))
    score = round(present / len(expected_sections), 3)
    missing_sections = [name for name in expected_sections if not sections.get(name)]
    if all(sections.get(name) for name in expected_sections):
        status = "complete"
    elif sections["identity"] and present >= min(2, len(expected_sections)):
        status = "partial"
    else:
        status = "sparse"
    return {
        "status": status,
        "score": score,
        "sections": sections,
        "available_sections": expected_sections,
        "unavailable_sections": unavailable_sections,
        "missing_sections": missing_sections,
    }


_COMPLETENESS_RANK = {
    "sparse": 0,
    "partial": 1,
    "complete": 2,
}


def meets_min_completeness(status: str | None, minimum: str = "sparse") -> bool:
    actual_rank = _COMPLETENESS_RANK.get(str(status or "").strip().lower(), -1)
    minimum_rank = _COMPLETENESS_RANK.get(str(minimum or "").strip().lower(), 0)
    return actual_rank >= minimum_rank


def run_supplier_pipeline(
    supplier: str,
    reagent_name: str,
    *,
    fallback_dir: str | Path = "data/knowledge_base/supplier_sds/base",
    seed_candidate: Mapping[str, Any] | None = None,
    snapshot_dir: str | Path | None = None,
    registry_path: str | Path | None = None,
    prefer_registry: bool = True,
    prefer_snapshot: bool = True,
    max_results: int = 8,
) -> dict[str, Any]:
    canonical = get_supplier_canonical_name(supplier)
    fallback_record = _load_optional_fallback_record(fallback_dir, reagent_name)

    # P0: Pre-populate name_hints from PubChem synonyms when missing.
    # This greatly improves discovery hit rate for reagents with multiple
    # common names (e.g. ethanol / ethyl alcohol / methylcarbinol).
    if not fallback_record.get("name_hints") and not fallback_record.get("synonyms"):
        pubchem_hints = _prefetch_pubchem_name_hints(reagent_name, fallback_record)
        if pubchem_hints:
            fallback_record["name_hints"] = pubchem_hints

    reagent_slug = _registry_slug(reagent_name, fallback_record)
    resolved_registry_path = registry_path or _default_registry_path()
    registry = _load_url_registry(resolved_registry_path) if prefer_registry else {"suppliers": {}}
    registry_entry = _get_registry_entry(registry, supplier=canonical, reagent_slug=reagent_slug) if prefer_registry else None
    raw_registry_candidate = _candidate_from_registry_entry(registry_entry or {}) if registry_entry else None
    registry_candidate = validate_supplier_candidate(canonical, reagent_name, fallback_record, raw_registry_candidate)
    if raw_registry_candidate and registry_candidate is None and prefer_registry:
        if _delete_registry_entry(registry, supplier=canonical, reagent_slug=reagent_slug):
            _persist_url_registry(resolved_registry_path, registry)
        registry_entry = None
    raw_seeded_candidate = dict(seed_candidate) if isinstance(seed_candidate, Mapping) else None
    seeded_candidate = validate_supplier_candidate(canonical, reagent_name, fallback_record, raw_seeded_candidate)
    if (
        seeded_candidate is None
        and isinstance(raw_seeded_candidate, Mapping)
        and bool(raw_seeded_candidate.get("_trusted_seed"))
        and str(raw_seeded_candidate.get("product_url") or "").strip()
    ):
        seeded_candidate = dict(raw_seeded_candidate)
    target_policy = resolve_catalog_target_policy(reagent_name, fallback_record)

    if not registry_candidate and not seeded_candidate and isinstance(target_policy, Mapping):
        return {
            "supplier": canonical,
            "reagent_name": reagent_name,
            "fallback_slug": reagent_slug,
            "fallback_record_found": bool(fallback_record.get("cas_number") or (Path(fallback_dir) / f"{slugify_record_name(reagent_name)}.json").exists()),
            "discovery": {
                "status": "target_policy_blocked",
                "candidate": None,
                "registry_entry": deepcopy(registry_entry) if registry_entry else None,
            },
            "target_policy": deepcopy(target_policy),
            "pipeline_status": str(target_policy.get("pipeline_status") or "target_policy_blocked"),
            "registry_entry": deepcopy(registry_entry) if registry_entry else None,
        }

    if (
        registry_entry
        and registry_candidate is None
        and seeded_candidate is None
        and not _candidate_from_registry_entry(registry_entry)
        and _is_recent_registry_miss(registry_entry)
    ):
        return {
            "supplier": canonical,
            "reagent_name": reagent_name,
            "fallback_slug": reagent_slug,
            "fallback_record_found": bool(fallback_record.get("cas_number") or (Path(fallback_dir) / f"{slugify_record_name(reagent_name)}.json").exists()),
            "discovery": {
                "status": "registry_miss",
                "candidate": None,
                "registry_entry": deepcopy(registry_entry),
            },
            "pipeline_status": "discover_miss",
            "registry_entry": deepcopy(registry_entry),
        }

    candidate = registry_candidate or seeded_candidate or discover_supplier_candidate(canonical, reagent_name, fallback_record, max_results=max_results)
    discovery_status = "miss"
    if registry_candidate:
        discovery_status = "registry_hit"
    elif seeded_candidate:
        discovery_status = "seed_hit"
    elif candidate:
        discovery_status = "hit"
    result: dict[str, Any] = {
        "supplier": canonical,
        "reagent_name": reagent_name,
        "fallback_slug": reagent_slug,
        "fallback_record_found": bool(fallback_record.get("cas_number") or (Path(fallback_dir) / f"{slugify_record_name(reagent_name)}.json").exists()),
        "discovery": {
            "status": discovery_status,
            "candidate": deepcopy(candidate) if candidate else None,
            "registry_entry": deepcopy(registry_entry) if registry_entry else None,
        },
    }
    if not candidate:
        if prefer_registry:
            registry_entry = _upsert_registry_miss_entry(
                registry,
                supplier=canonical,
                reagent_name=reagent_name,
                reagent_slug=reagent_slug,
            )
            _persist_url_registry(resolved_registry_path, registry)
            result["registry_entry"] = deepcopy(registry_entry)
        result["pipeline_status"] = "discover_miss"
        return result

    product_url = str(candidate.get("product_url") or "").strip()
    # Normalize locale in the discovered URL (e.g. JP → US).
    product_url = normalize_product_url_locale(product_url)
    candidate["product_url"] = product_url
    if not product_url:
        result["pipeline_status"] = "discovered_without_url"
        return result

    snapshot_entry = None
    if prefer_snapshot:
        snapshot_entry = _snapshot_entry_from_registry_or_candidate(registry_entry, candidate)
    html_content = _read_snapshot_html(snapshot_entry or {}) if prefer_snapshot else None
    fetch_source = "snapshot" if html_content else "live"
    if not html_content:
        html_content = _fetch_raw_supplier_html(canonical, product_url)
    if not html_content:
        result["pipeline_status"] = "fetch_failed"
        result["fetch"] = {"status": "failed", "product_url": product_url, "source": fetch_source}
        return result

    snapshot_root = snapshot_dir or _default_snapshot_dir()
    snapshot_paths = _persist_raw_snapshot(
        snapshot_dir=snapshot_root,
        supplier=canonical,
        reagent_name=reagent_name,
        product_url=product_url,
        html_content=html_content,
        candidate=candidate,
    )
    parsed = _parse_raw_supplier_html(canonical, html_content, product_url=product_url)
    page_section_availability = None
    if isinstance(parsed, dict):
        page_section_availability = parsed.pop("_page_section_availability", None)
    merged_candidate = dict(candidate)
    for key, value in parsed.items():
        if value not in (None, "", [], {}):
            merged_candidate[key] = value
    normalized = build_search_supplier_record(fallback_record, merged_candidate)
    # Ensure the final record URL is locale-normalized.
    if normalized.get("product_url"):
        normalized["product_url"] = normalize_product_url_locale(
            str(normalized["product_url"]),
        )
    completeness = score_supplier_record_completeness(
        normalized,
        page_section_availability=page_section_availability,
    )

    # P1: SLM fallback — when regex parse is sparse and SLM is enabled,
    # run the consistency-checked SLM parser to fill gaps.
    if completeness.get("status") == "sparse":
        try:
            from chemconsensus.tools.supplier_llm_parse import (
                llm_parse_enabled,
                llm_parse_supplier_html,
                merge_llm_parsed_fields,
            )

            if llm_parse_enabled():
                logger.info(
                    "Sparse parse for %s/%s — attempting SLM fallback",
                    canonical, reagent_name,
                )
                llm_result = llm_parse_supplier_html(
                    html_content,
                    supplier=canonical,
                    reagent_name=reagent_name,
                    product_url=product_url,
                )
                if llm_result:
                    normalized = merge_llm_parsed_fields(normalized, llm_result)
                    completeness = score_supplier_record_completeness(
                        normalized,
                        page_section_availability=page_section_availability,
                    )
                    logger.info(
                        "SLM fallback improved %s/%s: %s → %s (score %.3f)",
                        canonical, reagent_name,
                        "sparse", completeness.get("status"),
                        completeness.get("score", 0.0),
                    )
        except Exception as exc:
            logger.debug("SLM fallback skipped: %s", exc)

    registry_entry = _upsert_registry_entry(
        registry,
        supplier=canonical,
        reagent_name=reagent_name,
        reagent_slug=reagent_slug,
        candidate=merged_candidate,
        snapshot_paths=snapshot_paths,
        completeness=completeness,
    )
    _persist_url_registry(resolved_registry_path, registry)

    result["fetch"] = {
        "status": "ok",
        "source": fetch_source,
        "product_url": product_url,
        "html_bytes": len(html_content.encode("utf-8")),
        **snapshot_paths,
    }
    result["parsed_record"] = parsed
    result["normalized_record"] = normalized
    result["completeness"] = completeness
    result["registry_entry"] = deepcopy(registry_entry)
    result["pipeline_status"] = f'parsed_{completeness["status"]}'
    return result


def annotate_supplier_record_with_pipeline_metadata(
    record: Mapping[str, Any],
    pipeline_result: Mapping[str, Any],
) -> dict[str, Any]:
    annotated = dict(record)
    completeness = pipeline_result.get("completeness")
    fetch = pipeline_result.get("fetch")
    discovery = pipeline_result.get("discovery")
    registry_entry = pipeline_result.get("registry_entry")

    if isinstance(completeness, Mapping):
        annotated["crawl_completeness_status"] = completeness.get("status")
        annotated["crawl_completeness_score"] = completeness.get("score")
        annotated["crawl_missing_sections"] = list(completeness.get("missing_sections") or [])
        annotated["crawl_available_sections"] = list(completeness.get("available_sections") or [])
        annotated["crawl_unavailable_sections"] = list(completeness.get("unavailable_sections") or [])
        sections = completeness.get("sections")
        if isinstance(sections, Mapping):
            annotated["crawl_completeness_sections"] = dict(sections)
    if isinstance(fetch, Mapping):
        annotated["crawl_fetch_source"] = fetch.get("source")
        if fetch.get("html_path"):
            annotated["raw_html_snapshot_path"] = fetch.get("html_path")
        if fetch.get("meta_path"):
            annotated["raw_html_snapshot_meta_path"] = fetch.get("meta_path")
    if isinstance(discovery, Mapping):
        annotated["crawl_discovery_status"] = discovery.get("status")

    annotated["crawl_pipeline_status"] = pipeline_result.get("pipeline_status")
    replayable = False
    if isinstance(registry_entry, Mapping):
        replayable = bool(registry_entry.get("product_url") and registry_entry.get("html_path"))
        if registry_entry.get("updated_at"):
            annotated["crawl_registry_updated_at"] = registry_entry.get("updated_at")
    annotated["crawl_registry_replayable"] = replayable
    return annotated


def merge_existing_supplier_record_with_pipeline(
    existing_record: Mapping[str, Any],
    normalized_record: Mapping[str, Any],
    pipeline_result: Mapping[str, Any],
) -> dict[str, Any]:
    merged = dict(existing_record)
    for key, value in normalized_record.items():
        if value not in (None, "", [], {}):
            merged[key] = deepcopy(value)
    return annotate_supplier_record_with_pipeline_metadata(merged, pipeline_result)


def classify_supplier_pipeline_result(result: Mapping[str, Any]) -> dict[str, Any]:
    pipeline_status = str(result.get("pipeline_status") or "").strip().lower()
    supplier = str(result.get("supplier") or "").strip()
    discovery = result.get("discovery")
    if not isinstance(discovery, Mapping):
        discovery = {}
    fetch = result.get("fetch")
    if not isinstance(fetch, Mapping):
        fetch = {}
    completeness = result.get("completeness")
    if not isinstance(completeness, Mapping):
        completeness = {}
    normalized_record = result.get("normalized_record")
    if not isinstance(normalized_record, Mapping):
        normalized_record = {}
    registry_entry = result.get("registry_entry")
    if not isinstance(registry_entry, Mapping):
        registry_entry = {}
    target_policy = result.get("target_policy")
    if not isinstance(target_policy, Mapping):
        target_policy = {}

    product_title = str(normalized_record.get("product_title") or "").strip()
    product_code = str(normalized_record.get("product_code") or "").strip()
    product_url = str(normalized_record.get("product_url") or "").strip()
    if not product_title or not product_code or not product_url:
        candidate = discovery.get("candidate")
        if isinstance(candidate, Mapping):
            product_title = product_title or str(candidate.get("product_title") or "").strip()
            product_code = product_code or str(candidate.get("product_code") or "").strip()
            product_url = product_url or str(candidate.get("product_url") or "").strip()

    completeness_status = str(completeness.get("status") or "").strip().lower()
    if not completeness_status and pipeline_status.startswith("parsed_"):
        completeness_status = pipeline_status.split("_", 1)[1]

    if pipeline_status.startswith("parsed_"):
        status = "hit"
        resolution = "covered"
    elif pipeline_status in {"target_unavailable", "target_overbroad"} or str(discovery.get("status") or "").strip().lower() == "target_policy_blocked":
        status = "blocked"
        resolution = "blocked"
    elif pipeline_status in {"discover_miss", "discovered_without_url", "fetch_failed"}:
        status = "miss"
        resolution = "unresolved"
    else:
        status = "error"
        resolution = "unresolved"

    snapshot_path = str(fetch.get("html_path") or registry_entry.get("html_path") or "").strip()
    replayable = bool(product_url and snapshot_path)

    return {
        "supplier": supplier,
        "status": status,
        "resolution": resolution,
        "pipeline_status": pipeline_status,
        "discovery_status": str(discovery.get("status") or "").strip(),
        "fetch_source": str(fetch.get("source") or "").strip(),
        "completeness": completeness_status or None,
        "review_required": bool(normalized_record.get("needs_review")),
        "product_title": product_title or None,
        "product_code": product_code or None,
        "product_url": product_url or None,
        "snapshot_path": snapshot_path or None,
        "replayable": replayable,
        "target_policy_classification": str(target_policy.get("classification") or "").strip() or None,
        "target_policy_reason": str(target_policy.get("reason") or "").strip() or None,
        "suggested_targets": list(target_policy.get("suggested_targets") or []),
    }


def _select_best_hit(
    supplier_results: list[dict[str, Any]],
    *,
    requested_suppliers: Iterable[str],
) -> dict[str, Any] | None:
    requested_order = {
        get_supplier_canonical_name(name): index
        for index, name in enumerate(requested_suppliers)
    }
    hits = [item for item in supplier_results if item.get("status") == "hit"]
    if not hits:
        return None

    completeness_rank = {"sparse": 0, "partial": 1, "complete": 2}

    def score(item: Mapping[str, Any]) -> tuple[int, int, int, int, int]:
        supplier = str(item.get("supplier") or "").strip()
        completeness = str(item.get("completeness") or "").strip().lower()
        return (
            completeness_rank.get(completeness, -1),
            0 if bool(item.get("review_required")) else 1,
            1 if bool(item.get("replayable")) else 0,
            1 if str(item.get("product_code") or "").strip() else 0,
            -requested_order.get(supplier, 999),
        )

    return dict(max(hits, key=score))


def build_supplier_tool_contract(
    reagent_name: str,
    *,
    requested_suppliers: Iterable[str],
    results: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    requested_suppliers_list = list(requested_suppliers)
    supplier_results = [classify_supplier_pipeline_result(item) for item in results]

    hit_count = sum(1 for item in supplier_results if item["status"] == "hit")
    blocked_count = sum(1 for item in supplier_results if item["status"] == "blocked")
    miss_count = sum(1 for item in supplier_results if item["status"] == "miss")
    error_count = sum(1 for item in supplier_results if item["status"] == "error")
    complete_hits = sum(1 for item in supplier_results if item["status"] == "hit" and item["completeness"] == "complete")
    partial_hits = sum(1 for item in supplier_results if item["status"] == "hit" and item["completeness"] == "partial")
    sparse_hits = sum(1 for item in supplier_results if item["status"] == "hit" and item["completeness"] == "sparse")
    replayable_hits = sum(1 for item in supplier_results if item["status"] == "hit" and item["replayable"])
    total = len(supplier_results)
    resolved_count = hit_count + blocked_count
    unresolved_count = miss_count + error_count
    best_hit = _select_best_hit(
        supplier_results,
        requested_suppliers=requested_suppliers_list,
    )

    if error_count:
        overall_status = "error"
    elif hit_count and unresolved_count:
        overall_status = "mixed"
    elif hit_count:
        overall_status = "covered"
    elif blocked_count and unresolved_count:
        overall_status = "blocked_mixed"
    elif blocked_count:
        overall_status = "blocked_only"
    elif miss_count:
        overall_status = "unresolved"
    else:
        overall_status = "empty"

    if error_count:
        recommended_action = "inspect_errors"
        suggested_exit_code = 3
    elif best_hit is not None:
        recommended_action = "use_best_hit"
        suggested_exit_code = 0
    elif blocked_count and unresolved_count == 0:
        recommended_action = "use_blocked_suggestions"
        suggested_exit_code = 0
    elif unresolved_count:
        recommended_action = "inspect_unresolved_suppliers"
        suggested_exit_code = 2
    else:
        recommended_action = "inspect_empty_result"
        suggested_exit_code = 1

    return {
        "contract_version": "supplier_pipeline_tool_v1",
        "reagent": reagent_name,
        "requested_suppliers": requested_suppliers_list,
        "summary": {
            "overall_status": overall_status,
            "recommended_action": recommended_action,
            "suggested_exit_code": suggested_exit_code,
            "total_suppliers": total,
            "resolved_suppliers": resolved_count,
            "unresolved_suppliers": unresolved_count,
            "hit_suppliers": hit_count,
            "blocked_suppliers": blocked_count,
            "miss_suppliers": miss_count,
            "error_suppliers": error_count,
            "complete_hits": complete_hits,
            "partial_hits": partial_hits,
            "sparse_hits": sparse_hits,
            "replayable_hits": replayable_hits,
            "resolution_rate": round(resolved_count / total, 3) if total else 0.0,
        },
        "best_hit": best_hit,
        "supplier_results": supplier_results,
    }


def run_multi_supplier_pipeline(
    reagent_name: str,
    *,
    suppliers: Iterable[str],
    fallback_dir: str | Path = "data/knowledge_base/supplier_sds/base",
    snapshot_dir: str | Path | None = None,
    registry_path: str | Path | None = None,
    prefer_registry: bool = True,
    prefer_snapshot: bool = True,
    max_results: int = 8,
) -> list[dict[str, Any]]:
    return [
        run_supplier_pipeline(
            supplier,
            reagent_name,
            fallback_dir=fallback_dir,
            snapshot_dir=snapshot_dir,
            registry_path=registry_path,
            prefer_registry=prefer_registry,
            prefer_snapshot=prefer_snapshot,
            max_results=max_results,
        )
        for supplier in suppliers
    ]


# ── Incremental update: refresh stale / missed entries ────────────


_DEFAULT_SUPPLIERS = ("sigma-aldrich", "fisher-scientific", "tci", "acros-organics", "alfa-aesar")


def find_stale_registry_entries(
    *,
    registry_path: str | Path | None = None,
    max_age_days: float = 30.0,
    include_misses: bool = True,
    include_sparse: bool = True,
    suppliers: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan the URL registry for entries that need refreshing.

    Returns a list of ``{supplier, reagent_slug, reagent_name, reason}``
    dicts for entries that are:
      - older than *max_age_days*
      - recorded as ``discover_miss`` with expired TTL
      - marked as ``sparse`` completeness

    This drives the incremental update: instead of re-crawling all 176
    reagents across all suppliers, only the stale subset is refreshed.
    """
    resolved_path = Path(registry_path) if registry_path else _default_registry_path()
    registry = _load_url_registry(resolved_path)
    supplier_filter = set(suppliers) if suppliers else None
    stale: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    max_age_seconds = max_age_days * 86400

    suppliers_data = registry.get("suppliers")
    if not isinstance(suppliers_data, dict):
        return stale

    for supplier_name, entries in suppliers_data.items():
        if supplier_filter and supplier_name not in supplier_filter:
            continue
        if not isinstance(entries, dict):
            continue
        for reagent_slug, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            reagent_name = str(entry.get("reagent_name") or reagent_slug)
            updated_at = _parse_registry_timestamp(entry.get("updated_at"))
            age_seconds = (now - updated_at).total_seconds() if updated_at else float("inf")

            # Case 1: expired miss — TTL passed, worth retrying.
            last_status = str(entry.get("last_status") or "").strip().lower()
            if include_misses and last_status == "discover_miss":
                if age_seconds > _REGISTRY_MISS_TTL_HOURS * 3600:
                    stale.append({
                        "supplier": supplier_name,
                        "reagent_slug": reagent_slug,
                        "reagent_name": reagent_name,
                        "reason": "expired_miss",
                        "age_days": round(age_seconds / 86400, 1),
                        "miss_count": entry.get("miss_count", 0),
                    })
                continue

            # Case 2: stale successful entry — older than max_age_days.
            if age_seconds > max_age_seconds:
                stale.append({
                    "supplier": supplier_name,
                    "reagent_slug": reagent_slug,
                    "reagent_name": reagent_name,
                    "reason": "stale",
                    "age_days": round(age_seconds / 86400, 1),
                })
                continue

            # Case 3: sparse completeness — worth re-parsing.
            if include_sparse:
                completeness = entry.get("completeness")
                if isinstance(completeness, dict):
                    status = str(completeness.get("status") or "").strip().lower()
                    if status == "sparse":
                        stale.append({
                            "supplier": supplier_name,
                            "reagent_slug": reagent_slug,
                            "reagent_name": reagent_name,
                            "reason": "sparse_completeness",
                            "age_days": round(age_seconds / 86400, 1),
                        })

    return stale


def run_incremental_refresh(
    *,
    max_age_days: float = 30.0,
    include_misses: bool = True,
    include_sparse: bool = True,
    suppliers: Iterable[str] | None = None,
    registry_path: str | Path | None = None,
    fallback_dir: str | Path = "data/knowledge_base/supplier_sds/base",
    snapshot_dir: str | Path | None = None,
    dry_run: bool = False,
    max_items: int | None = None,
) -> dict[str, Any]:
    """Incrementally refresh only stale/missed/sparse registry entries.

    This is much faster than a full re-crawl because it skips entries
    that are still fresh and complete.

    Args:
        max_age_days: Re-crawl entries older than this many days.
        include_misses: Also retry expired discover_miss entries.
        include_sparse: Also retry entries with sparse completeness.
        suppliers: Limit to these suppliers (default: all).
        dry_run: If True, only report what would be refreshed.
        max_items: Cap the number of entries to refresh per invocation.
            Prevents unbounded network requests on large registries.
            None means no limit.

    Returns a summary dict with counts and per-entry results.
    """
    stale_entries = find_stale_registry_entries(
        registry_path=registry_path,
        max_age_days=max_age_days,
        include_misses=include_misses,
        include_sparse=include_sparse,
        suppliers=suppliers,
    )

    total_stale = len(stale_entries)
    if max_items is not None and len(stale_entries) > max_items:
        stale_entries = stale_entries[:max_items]

    summary = {
        "total_stale": total_stale,
        "capped_to": len(stale_entries),
        "by_reason": {},
        "by_supplier": {},
        "dry_run": dry_run,
        "results": [],
    }

    for entry in stale_entries:
        reason = entry["reason"]
        supplier = entry["supplier"]
        summary["by_reason"][reason] = summary["by_reason"].get(reason, 0) + 1
        summary["by_supplier"][supplier] = summary["by_supplier"].get(supplier, 0) + 1

    if dry_run:
        summary["stale_entries"] = stale_entries
        return summary

    refreshed = 0
    failed = 0
    for entry in stale_entries:
        try:
            result = run_supplier_pipeline(
                entry["supplier"],
                entry["reagent_name"],
                fallback_dir=fallback_dir,
                snapshot_dir=snapshot_dir,
                registry_path=registry_path,
                prefer_registry=False,  # Force re-discovery.
                prefer_snapshot=False,  # Force live fetch.
            )
            status = result.get("pipeline_status", "unknown")
            summary["results"].append({
                "supplier": entry["supplier"],
                "reagent_name": entry["reagent_name"],
                "reason": entry["reason"],
                "new_status": status,
            })
            if status.startswith("parsed_"):
                refreshed += 1
            else:
                failed += 1
        except Exception as exc:
            logger.warning(
                "Incremental refresh failed for %s/%s: %s",
                entry["supplier"], entry["reagent_name"], exc,
            )
            failed += 1
            summary["results"].append({
                "supplier": entry["supplier"],
                "reagent_name": entry["reagent_name"],
                "reason": entry["reason"],
                "new_status": f"error: {exc}",
            })

    summary["refreshed"] = refreshed
    summary["failed"] = failed
    return summary
