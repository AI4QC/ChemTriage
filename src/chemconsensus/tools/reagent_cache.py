"""Shared PubChem data cache for cross-agent data sharing.


Provides a thread-safe, per-run cache that stores PubChem query results
so that multiple agents (Toxicologist, Logistics Manager, etc.) don't
make duplicate API calls for the same reagents.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from chemconsensus.errors import failure_registry, FailureEvent

from chemconsensus.tools.pubchem import (
    CompoundInfo,
    PhysicalProperties,
    ToxicityData,
    get_compound_by_name,
    get_physical_properties,
    get_toxicity,
)
from chemconsensus.paths import PHYSICS_DIR

logger = logging.getLogger(__name__)

# Module-level cache for reagent cleaning config (avoids re-reading on every call)
_reagent_cleaning_config: dict | None = None


def _strip_trailing_numeric_parenthetical(name: str) -> str:
    """Remove one trailing balanced parenthetical only when it contains a digit.

    A backwards balance scan is linear in the input length.  The previous nested
    regex could backtrack exponentially on prose such as
    ``(source-defined (not exceeding half syringe volume))``.
    """
    candidate = name.rstrip()
    if not candidate.endswith(")"):
        return candidate

    depth = 0
    opening_index: int | None = None
    for index in range(len(candidate) - 1, -1, -1):
        char = candidate[index]
        if char == ")":
            depth += 1
        elif char == "(":
            depth -= 1
            if depth == 0:
                opening_index = index
                break
            if depth < 0:
                return candidate

    if opening_index is None or depth != 0:
        return candidate

    parenthetical = candidate[opening_index:]
    if not any(char.isdigit() for char in parenthetical):
        return candidate
    return candidate[:opening_index].rstrip()


def _get_cleaning_config() -> dict:
    """Load and cache the reagent_cleaning_parameters from governance config.

    Resolution order:
      1. data/knowledge_base/physics/governance.yaml  (canonical source)
      2. data/knowledge_base/physics_engine.json      (legacy fallback)
      3. Empty dict → uses hardcoded defaults in clean_reagent_name()
    """
    global _reagent_cleaning_config
    if _reagent_cleaning_config is not None:
        return _reagent_cleaning_config

    from pathlib import Path
    import json as _json

    root = Path(__file__).resolve().parent.parent.parent.parent

    # 1. Try governance.yaml (canonical)
    governance_path = PHYSICS_DIR / "governance.yaml"
    if not governance_path.exists():
        governance_path = root / "data" / "physics" / "governance.yaml"
    if governance_path.exists():
        try:
            import yaml as _yaml
            with open(governance_path, "r", encoding="utf-8-sig") as f:
                governance_data = _yaml.safe_load(f) or {}
            _reagent_cleaning_config = governance_data.get("reagent_cleaning_parameters", {})
            if _reagent_cleaning_config:
                return _reagent_cleaning_config
        except Exception:
            pass

    # 2. Legacy fallback: physics_engine.json
    legacy_path = root / "data" / "physics_engine.json"
    if legacy_path.exists():
        try:
            with open(legacy_path, "r", encoding="utf-8-sig") as f:
                _reagent_cleaning_config = _json.load(f).get("reagent_cleaning_parameters", {})
                return _reagent_cleaning_config
        except Exception:
            pass

    _reagent_cleaning_config = {}
    return _reagent_cleaning_config


def clean_reagent_name(name: str) -> str:
    """Normalize reagent names to improve PubChem hit rates and cache deduplication.
    
    Removes state markers (e.g., (aq), (s)) and common adjectives (e.g., anhydrous, ice-cold).
    """
    import re
    cfg = _get_cleaning_config()
    
    # Build adjective patterns from config or defaults
    default_adjectives = ["anhydrous", "ice-cold", "pure", "dry", "dilute", "concentrated"]
    adjective_list = [rf"\b{a}\b" for a in cfg.get("adjectives", default_adjectives)]
            
    for adj in adjective_list:
        name = re.sub(adj, '', name, flags=re.IGNORECASE)
    
    # Regex patterns from config or defaults
    state_marker_re = cfg.get("state_marker_regex", r"\((aq|s|l|g|soln)\)")
    quantity_re = cfg.get("quantity_regex", r"\([\d\.]+\s*(mg|g|kg|ml|l|mol|mmol|w/w|v/v|%)\)")
    empty_paren_re = cfg.get("empty_parentheses_regex", r"\(\s*\)")

    # Remove state markers, plus any trailing quantity/concentration in parentheses
    name = re.sub(state_marker_re, '', name, flags=re.IGNORECASE)
    
    # Remove any trailing parentheses that look like quantities even if not explicitly matched above
    name = re.sub(quantity_re, '', name, flags=re.IGNORECASE)

    # Remove any empty parentheses left behind by adjective removal
    name = re.sub(empty_paren_re, '', name)

    # Strip trailing descriptive quantities such as "(5 drops (approx. 0.2 ml))",
    # "(2 mL)", "(1.0 g, 98%)", "(approximately 5 mL)".
    # Use a balanced backwards scan rather than a nested regex: the latter can
    # exhibit catastrophic backtracking on nested prose with no digit.
    for _ in range(3):
        prev = name
        name = _strip_trailing_numeric_parenthetical(name)
        if name == prev:
            break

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
    cached_at: float = 0.0  # Unix timestamp of when this entry was cached
    search_chain_exhausted: bool = False  # True when PubChem + all name variants all returned 404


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
        
        # TTL configuration (default: 1 hour)
        import json as _json
        from pathlib import Path as _Path
        _ppath = PHYSICS_DIR / "governance.yaml"
        self._ttl_seconds: float = 3600.0
        if _ppath.exists():
            try:
                import yaml as _yaml
                with open(_ppath, "r", encoding="utf-8-sig") as _f:
                    _cfg = (_yaml.safe_load(_f) or {}).get("reagent_cache", {})
                    self._ttl_seconds = float(_cfg.get("ttl_seconds", 3600.0))
            except Exception:
                pass
        else:
            _legacy_ppath = _Path(__file__).resolve().parent.parent.parent.parent / "data" / "physics_engine.json"
            if _legacy_ppath.exists():
                try:
                    with open(_legacy_ppath, "r", encoding="utf-8-sig") as _f:
                        _cfg = _json.load(_f).get("reagent_cache", {})
                        self._ttl_seconds = float(_cfg.get("ttl_seconds", 3600.0))
                except Exception:
                    pass

        # Persistent Offline Cache (PostgreSQL Connection Pool)
        import os
        try:
            from psycopg2.pool import ThreadedConnectionPool
            # Attempt to use specific Config if provided, else fallback to global env
            from chemconsensus.config import Config
            try:
                _cfg = Config.from_env()
                db_url = _cfg.database_url
            except Exception:
                db_url = os.getenv("DATABASE_URL", "postgresql://user:password@localhost/chemconsensus")
            
            self.pool = ThreadedConnectionPool(1, 20, dsn=db_url)
            self._init_db()
            self._load_persistent_cache()
            logger.info("ReagentCache successfully connected to PostgreSQL")
        except Exception as e:
            failure_registry.record(FailureEvent(
                module="tools.reagent_cache",
                function="__init__",
                error_type=type(e).__name__,
                message=f"Postgres Connection Failed: {e}",
                fallback_used="Local Memory Cache"
            ))
            logger.warning(f"Failed to connect to Postgres for ReagentCache (fallback to pure memory cache): {e}")
            self.pool = None

    def _is_expired(self, entry: ReagentEntry) -> bool:
        """Check if a cache entry has exceeded the TTL."""
        import time as _time
        if entry.cached_at <= 0:
            return False  # Legacy entries without timestamp are never expired
        return (_time.time() - entry.cached_at) > self._ttl_seconds

    def _init_db(self):
        query = '''
            CREATE TABLE IF NOT EXISTS reagent_cache (
                name VARCHAR(255) PRIMARY KEY,
                data JSONB,
                cached_at FLOAT
            )
        '''
        conn = self.pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute(query)
            conn.commit()
        finally:
            self.pool.putconn(conn)

    def _load_persistent_cache(self):
        """Load reagents from the persistent local storage."""
        import json
        from chemconsensus.tools.pubchem import CompoundInfo, PhysicalProperties, ToxicityData
        
        if not self.pool: return
        conn = self.pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT name, data, cached_at FROM reagent_cache")
                for row in cur.fetchall():
                    name, data_json, cached_at = row
                    data = data_json if isinstance(data_json, dict) else json.loads(data_json)
                    entry = ReagentEntry(
                        compound=CompoundInfo(**data["compound"]) if data.get("compound") else None,
                        toxicity=ToxicityData(**data["toxicity"]) if data.get("toxicity") else None,
                        physical=PhysicalProperties(**data["physical"]) if data.get("physical") else None,
                        error=data.get("error"),
                        cached_at=cached_at,
                    )
                    self._data[name] = entry
        except Exception as e:
            logger.debug(f"Failed to load cache from Postgres: {e}")
        finally:
            self.pool.putconn(conn)

    def _save_persistent_entry(self, key: str, entry: ReagentEntry):
        """Save a single reagent entry to disk."""
        import json
        import dataclasses
        if not self.pool: return
        try:
            data = {
                "compound": dataclasses.asdict(entry.compound) if entry.compound else None,
                "toxicity": dataclasses.asdict(entry.toxicity) if entry.toxicity else None,
                "physical": dataclasses.asdict(entry.physical) if entry.physical else None,
                "error": entry.error,
            }
            conn = self.pool.getconn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        '''
                        INSERT INTO reagent_cache (name, data, cached_at) 
                        VALUES (%s, %s, %s)
                        ON CONFLICT (name) DO UPDATE SET data = EXCLUDED.data, cached_at = EXCLUDED.cached_at
                        ''',
                        (key, json.dumps(data), entry.cached_at)
                    )
                conn.commit()
            finally:
                self.pool.putconn(conn)
        except Exception as e:
            logger.debug(f"Failed to save cache for {key} to Postgres: {e}")

    def get_or_fetch(self, reagent_name: str) -> ReagentEntry:
        """Get cached data or fetch from PubChem.

        Thread-safe: only the first caller for a given reagent will
        make the API call; subsequent callers blocking on the same pending request
        or immediately get the cached result.
        """
        # Normalize the name to prevent duplicate API calls for "Ethanol" vs "ethanol"
        # and remove fragmenting prefixes like "ice-cold" to ensure a single cache entry.
        cache_key = clean_reagent_name(reagent_name)

        # Fast path: already cached (and not expired) or already in-flight
        with self._lock:
            if cache_key in self._data and not self._is_expired(self._data[cache_key]):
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
        import time as _time
        entry = ReagentEntry(cached_at=_time.time())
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
            # Try alternative name forms before giving up
            entry = self._try_name_variants(cache_key, reagent_name, entry)

        finally:
            # Guarantee resolution to prevent waiting threads from deadlocking
            with self._lock:
                self._data[cache_key] = entry
                if cache_key in self._futures:
                    del self._futures[cache_key]
                
            if not future.done():
                future.set_result(entry)
                
            # Persist new entry to disk
            if not entry.error:
                self._save_persistent_entry(cache_key, entry)
                
        return entry

    def get_cached(self, reagent_name: str) -> "ReagentEntry | None":
        """Return the in-memory cache entry without triggering any PubChem fetch.

        Returns None if the reagent has not been looked up yet.
        """
        cache_key = clean_reagent_name(reagent_name)
        with self._lock:
            return self._data.get(cache_key)

    def _try_name_variants(self, cache_key: str, original_name: str, failed_entry: "ReagentEntry") -> "ReagentEntry":
        """After a PubChem 404, try IUPAC-style name simplifications.

        If all variants also fail, marks the entry as search_chain_exhausted=True.
        """
        import re
        variants: list[str] = []

        # Strip parenthetical qualifiers: "sodium chloride (anhydrous)" → "sodium chloride"
        stripped = re.sub(r"\(.*?\)", "", cache_key).strip()
        if stripped and stripped != cache_key:
            variants.append(stripped)

        # Try splitting on commas (IUPAC names often contain them)
        if "," in cache_key:
            variants.append(cache_key.split(",")[0].strip())

        for variant in variants:
            try:
                compound = get_compound_by_name(variant)
                import time as _time
                good_entry = ReagentEntry(cached_at=_time.time(), compound=compound)
                try:
                    good_entry.toxicity = get_toxicity(compound.cid)
                except Exception:
                    pass
                try:
                    good_entry.physical = get_physical_properties(compound.cid)
                except Exception:
                    pass
                logger.info(f"PubChem variant hit for '{original_name}' via '{variant}'")
                return good_entry
            except Exception:
                continue

        failed_entry.search_chain_exhausted = True
        logger.warning(f"All PubChem name variants exhausted for '{original_name}'. Marking as unknown.")
        return failed_entry

    def get_all_names(self) -> list[str]:
        """Return all cached reagent names."""
        with self._lock:
            return list(self._data.keys())

    def prefetch(self, names: list[str]) -> None:
        """Prefetch data for a list of reagent names."""
        for name in names:
            self.get_or_fetch(name)
