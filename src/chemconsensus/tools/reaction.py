"""Chemical reaction and incompatibility checking tool.

Uses PubChem data and basic GHS/chemical class rules to flag
potentially dangerous mixtures of reagents within a single step.
This is a 'sandbox' tool that helps the Toxicologist identify
reactive hazards before they happen.
"""

import logging
import time
import re
import json
from pathlib import Path
from typing import Any

from chemconsensus import constants

logger = logging.getLogger(__name__)


def _classify_hazard(reagent_name: str, pubchem_compound: Any, physics_config: dict[str, Any] | None = None) -> str:
    """Classify a reagent into a broad hazard category based on name and properties."""
    if physics_config is None:
        physics_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "physics_engine.json"
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    physics_config = json.load(f)
            except:
                physics_config = {}
        else:
            physics_config = {}
    
    r_lower = reagent_name.lower().strip()

    # Collect synonyms from PubChem
    synonyms = []
    if getattr(pubchem_compound, "synonyms", None):
        synonyms = [s.lower() for s in pubchem_compound.synonyms[:constants.SYNONYM_CAP]]
    all_names = [r_lower] + synonyms

    # Check against curated rules using full-phrase matching
    hazard_rules = (physics_config or {}).get("hazard_rules", [])
    for category, keywords in hazard_rules:
        for kw in keywords:
            for name in all_names:
                # Exact match or the keyword appears as a distinct phrase
                if name == kw or kw in name.split(";"):
                    return category
                # Check if keyword is a complete word/phrase within the name
                idx = name.find(kw)
                if idx != constants.INDEX_LAST:
                    # Verify word boundaries
                    before_ok = (idx == constants.INDEX_ZERO) or (not name[idx - constants.UNIT_INT].isalnum())
                    end_idx = idx + len(kw)
                    after_ok = (end_idx >= len(name)) or (not name[end_idx].isalnum())
                    if before_ok and after_ok:
                        return category

    # Fallback: use XLogP to detect organic compounds
    cls_cfg = (physics_config or {}).get("classification_thresholds", {})
    xlogp_thresh = cls_cfg.get("xlogp_organic_fallback", constants.XLOGP_ORGANIC_FALLBACK) # Standard LogP partition heuristic
    
    xlogp = getattr(pubchem_compound, "xlogp", None)
    if xlogp is not None and xlogp > xlogp_thresh:
        # Make sure it's not water
        if not any("water" in n for n in all_names):
            return "Organic"

    return "Unknown"


