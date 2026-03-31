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

from chemconsensus.tools.record_importer import slugify_record_name

logger = logging.getLogger(__name__)

_DEFAULT_SDS_DIR_NAMES = (
    "supplier_sds",
    "supplier_sds_sigma",
    "supplier_sds_fisher",
    "supplier_sds_tci",
    "supplier_sds_acros",
    "supplier_sds_alfa",
)


def _find_data_root() -> Path:
    """Locate the project ``data/`` directory."""
    return Path(__file__).resolve().parent.parent.parent.parent / "data"


class CommercialReagentDB:
    """In-memory index of commercially available reagents.

    Scans all ``data/supplier_sds_*`` directories on construction and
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
