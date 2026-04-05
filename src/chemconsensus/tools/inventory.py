"""Laboratory Inventory Management System (LIMS).

Provides a persistent, JSON-backed reagent inventory that supports:
  - Adding / removing / updating items
  - Quantity tracking and consumption logging
  - Partial-match search
  - Thread-safe atomic file writes

Storage: ``data/inventory.json``
"""

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class InventoryItem(BaseModel):
    """Represents a reagent in the lab inventory."""
    name: str
    cas_number: str = ""
    quantity_g: float = Field(description="Quantity available in grams or mL")
    location: str = Field(description="Storage location (e.g., Cabinet A, Flammables)")
    purity: str = Field(description="Purity grade (e.g., 99.9%, ACS Reagent)")
    hazard_class: str | None = None
    supplier: str | None = None
    product_code: str | None = None
    added_at: str = ""
    updated_at: str = ""


def _default_inventory_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent / "data" / "inventory.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON to a file atomically to prevent concurrent corruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8",
    ) as tf:
        tf.write(text)
        temp_name = tf.name
    os.replace(temp_name, path)


class LabInventory:
    """Persistent, JSON-backed lab inventory.

    Usage::

        inv = LabInventory()
        inv.add_item("Ethanol", quantity_g=2000, location="Flammables Cabinet",
                      purity="95%", hazard_class="Flammable")
        inv.check("ethanol")
        inv.consume("ethanol", amount_g=50, purpose="Washing glassware")
        inv.remove_item("ethanol")
    """

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path else _default_inventory_path()
        self._items: dict[str, dict[str, Any]] = {}
        self._by_cas: dict[str, str] = {}  # CAS → item key
        self._consumption_log: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            self._items = {}
            self._by_cas = {}
            self._consumption_log = []
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self._items = data.get("items", {})
            self._consumption_log = data.get("consumption_log", [])
        except Exception as exc:
            logger.warning("Failed to load inventory from %s: %s", self._path, exc)
            self._items = {}
            self._consumption_log = []
        self._rebuild_cas_index()

    def _rebuild_cas_index(self) -> None:
        """Rebuild the CAS → item-key lookup index."""
        self._by_cas = {}
        for key, item in self._items.items():
            cas = str(item.get("cas_number") or "").strip()
            if cas:
                self._by_cas[cas] = key

    def _save(self) -> None:
        _atomic_write_json(self._path, {
            "items": self._items,
            "consumption_log": self._consumption_log,
            "updated_at": _now_iso(),
        })

    @staticmethod
    def _key(name: str) -> str:
        return name.strip().lower()

    def add_item(
        self,
        name: str,
        *,
        cas_number: str = "",
        quantity_g: float = 0.0,
        location: str = "",
        purity: str = "",
        hazard_class: str | None = None,
        supplier: str | None = None,
        product_code: str | None = None,
    ) -> dict[str, Any]:
        """Add a new item or update an existing one."""
        key = self._key(name)
        now = _now_iso()
        existing = self._items.get(key)

        item = InventoryItem(
            name=name.strip(),
            cas_number=cas_number.strip(),
            quantity_g=quantity_g,
            location=location.strip(),
            purity=purity.strip(),
            hazard_class=hazard_class,
            supplier=supplier,
            product_code=product_code,
            added_at=existing["added_at"] if existing else now,
            updated_at=now,
        )
        self._items[key] = item.model_dump()
        cas = cas_number.strip()
        if cas:
            self._by_cas[cas] = key
        self._save()
        logger.info("Inventory: added/updated '%s' (%sg at %s)", name, quantity_g, location)
        return self._items[key]

    def remove_item(self, name: str) -> bool:
        """Remove an item from the inventory. Returns True if found."""
        key = self._key(name)
        if key in self._items:
            cas = str(self._items[key].get("cas_number") or "").strip()
            del self._items[key]
            if cas and self._by_cas.get(cas) == key:
                del self._by_cas[cas]
            self._save()
            logger.info("Inventory: removed '%s'", name)
            return True
        return False

    def update_quantity(self, name: str, new_quantity_g: float) -> dict[str, Any] | None:
        """Set the quantity of an existing item."""
        key = self._key(name)
        item = self._items.get(key)
        if not item:
            return None
        item["quantity_g"] = new_quantity_g
        item["updated_at"] = _now_iso()
        self._save()
        return item

    def consume(
        self,
        name: str,
        amount_g: float,
        *,
        purpose: str = "",
    ) -> dict[str, Any] | None:
        """Record consumption of a reagent. Reduces quantity and logs the event."""
        key = self._key(name)
        item = self._items.get(key)
        if not item:
            logger.warning("Inventory: cannot consume '%s' — not found", name)
            return None

        old_qty = item["quantity_g"]
        new_qty = max(0.0, old_qty - amount_g)
        item["quantity_g"] = new_qty
        item["updated_at"] = _now_iso()

        self._consumption_log.append({
            "name": item["name"],
            "amount_g": amount_g,
            "old_quantity_g": old_qty,
            "new_quantity_g": new_qty,
            "purpose": purpose,
            "timestamp": _now_iso(),
        })

        self._save()
        logger.info(
            "Inventory: consumed %.1fg of '%s' (%.1f → %.1f)",
            amount_g, name, old_qty, new_qty,
        )
        return item

    def check(self, name_or_cas: str) -> dict[str, Any] | None:
        """Check if a chemical is available in inventory (by name or CAS)."""
        query = name_or_cas.strip()
        key = self._key(query)
        # Exact name match.
        item = self._items.get(key)
        if item and item.get("quantity_g", 0) > 0:
            return item
        # CAS index lookup.
        cas_key = self._by_cas.get(query)
        if cas_key:
            item = self._items.get(cas_key)
            if item and item.get("quantity_g", 0) > 0:
                return item
        # Partial name match fallback.
        for k, v in self._items.items():
            if key in k or k in key:
                if v.get("quantity_g", 0) > 0:
                    return v
        return None

    def list_all(self) -> list[dict[str, Any]]:
        """Return all inventory items."""
        return list(self._items.values())

    def list_low_stock(self, threshold_g: float = 10.0) -> list[dict[str, Any]]:
        """Return items below the given quantity threshold."""
        return [
            item for item in self._items.values()
            if item.get("quantity_g", 0) <= threshold_g
        ]

    def get_consumption_log(self, name: str | None = None) -> list[dict[str, Any]]:
        """Return consumption history, optionally filtered by reagent name."""
        if name is None:
            return list(self._consumption_log)
        key = self._key(name)
        return [
            entry for entry in self._consumption_log
            if self._key(entry.get("name", "")) == key
        ]

    def summary(self) -> dict[str, Any]:
        """Return inventory summary statistics."""
        items = list(self._items.values())
        return {
            "total_items": len(items),
            "in_stock": sum(1 for i in items if i.get("quantity_g", 0) > 0),
            "out_of_stock": sum(1 for i in items if i.get("quantity_g", 0) <= 0),
            "total_consumption_events": len(self._consumption_log),
            "storage_path": str(self._path),
        }


# ── Backwards-compatible API ─────────────────────────────────────

_DEFAULT_INVENTORY: LabInventory | None = None


def _get_default_inventory() -> LabInventory:
    """Return a cached default LabInventory singleton."""
    global _DEFAULT_INVENTORY  # noqa: PLW0603
    if _DEFAULT_INVENTORY is None:
        _DEFAULT_INVENTORY = LabInventory()
    return _DEFAULT_INVENTORY


def check_local_inventory(chemical_name: str) -> dict | None:
    """Check if a chemical is available in the lab inventory.

    This is the original API used by agents.  It now delegates to the
    persistent LabInventory via a cached singleton (avoids re-reading
    disk on every call).

    Args:
        chemical_name: The name of the chemical to search for.

    Returns:
        A dictionary containing inventory details if found, or None.
    """
    return _get_default_inventory().check(chemical_name)