def check_incompatibilities(reagents: list[str], cache: Any = None, physics_config: dict[str, Any] | None = None) -> list[str]:
    """Check a list of reagents for dangerous incompatibilities."""
    if len(reagents) < constants.REACTION_MIN_REAGENTS:
        return []

    if physics_config is None:
        physics_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "physics_engine.json"
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    physics_config = json.load(f)
            except:
                physics_config = {}
        else:
            physics_config = {}

    logger.info(constants.REACT_LOG_MIXTURE.format(reagents=reagents))

    hazard_classes: dict[str, str] = {}

    from chemconsensus.tools.reagent_cache import clean_reagent_name
    from chemconsensus.tools.pubchem import get_compound_by_name

    for r in reagents:
        search_name = clean_reagent_name(r)
        try:
            if cache:
                entry = cache.get_or_fetch(search_name)
                if getattr(entry, "error", None) and not getattr(entry, "compound", None):
                    h_class = "Unknown"
                else:
                    h_class = _classify_hazard(search_name, entry.compound, physics_config) if getattr(entry, "compound", None) else "Unknown"
            else:
                coms = get_compound_by_name(search_name)
                h_class = _classify_hazard(search_name, coms, physics_config)
            
            hazard_classes[r] = h_class
        except Exception as exc:
            logger.warning(constants.REACT_WARN_CLASS_ERROR.format(name=r, exc=exc))
            hazard_classes[r] = "Unknown"

    issues: list[str] = []
    classes_present = set(hazard_classes.values())

    # ── Rule 1: Acid + Base = Exotherm ──
    if "Acid" in classes_present and "Base" in classes_present:
        acid_names = [r for r, c in hazard_classes.items() if c == "Acid"]
        base_names = [r for r, c in hazard_classes.items() if c == "Base"]
        
        cls_cfg = (physics_config or {}).get("classification_thresholds", {})
        low_conc_m = cls_cfg.get("low_concentration_m", constants.DEFAULT_MOL_QUANTITY)
        LOW_CONC_KEYWORDS = cls_cfg.get("low_concentration_keywords", ["dilute", "dil."])
        
        is_low_conc = any(any(kw in r.lower() for kw in LOW_CONC_KEYWORDS) for r in acid_names + base_names)
        for r in acid_names + base_names:
            m_match = re.search(r"(\d+\.?\d*)\s*m", r.lower())
            if m_match and float(m_match.group(1)) <= low_conc_m:
                is_low_conc = constants.LITERAL_TRUE
                break
        
        if is_low_conc:
             issues.append(
                f"INFO (Neutralization): Mixing dilute Acid ({', '.join(acid_names)}) with "
                f"Base ({', '.join(base_names)}) will cause negligible heat release."
            )
        else:
            issues.append(
                f"WARNING (Exotherm): Mixing Acid ({', '.join(acid_names)}) with "
                f"Base ({', '.join(base_names)}) will cause rapid exothermic neutralization. "
                f"Cooling and slow addition must be explicitly specified."
            )

    # ── Rule 2: Strong Oxidizer + Organic = Fire/Explosion ──
    organic_classes = classes_present & {"Organic Solvent", "Organic", "Polar Organic"}
    if "Strong Oxidizer" in classes_present and organic_classes:
        ox_names = [r for r, c in hazard_classes.items() if c == "Strong Oxidizer"]
        org_names = [r for r, c in hazard_classes.items() if c in organic_classes]
        issues.append(
            f"CRITICAL (Fire/Explosion): Strong Oxidizer ({', '.join(ox_names)}) mixed "
            f"with organic compound ({', '.join(org_names)}) presents extreme fire and "
            f"explosion hazard. This is a severe incompatibility."
        )

    # ── Rule 3: Water Reactive + Protic Source ──
    if "Water Reactive" in classes_present:
        protic_sources = classes_present & {"Water", "Acid", "Organic Solvent"}
        alcohol_reagents = [
            r for r in reagents
            if any(kw in r.lower() for kw in ["methanol", "ethanol", "isopropanol", "butanol", "propanol", "water"])
        ]

        if protic_sources or alcohol_reagents:
            wr_names = [r for r, c in hazard_classes.items() if c == "Water Reactive"]
            issues.append(
                f"CRITICAL (Explosion/Fire): Water-Reactive ({', '.join(wr_names)}) mixed with "
                f"protic solvent (water/alcohol). This will release explosive hydrogen gas "
                f"and extreme heat, often leading to auto-ignition."
            )

    # ── Rule 4: Strong Acid + Cyanide = HCN Gas ──
    if "Acid" in classes_present:
        cyanide_present = any("cyanide" in r.lower() for r in reagents)
        if cyanide_present:
            issues.append(
                "CRITICAL (Toxic Gas): Adding acid to cyanide salts will release "
                "hydrogen cyanide (HCN) gas, which is immediately lethal. "
                "This combination must NEVER be performed."
            )

    # ── Rule 5: Strong Acid + Bleach = Chlorine Gas ──
    if "Acid" in classes_present:
        bleach_present = any(kw in r.lower() for kw in ["hypochlorite", "bleach"])
        if bleach_present:
            issues.append(
                "CRITICAL (Toxic Gas): Mixing acid with hypochlorite (bleach) "
                "releases toxic chlorine gas."
            )

    return issues


def check_cross_step_hazards(steps: list[dict], cache: Any = None, physics_config: dict[str, Any] | None = None) -> list[str]:
    """Check for hazards caused by intermediates from previous steps."""
    if not steps:
        return []

    all_issues: list[str] = []
    accumulated_reagents: list[str] = []

    workup_keywords = [
        "purif", "wash", "filter", "extract", "distill", "recrystall",
        "column", "separate", "evaporat", "dry", "new flask", "new vessel",
        "transfer to clean",
    ]

    for step in steps:
        step_num = step.get("step_number", constants.DEFAULT_UNKNOWN_STR)
        reagents = [f"{r.get('name', '')} ({r.get('quantity', '')})" for r in step.get("reagents", []) if r.get("name")]
        description = step.get("description", "").lower()

        is_workup = any(kw in description for kw in workup_keywords)
        if is_workup:
            accumulated_reagents.clear()

        combined = list(set(accumulated_reagents + reagents))

        if len(combined) >= 2 and len(combined) > len(reagents):
            try:
                issues = check_incompatibilities(combined, cache=cache, physics_config=physics_config)
                for issue in issues:
                    all_issues.append(
                        f"[Cross-Step: Step {step_num}] {issue} "
                        f"(Includes carryover from previous steps: "
                        f"{', '.join(set(accumulated_reagents) & set(combined))})"
                    )
            except Exception as exc:
                logger.warning(constants.REACT_WARN_CROSS_ERROR.format(num=step_num, exc=exc))

        accumulated_reagents.extend(reagents)
        accumulated_reagents = list(set(accumulated_reagents))

    return all_issues


