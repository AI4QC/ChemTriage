"""PubChem PUG REST API integration for chemical safety data retrieval."""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import requests
from urllib.parse import quote
from chemconsensus import constants

logger = logging.getLogger(__name__)

# PubChem API Endpoints
PUBCHEM_BASE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
PUBCHEM_VIEW = "https://pubchem.ncbi.nlm.nih.gov/rest/pug_view"

# Load Centralized Config (Phase 38+)
import json
from pathlib import Path

def _get_pubchem_config():
    # Attempt to find physics_engine.json
    root = Path(__file__).resolve().parent.parent.parent.parent
    p_path = root / "data" / "physics_engine.json"
    if p_path.exists():
        try:
            with open(p_path, "r") as f:
                return json.load(f).get("pubchem_parameters", {})
        except:
            return {}
    return {}

_P_CFG = _get_pubchem_config()

# Timeout for API requests (seconds)
REQUEST_TIMEOUT = _P_CFG.get("request_timeout", constants.PUBCHEM_REQUEST_TIMEOUT)

# Thread-safe rate limiter
_rate_lock = threading.Lock()
_last_request_time = constants.ZERO_FLOAT
_MIN_INTERVAL = _P_CFG.get("min_interval_s", constants.PUBCHEM_MIN_INTERVAL)


def _rate_limited_get(url: str, **kwargs: Any) -> Any:
    """Thread-safe rate-limited HTTP GET for PubChem."""
    global _last_request_time
    with _rate_lock:
        now = time.monotonic()
        elapsed = now - _last_request_time
        if elapsed < _MIN_INTERVAL:
            time.sleep(_MIN_INTERVAL - elapsed)
        _last_request_time = time.monotonic()
    return requests.get(url, **kwargs)


@dataclass
class CompoundInfo:
    """Basic compound information from PubChem."""

    cid: int
    name: str
    molecular_formula: str = ""
    molecular_weight: float = constants.ZERO_FLOAT
    iupac_name: str = ""
    canonical_smiles: str = ""
    xlogp: float | None = None
    synonyms: list[str] = field(default_factory=list)


@dataclass
class ToxicityData:
    """Toxicity information for a compound."""

    cid: int
    ld50_values: list[str] = field(default_factory=list)
    ghs_classifications: list[str] = field(default_factory=list)
    hazard_statements: list[str] = field(default_factory=list)
    signal_word: str = ""


@dataclass
class SafetyInfo:
    """Safety Data Sheet (SDS) summary for a compound."""

    cid: int
    first_aid: list[str] = field(default_factory=list)
    handling_storage: list[str] = field(default_factory=list)
    personal_protection: list[str] = field(default_factory=list)
    fire_fighting: list[str] = field(default_factory=list)


@dataclass
class PhysicalProperties:
    """Physical and chemical properties for a compound."""

    cid: int
    cas_number: str = ""
    boiling_point: list[str] = field(default_factory=list)
    flash_point: list[str] = field(default_factory=list)
    melting_point: list[str] = field(default_factory=list)
    density: list[str] = field(default_factory=list)
    solubility: list[str] = field(default_factory=list)
    autoignition_temperature: list[str] = field(default_factory=list)
    flammability_limits: list[str] = field(default_factory=list)


class PubChemError(Exception):
    """Raised when PubChem API returns an error or compound is not found."""


