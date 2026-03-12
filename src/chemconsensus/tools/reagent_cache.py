"""Shared PubChem data cache for cross-agent data sharing.


Provides a thread-safe, per-run cache that stores PubChem query results
so that multiple agents (Toxicologist, Logistics Manager, etc.) don't
make duplicate API calls for the same reagents.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Any

from chemconsensus.tools.pubchem import (
    CompoundInfo,
    PhysicalProperties,
    PubChemError,
    ToxicityData,
    get_compound_by_name,
    get_physical_properties,
    get_toxicity,
)

logger = logging.getLogger(__name__)

def clean_reagent_name(name: str) -> str:
    """Normalize reagent names to improve PubChem hit rates and cache deduplication.
    
    Removes state markers (e.g., (aq), (s)) and common adjectives (e.g., anhydrous, ice-cold).
    """
    import re
    # Phase 38+: Load from Centralized Config
    from pathlib import Path
    import json
    root = Path(__file__).resolve().parent.parent.parent.parent
    p_path = root / "data" / "physics_engine.json"
    adjective_list = [rf"\b{a}\b" for a in ["anhydrous", "ice-cold", "pure", "dry", "dilute", "concentrated"]]
    if p_path.exists():
        try:
            with open(p_path, "r") as f:
                cfg = json.load(f).get("reagent_cleaning_parameters", {})
                if "adjectives" in cfg:
                    adjective_list = [rf"\b{a}\b" for a in cfg["adjectives"]]
        except:
            pass
            
    for adj in adjective_list:
        name = re.sub(adj, '', name, flags=re.IGNORECASE)
    
    # Load additional regexes from config (Phase 4 Hardening)
    state_marker_re = r"\((aq|s|l|g|soln)\)"
    quantity_re = r"\([\d\.]+\s*(mg|g|kg|ml|l|mol|mmol|w/w|v/v|%)\)"
    
    if p_path.exists():
        try:
            with open(p_path, "r") as f:
                cfg = json.load(f).get("reagent_cleaning_parameters", {})
                if "state_marker_regex" in cfg:
                    state_marker_re = cfg["state_marker_regex"]
                if "quantity_regex" in cfg:
                    quantity_re = cfg["quantity_regex"]
        except:
            pass

    # Remove state markers, plus any trailing quantity/concentration in parentheses
    name = re.sub(state_marker_re, '', name, flags=re.IGNORECASE)
    
    # Remove any trailing parentheses that look like quantities even if not explicitly matched above
    name = re.sub(quantity_re, '', name)

    # Remove any empty parentheses left behind by adjective removal
    empty_paren_re = r"\(\s*\)"
    if p_path.exists():
        try:
            with open(p_path, "r") as f:
                cfg = json.load(f).get("reagent_cleaning_parameters", {})
                if "empty_parentheses_regex" in cfg:
                    empty_paren_re = cfg["empty_parentheses_regex"]
        except:
            pass
            
    name = re.sub(empty_paren_re, '', name)
    
    # Clean up stray hyphens, commas, and excessive spaces
    name = re.sub(r'^[-\s,]+', '', name)
    name = re.sub(r'\s+', ' ', name)
    
    return name.strip().lower()


@dataclass
class ReagentEntry:
    """Cached data for a single reagent."""

    compound: CompoundInfo | None = None
    toxicity: ToxicityData | None = None
    physical: PhysicalProperties | None = None
    error: str | None = None


class ReagentCache:
    """Thread-safe per-run cache for PubChem reagent data.

    Usage:
        cache = ReagentCache()
        entry = cache.get_or_fetch("ethanol")
        # entry.compound, entry.toxicity, entry.physical are populated
    """

    def __init__(self) -> None:
        self._data: dict[str, ReagentEntry] = {}
        self._futures: dict[str, Future[ReagentEntry]] = {}
        self._lock = threading.Lock()
        
        # Phase 50: Persistent Offline Cache
        from pathlib import Path
        import json
        self.cache_dir = Path(__file__).resolve().parent.parent.parent.parent / "data" / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._load_persistent_cache()

    def _load_persistent_cache(self):
        """Load reagents from the persistent local storage."""
        import json
        from chemconsensus.tools.pubchem import CompoundInfo, PhysicalProperties, ToxicityData
        
        for p in self.cache_dir.glob("*.json"):
            try:
                with open(p, "r") as f:
                    data = json.load(f)
                    entry = ReagentEntry(
                        compound=CompoundInfo(**data["compound"]) if data.get("compound") else None,
                        toxicity=ToxicityData(**data["toxicity"]) if data.get("toxicity") else None,
                        physical=PhysicalProperties(**data["physical"]) if data.get("physical") else None,
                        error=data.get("error")
                    )
                    self._data[p.stem] = entry
            except Exception as e:
                logger.debug(f"Failed to load cache for {p.stem}: {e}")

    def _save_persistent_entry(self, key: str, entry: ReagentEntry):
        """Save a single reagent entry to disk."""
        import json
        import dataclasses
        path = self.cache_dir / f"{key}.json"
        try:
            # Simple recursive dataclass to dict conversion
            data = {
                "compound": dataclasses.asdict(entry.compound) if entry.compound else None,
                "toxicity": dataclasses.asdict(entry.toxicity) if entry.toxicity else None,
                "physical": dataclasses.asdict(entry.physical) if entry.physical else None,
                "error": entry.error
            }
            with open(path, "w") as f:
                json.dump(data, f, indent=4)
        except Exception as e:
            logger.debug(f"Failed to save cache for {key}: {e}")

    def get_or_fetch(self, reagent_name: str) -> ReagentEntry:
        """Get cached data or fetch from PubChem.

        Thread-safe: only the first caller for a given reagent will
        make the API call; subsequent callers blocking on the same pending request
        or immediately get the cached result.
        """
        # Normalize the name to prevent duplicate API calls for "Ethanol" vs "ethanol"
        # and remove fragmenting prefixes like "ice-cold" to ensure a single cache entry.
        cache_key = clean_reagent_name(reagent_name)

        # Fast path: already cached or already in-flight
        with self._lock:
            if cache_key in self._data:
                return self._data[cache_key]
            
            if cache_key in self._futures:
                future = self._futures[cache_key]
            else:
                future = Future()
                self._futures[cache_key] = future
                # This thread is the "winner" and must perform the fetch.
                # All other threads will block on this future.
                do_fetch = True
        
        # If we didn't create the future, block and wait for the winner to finish
        if 'do_fetch' not in locals():
            return future.result()

        # Slow path: fetch from PubChem (outside lock to avoid blocking other reagents)
        entry = ReagentEntry()
        try:
            compound = get_compound_by_name(cache_key)
            entry.compound = compound
            cid = compound.cid # Added

            try:
                toxicity = get_toxicity(cid)
                if toxicity:
                    entry.toxicity = toxicity
            except Exception as exc:
                logger.warning(f"Failed to fetch toxicology for {reagent_name}: {exc}")

            try:
                props = get_physical_properties(cid)
                if props:
                    entry.physical = props # Changed from entry.experimental_properties to match dataclass
            except Exception as exc:
                logger.warning(f"Failed to fetch physical props for {cache_key}: {exc}")

        except Exception as exc:
            logger.warning(f"PubChem lookup failed for {cache_key} ({reagent_name}): {exc}")
            entry.error = str(exc)
            
        finally:
            # Guarantee resolution to prevent waiting threads from deadlocking
            with self._lock:
                self._data[cache_key] = entry
                if cache_key in self._futures:
                    del self._futures[cache_key]
                
            if not future.done():
                future.set_result(entry)
                
            # Phase 50: Persist new entry
            if not entry.error:
                self._save_persistent_entry(cache_key, entry)
                
        return entry

    def get_all_names(self) -> list[str]:
        """Return all cached reagent names."""
        with self._lock:
            return list(self._data.keys())

    def prefetch(self, names: list[str]) -> None:
        """Prefetch data for a list of reagent names."""
        for name in names:
            self.get_or_fetch(name)