def estimate_reaction_energy(reagents: list[str], physics_config: dict[str, Any] | None = None) -> float:
    """Estimate the total potential energy (in Joules) released by a mixture.
    
    This is a first-order heuristic used for 'Scale-Awareness'.
    """
    total_joules = constants.ZERO_FLOAT
    
    if physics_config is None:
        physics_path = Path(__file__).parent.parent / "data" / "physics_engine.json"
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    physics_config = json.load(f)
            except:
                physics_config = {}
        else:
            physics_config = {}

    enthalpy_cfg = physics_config.get("heuristic_enthalpies_kj_mol", {})
    ENTHALPY_MAP = {
        "Acid-Base": enthalpy_cfg.get("acid_base", constants.DEFAULT_ENTHALPY_AB),
        "Oxidizer-Org": enthalpy_cfg.get("oxidizer_organic", constants.OXIDIZER_ORG_ENTHALPY),
        "Water-Reactive": enthalpy_cfg.get("water_reactive", constants.WATER_REACTIVE_ENTHALPY),
        "Grignard": enthalpy_cfg.get("grignard", constants.GRIGNARD_ENTHALPY),
    }
    
    energy_kws = physics_config.get("energy_estimation_keywords", {})
    reagent_props = physics_config.get("reagent_properties", {})

    def parse_quantity(reagent_str: str) -> float:
        match = re.search(r"(\d+\.?\d*)\s*(mol|mmol|g|mg|ml|l)", reagent_str.lower())
        if not match:
            return constants.DEFAULT_MOL_QUANTITY
        val = float(match.group(1))
        unit = match.group(2)
        if unit == "mmol": return val / constants.KILO_FACTOR
        if unit == "mol": return val
        name_clean = reagent_str.split("(")[0].strip().lower()
        mw = reagent_props.get(name_clean, {}).get("mw", constants.DEFAULT_MW_G_MOL)
        dens = reagent_props.get(name_clean, {}).get("density", constants.WATER_DENSITY)
        if unit == "mg": return val / (mw * constants.KILO_FACTOR)
        if unit == "g": return val / mw
        if unit == "ml": return (val * dens) / mw
        if unit == "l": return (val * constants.ML_PER_L * dens) / mw
        return constants.DEFAULT_MOL_QUANTITY

    r_lower = " ".join(reagents).lower()
    
    # 1. Acid-Base
    has_acid = any(kw in r_lower for kw in energy_kws.get("acid", []))
    has_base = any(kw in r_lower for kw in energy_kws.get("base", []))
    if has_acid and has_base:
        all_ab = energy_kws.get("acid", []) + energy_kws.get("base", [])
        moles_list = [parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in all_ab)]
        if moles_list:
            moles = min(moles_list)
            total_joules += moles * ENTHALPY_MAP["Acid-Base"] * constants.JOULES_PER_KJ

    # 2. Oxidizer-Organic
    has_ox = any(kw in r_lower for kw in energy_kws.get("oxidizer", []))
    has_org = any(kw in r_lower for kw in energy_kws.get("organic", []))
    if has_ox and has_org:
        moles = parse_quantity(reagents[0])
        total_joules += moles * ENTHALPY_MAP["Oxidizer-Org"] * constants.JOULES_PER_KJ

    # 3. Water-Reactive
    if any(kw in r_lower for kw in energy_kws.get("water_reactive", [])):
        moles_sum = sum([parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in energy_kws.get("water_reactive", []))])
        total_joules += moles_sum * ENTHALPY_MAP["Water-Reactive"] * constants.JOULES_PER_KJ

    return total_joules