def get_compound_by_name(name: str) -> CompoundInfo:
    """Look up a compound by name and return basic information.

    Args:
        name: Common or IUPAC name of the compound (e.g., 'water', 'ethanol').

    Returns:
        CompoundInfo with CID, formula, molecular weight, etc.

    Raises:
        PubChemError: If compound not found or API error.
    """
    url = f"{PUBCHEM_BASE}/compound/name/{quote(name)}/JSON"
    try:
        resp = _rate_limited_get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
    except Exception as exc:
        # Check if it's a requests exception without importing it globally
        exc_type = type(exc).__name__
        if "HTTPError" in exc_type:
            status_code = getattr(exc.response, "status_code", constants.ZERO_INT)
            text = getattr(exc.response, "text", "")[:constants.PUBCHEM_TEXT_PREVIEW_LIMIT]
            if status_code == constants.HTTP_NOT_FOUND:
                raise PubChemError(f"Compound not found: {name!r}") from exc
            raise PubChemError(f"PubChem API error ({status_code}): {text}") from exc
        raise PubChemError(f"Network error querying PubChem: {exc}") from exc

    data = resp.json()
    compounds = data.get("PC_Compounds", [])
    if not compounds:
        raise PubChemError(f"No compound data returned for: {name!r}")

    compound = compounds[constants.ZERO_INT]
    cid = compound.get("id", {}).get("id", {}).get("cid", constants.DEFAULT_CID)

    # Extract properties from the nested structure
    props: dict[str, Any] = {}
    for prop in compound.get("props", []):
        urn = prop.get("urn", {})
        label = urn.get("label", "")
        name_field = urn.get("name", "")
        value = prop.get("value", {})

        key = f"{label}|{name_field}" if name_field else label

        # Extract the actual value (could be sval, fval, ival, etc.)
        val = value.get("sval") or value.get("fval") or value.get("ival", "")
        props[key] = val

    # Attempt to fetch synonyms to support hazard classification
    synonyms: list[str] = []
    try:
        syn_url = f"{PUBCHEM_BASE}/compound/cid/{cid}/synonyms/JSON"
        syn_resp = _rate_limited_get(syn_url, timeout=REQUEST_TIMEOUT)
        if syn_resp.status_code == constants.HTTP_OK:
            syn_info = syn_resp.json().get("InformationList", {}).get("Information", [])
            if syn_info:
                synonyms = syn_info[0].get("Synonym", [])[:constants.PUBCHEM_SYNONYM_LIMIT]  # Take top 50
    except requests.exceptions.RequestException as exc:
        logger.warning(constants.PUB_WARN_SYNONYMS.format(cid=cid, exc=exc))

    return CompoundInfo(
        cid=cid,
        name=name,
        molecular_formula=str(props.get("Molecular Formula", "")),
        molecular_weight=float(props.get("Molecular Weight", constants.DEFAULT_MW_G_MOL) or constants.DEFAULT_MW_G_MOL),
        iupac_name=str(props.get("IUPAC Name|Preferred", props.get("IUPAC Name", ""))),
        canonical_smiles=str(props.get("SMILES|Canonical", "")),
        xlogp=float(props.get("XLogP3", props.get("XLogP3-AA"))) if "XLogP3" in props or "XLogP3-AA" in props else None,
        synonyms=synonyms,
    )


