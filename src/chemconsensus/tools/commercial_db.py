"""Commercially Available Reagent Database.

Builds and queries a unified index of reagents that are proven to be
commercially available from the supplier SDS directories.

This database is distinct from PubChem (which covers *all* known
molecules reported in the literature).  The Commercial DB represents
only what a lab can actually *purchase* — the advisor described this
as the "subset" of PubChem that is commercially available.

Usage:
    from chemconsensus.tools.commercial_db import CommercialReagentDB

    db = CommercialReagentDB()          # scans all supplier_sds_* dirs
    db.is_available("acetone")          # True
    db.get_suppliers("acetone")         # [{"supplier": "sigma-aldrich", ...}, ...]
    db.get_best_offer("acetone")        # cheapest/most-complete record
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from chemconsensus.paths import SUPPLIER_SDS_DIR
from chemconsensus.tools.record_importer import slugify_record_name

logger = logging.getLogger(__name__)

_DEFAULT_SDS_DIR_NAMES = (
    "base",
    "sigma",
    "fisher",
    "tci",
    "acros",
    "alfa",
)


def _find_data_root() -> Path:
    """Locate the canonical supplier SDS directory."""
    return SUPPLIER_SDS_DIR


class CommercialReagentDB:
    """In-memory index of commercially available reagents.

    Scans all ``data/knowledge_base/supplier_sds/base_*`` directories on construction and
    builds lookup maps by name-slug and CAS number.
    """

    def __init__(
        self,
        data_root: Path | str | None = None,
        sds_dir_names: tuple[str, ...] = _DEFAULT_SDS_DIR_NAMES,
    ) -> None:
        self._root = Path(data_root) if data_root else _find_data_root()
        self._by_slug: dict[str, list[dict[str, Any]]] = {}
        self._by_cas: dict[str, list[dict[str, Any]]] = {}
        self._all_records: list[dict[str, Any]] = []
        self._load(sds_dir_names)

    def _load(self, sds_dir_names: tuple[str, ...]) -> None:
        for dir_name in sds_dir_names:
            sds_dir = self._root / dir_name
            if not sds_dir.is_dir():
                legacy_root = Path(__file__).resolve().parent.parent.parent.parent / "data"
                legacy_name = "supplier_sds" if dir_name == "base" else f"supplier_sds_{dir_name}"
                sds_dir = legacy_root / legacy_name
            if not sds_dir.is_dir():
                continue
            for path in sorted(sds_dir.glob("*.json")):
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(record, dict):
                    continue
                record.setdefault("_source_dir", dir_name)
                record.setdefault("_source_file", path.name)
                self._all_records.append(record)

                # Index by slug.
                name = str(record.get("name") or path.stem).strip()
                slug = slugify_record_name(name, fallback=path.stem)
                self._by_slug.setdefault(slug, []).append(record)
                # Also index the raw stem.
                if path.stem != slug:
                    self._by_slug.setdefault(path.stem, []).append(record)

                # Index by CAS.
                cas = str(record.get("cas_number") or "").strip()
                if cas:
                    self._by_cas.setdefault(cas, []).append(record)

        logger.info(
            "CommercialReagentDB loaded %d records from %d directories",
            len(self._all_records),
            sum(1 for d in sds_dir_names if (self._root / d).is_dir()),
        )

    # ── Queries ────────────────────────────────────────────────────

    def is_available(self, name_or_cas: str) -> bool:
        """Return True if any supplier has this reagent."""
        return bool(self.get_suppliers(name_or_cas))

    def get_suppliers(self, name_or_cas: str) -> list[dict[str, Any]]:
        """Return all supplier records for a reagent (by name or CAS)."""
        query = name_or_cas.strip()
        slug = slugify_record_name(query, fallback=query)
        records = list(self._by_slug.get(slug, []))
        if not records:
            records = list(self._by_cas.get(query, []))
        return records

    def get_best_offer(self, name_or_cas: str) -> dict[str, Any] | None:
        """Return the most complete supplier record for a reagent.

        "Best" is determined by ``crawl_completeness_score`` descending.
        """
        records = self.get_suppliers(name_or_cas)
        if not records:
            return None
        return max(
            records,
            key=lambda r: float(r.get("crawl_completeness_score") or 0.0),
        )

    def unique_reagent_count(self) -> int:
        """Number of unique reagent slugs across all suppliers."""
        # Deduplicate by CAS when available, else by slug.
        seen: set[str] = set()
        for record in self._all_records:
            cas = str(record.get("cas_number") or "").strip()
            if cas:
                seen.add(f"cas:{cas}")
            else:
                name = str(record.get("name") or record.get("_source_file", "")).strip()
                seen.add(f"slug:{slugify_record_name(name)}")
        return len(seen)

    def supplier_counts(self) -> dict[str, int]:
        """Number of records per supplier."""
        counts: dict[str, int] = {}
        for record in self._all_records:
            supplier = str(record.get("supplier") or record.get("_source_dir") or "unknown").strip()
            counts[supplier] = counts.get(supplier, 0) + 1
        return dict(sorted(counts.items()))

    def summary_stats(self) -> dict[str, Any]:
        """Overview statistics for diagnostics."""
        return {
            "total_records": len(self._all_records),
            "unique_reagents": self.unique_reagent_count(),
            "by_supplier": self.supplier_counts(),
            "indexed_slugs": len(self._by_slug),
            "indexed_cas": len(self._by_cas),
        }

    def query_by_cas(self, cas_number: str) -> list[dict[str, Any]]:
        """Return all supplier records for a CAS number."""
        cas = cas_number.strip()
        return list(self._by_cas.get(cas, []))

    def query_by_supplier(self, supplier: str) -> list[dict[str, Any]]:
        """Return all records from a specific supplier."""
        supplier_lower = supplier.strip().lower()
        return [
            r for r in self._all_records
            if str(r.get("supplier") or r.get("_source_dir") or "").strip().lower() == supplier_lower
        ]

    def query_by_hazard(self, signal_word: str | None = None, ghs_code: str | None = None) -> list[dict[str, Any]]:
        """Filter records by safety hazard criteria.

        Args:
            signal_word: Filter by signal word (e.g. "DANGER", "WARNING").
            ghs_code: Filter by GHS hazard code (e.g. "H225", "H301").
        """
        results: list[dict[str, Any]] = []
        for record in self._all_records:
            if signal_word:
                rec_sw = str(record.get("signal_word") or "").strip().upper()
                if rec_sw != signal_word.strip().upper():
                    continue
            if ghs_code:
                rec_codes = record.get("ghs_hazard_codes") or []
                if not isinstance(rec_codes, list):
                    rec_codes = [str(rec_codes)]
                if ghs_code.strip().upper() not in [c.strip().upper() for c in rec_codes]:
                    continue
            results.append(record)
        return results

    def search(self, query: str) -> list[dict[str, Any]]:
        """Substring search across name, CAS, and product title fields.

        Matches any record where the query appears as a substring in
        the reagent name, CAS number, product title, or synonyms.
        """
        q = query.strip().lower()
        if not q:
            return []
        results: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for record in self._all_records:
            rid = id(record)
            if rid in seen_ids:
                continue
            searchable = " ".join([
                str(record.get("name") or ""),
                str(record.get("cas_number") or ""),
                str(record.get("product_title") or ""),
                " ".join(record.get("synonyms") or []),
            ]).lower()
            if q in searchable:
                results.append(record)
                seen_ids.add(rid)
        return results

    def compare_suppliers(self, name_or_cas: str) -> list[dict[str, Any]]:
        """Compare offers from all suppliers for a given reagent.

        Returns a list of supplier-specific summaries sorted by
        completeness score descending.
        """
        records = self.get_suppliers(name_or_cas)
        comparisons: list[dict[str, Any]] = []
        for r in records:
            comparisons.append({
                "supplier": r.get("supplier") or r.get("_source_dir"),
                "name": r.get("name"),
                "cas_number": r.get("cas_number"),
                "product_code": r.get("product_code"),
                "purity": r.get("purity"),
                "grade": r.get("grade"),
                "signal_word": r.get("signal_word"),
                "ghs_hazard_codes": r.get("ghs_hazard_codes"),
                "package_sizes": r.get("package_sizes"),
                "unit_price": r.get("unit_price"),
                "currency": r.get("currency"),
                "completeness_score": r.get("crawl_completeness_score", 0.0),
                "commercially_available": r.get("commercially_available", True),
            })
        comparisons.sort(key=lambda x: float(x.get("completeness_score") or 0), reverse=True)
        return comparisons

    def export_index(self, output_path: Path | str | None = None) -> Path:
        """Write a lightweight reagent availability index to JSON."""
        if output_path is None:
            output_path = self._root / "commercial_reagent_index.json"
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        index_records: list[dict[str, Any]] = []
        for record in self._all_records:
            index_records.append({
                "name": record.get("name"),
                "cas_number": record.get("cas_number"),
                "supplier": record.get("supplier"),
                "product_code": record.get("product_code"),
                "commercially_available": record.get("commercially_available", True),
                "completeness_score": record.get("crawl_completeness_score"),
                "signal_word": record.get("signal_word"),
                "source_dir": record.get("_source_dir"),
            })

        payload = {
            "stats": self.summary_stats(),
            "records": index_records,
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        logger.info("Exported commercial index to %s (%d records)", path, len(index_records))
        return path