def get_toxicity(cid: int) -> ToxicityData:
    """Retrieve toxicity data for a compound by CID.

    Args:
        cid: PubChem Compound ID.

    Returns:
        ToxicityData with LD50 values, GHS classifications, and hazard statements.

    Raises:
        PubChemError: If CID not found or API error.
    """
    toxicity = ToxicityData(cid=cid)

    # --- GHS Classification via PUG View ---
    ghs_url = f"{PUBCHEM_VIEW}/data/compound/{cid}/JSON?heading=GHS+Classification"
    try:
        resp = _rate_limited_get(ghs_url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == constants.HTTP_OK:
            _parse_ghs_data(resp.json(), toxicity)
        else:
            logger.warning(constants.PUB_WARN_GHS_MISS.format(cid=cid, status=resp.status_code))
    except Exception as exc:
        logger.warning(constants.PUB_WARN_GHS_FAIL.format(cid=cid, exc=exc))

    # --- LD50 via PUG View ---
    tox_url = f"{PUBCHEM_VIEW}/data/compound/{cid}/JSON?heading=Toxicity"
    try:
        resp = _rate_limited_get(tox_url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == constants.HTTP_OK:
            _parse_ld50_data(resp.json(), toxicity)
        else:
            logger.warning(constants.PUB_WARN_TOX_MISS.format(cid=cid, status=resp.status_code))
    except Exception as exc:
        logger.warning(constants.PUB_WARN_TOX_FAIL.format(cid=cid, exc=exc))

    return toxicity


def get_safety_info(cid: int) -> SafetyInfo:
    """Retrieve safety data sheet (SDS) summary for a compound.

    Args:
        cid: PubChem Compound ID.

    Returns:
        SafetyInfo with first aid, handling, protection, and fire-fighting data.

    Raises:
        PubChemError: If CID not found or API error.
    """
    safety = SafetyInfo(cid=cid)
    url = f"{PUBCHEM_VIEW}/data/compound/{cid}/JSON?heading=Safety+and+Hazards"
    try:
        resp = _rate_limited_get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == constants.HTTP_OK:
            _parse_safety_data(resp.json(), safety)
        else:
            logger.warning(constants.PUB_WARN_SAF_MISS.format(cid=cid, status=resp.status_code))
    except Exception as exc:
        logger.warning(constants.PUB_WARN_SAF_FAIL.format(cid=cid, exc=exc))

    return safety


def get_physical_properties(cid: int) -> PhysicalProperties:
    """Retrieve physical properties for a compound by CID.

    Args:
        cid: PubChem Compound ID.

    Returns:
        PhysicalProperties with CAS, boiling point, flash point, etc.
    """
    props = PhysicalProperties(cid=cid)

    # --- Experimental Properties via PUG View ---
    exp_url = f"{PUBCHEM_VIEW}/data/compound/{cid}/JSON?heading=Experimental+Properties"
    try:
        resp = _rate_limited_get(exp_url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == constants.HTTP_OK:
            _parse_experimental_properties(resp.json(), props)
        else:
            logger.warning(constants.PUB_WARN_EXP_MISS.format(cid=cid, status=resp.status_code))
    except Exception as exc:
        logger.warning(constants.PUB_WARN_EXP_FAIL.format(cid=cid, exc=exc))

    # --- CAS Number via PUG View ---
    cas_url = f"{PUBCHEM_VIEW}/data/compound/{cid}/JSON?heading=CAS"
    try:
        resp = _rate_limited_get(cas_url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == constants.HTTP_OK:
            strings = _extract_strings_recursive(resp.json(), max_depth=constants.MAX_RECURSION_DEPTH_UI)
            # Find the first string that looks like a CAS number
            cas_pattern = re.compile(constants.CAS_REGEX)
            for s in strings:
                if cas_pattern.match(s.strip()):
                    props.cas_number = s.strip()
                    break
            
            if not props.cas_number and strings:
                props.cas_number = strings[constants.ZERO_INT].strip()
        else:
            logger.warning(constants.PUB_WARN_CAS_MISS.format(cid=cid, status=resp.status_code))
    except Exception as exc:
        logger.warning(constants.PUB_WARN_CAS_FAIL.format(cid=cid, exc=exc))

    return props


# ── Internal helpers ──────────────────────────────────────────────


def _extract_strings_recursive(node: Any, depth: int = constants.ZERO_INT, max_depth: int = constants.PUBCHEM_MAX_RECURSION_DEPTH) -> list[str]:
    """Recursively walk PUG View JSON to extract string values."""
    if depth > max_depth:
        return []
    results: list[str] = []
    if isinstance(node, dict):
        # Collect direct string information
        if "String" in node:
            val = node["String"]
            if isinstance(val, str) and len(val.strip()) > constants.ZERO_INT:
                results.append(val.strip())
        if "StringWithMarkup" in node:
            for item in node["StringWithMarkup"]:
                s = item.get("String", "")
                if isinstance(s, str) and s.strip():
                    results.append(s.strip())
        # Recurse into sections and information
        for key in ("Section", "Information", "Value"):
            if key in node:
                child = node[key]
                if isinstance(child, list):
                    for item in child:
                        results.extend(_extract_strings_recursive(item, depth + 1, max_depth))
                elif isinstance(child, dict):
                    results.extend(_extract_strings_recursive(child, depth + 1, max_depth))
    elif isinstance(node, list):
        for item in node:
            results.extend(_extract_strings_recursive(item, depth + 1, max_depth))
    return results


def _parse_ghs_data(data: dict[str, Any], toxicity: ToxicityData) -> None:
    """Parse GHS classification data from PUG View response."""
    sections = data.get("Record", {}).get("Section", [])
    for section in sections:
        heading = section.get("TOCHeading", "")
        if "GHS" in heading:
            sub_sections = section.get("Section", [])
            for sub in sub_sections:
                sub_heading = sub.get("TOCHeading", "")
                strings = _extract_strings_recursive(sub, max_depth=constants.MAX_RECURSION_DEPTH_UI)
                if "Signal" in sub_heading:
                    if strings:
                        toxicity.signal_word = strings[constants.ZERO_INT]
                elif "Hazard Statements" in sub_heading or "H-" in sub_heading:
                    toxicity.hazard_statements.extend(strings[:constants.PUBCHEM_GHS_LIMIT])
                elif "Pictogram" in sub_heading or "Classification" in sub_heading:
                    toxicity.ghs_classifications.extend(strings[:constants.PUBCHEM_GHS_LIMIT])


def _parse_ld50_data(data: dict[str, Any], toxicity: ToxicityData) -> None:
    """Parse LD50 values from PUG View toxicity response."""
    strings = _extract_strings_recursive(data, max_depth=constants.MAX_RECURSION_DEPTH_TOX)
    for s in strings:
        s_lower = s.lower()
        if "ld50" in s_lower or "lc50" in s_lower or "lethal" in s_lower:
            toxicity.ld50_values.append(s)
            if len(toxicity.ld50_values) >= constants.PUBCHEM_LD50_LIMIT:
                break


def _parse_safety_data(data: dict[str, Any], safety: SafetyInfo) -> None:
    """Parse safety and hazard sections from PUG View response."""
    sections = data.get("Record", {}).get("Section", [])
    for section in sections:
        sub_sections = section.get("Section", [])
        for sub in sub_sections:
            heading = sub.get("TOCHeading", "").lower()
            strings = _extract_strings_recursive(sub, max_depth=constants.MAX_RECURSION_DEPTH_UI)
            # Keep only a reasonable number of items
            limited = strings[:constants.PUBCHEM_SAFETY_LIMIT]
            if "first aid" in heading:
                safety.first_aid.extend(limited)
            elif "handling" in heading or "storage" in heading:
                safety.handling_storage.extend(limited)
            elif "personal protection" in heading or "exposure" in heading:
                safety.personal_protection.extend(limited)
            elif "fire" in heading:
                safety.fire_fighting.extend(limited)


def _parse_experimental_properties(data: dict[str, Any], props: PhysicalProperties) -> None:
    """Parse experimental physical properties from PUG View response."""
    sections = data.get("Record", {}).get("Section", [])
    for section in sections:
        sub_sections = section.get("Section", [])
        for sub in sub_sections:
            heading = sub.get("TOCHeading", "").lower()
            strings = _extract_strings_recursive(sub, max_depth=constants.MAX_RECURSION_DEPTH_UI)
            # Keep only a reasonable number of items
            limited = strings[:constants.PUBCHEM_EXPERIMENTAL_LIMIT]
            if "boiling point" in heading:
                props.boiling_point.extend(limited)
            elif "flash point" in heading:
                props.flash_point.extend(limited)
            elif "melting point" in heading:
                props.melting_point.extend(limited)
            elif "density" in heading:
                props.density.extend(limited)
            elif "solubility" in heading:
                props.solubility.extend(limited)
            elif "autoignition" in heading or "auto-ignition" in heading:
                props.autoignition_temperature.extend(limited)
            elif "explosive" in heading or "flammability" in heading or "flammable" in heading:
                props.flammability_limits.extend(limited)
