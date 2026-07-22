"""Chemical reaction and incompatibility checking tool.

Uses PubChem data and basic GHS/chemical class rules to flag
potentially dangerous mixtures of reagents within a single step.
This is a 'sandbox' tool that helps the Toxicologist identify
reactive hazards before they happen.
"""

import logging
import re
from typing import Any



logger = logging.getLogger(__name__)


def _classify_hazard(reagent_name: str, pubchem_compound: Any, physics_config: dict[str, Any] | None = None) -> str:
    """Classify a reagent into a broad hazard category based on name and properties."""
    if not physics_config:
        from chemconsensus.tools.physics_manager import physics_manager
        physics_config = physics_manager.config
        if not physics_config:
            logger.critical("Critical Audit Failure: physics_config must be provided to _classify_hazard. 'Absolute Zero' violation.")
            physics_config = {}
    
    r_lower = reagent_name.lower().strip()

    # Collect synonyms from PubChem
    max_syns = int(physics_config.get("noise_simulation_parameters", {}).get("max_synonyms_to_check", 20))
    synonyms = []
    if getattr(pubchem_compound, "synonyms", None):
        synonyms = [s.lower() for s in pubchem_compound.synonyms[:max_syns]]
    all_names = [r_lower] + synonyms

    # Check against curated rules using full-phrase matching
    hazard_rules = (physics_config or {}).get("hazard_rules", [])
    for category, keywords in hazard_rules:
        for kw in keywords:
            for name in all_names:
                # Type safe conversion to string for search
                name_str = str(name)
                # Exact match or the keyword appears as a distinct phrase
                if name_str == kw or kw in name_str.split(";"):
                    return category
                # Check if keyword is a complete word/phrase within the name
                idx = name_str.find(kw)
                if idx != -1:
                    # Verify word boundaries using the string representation
                    before_ok = (idx == 0) or (not name_str[idx - 1].isalnum())
                    end_idx = idx + len(kw)
                    after_ok = (end_idx >= len(name_str)) or (not name_str[end_idx].isalnum())
                    if before_ok and after_ok:
                        return category

    # Fallback: use XLogP to detect organic compounds
    cls_cfg = physics_config.get("classification_thresholds", {})
    xlogp_thresh = cls_cfg.get("xlogp_organic_fallback")
    if xlogp_thresh is None:
        logger.critical("Critical Audit Failure: 'xlogp_organic_fallback' missing from physics_config. Using safety-pessimistic default (0.7).")
        xlogp_thresh = 0.7
    
    xlogp = getattr(pubchem_compound, "xlogp", None)
    if xlogp is not None:
        if xlogp < 0.0:
            return "Polar Organic"
        if xlogp > xlogp_thresh:
            # Make sure it's not water
            if not any("water" in n for n in all_names):
                return "Organic"
    
    return "Unknown"


def check_incompatibilities(
    reagents: list[str],
    cache: Any = None,
    physics_config: dict[str, Any] | None = None,
    *,
    allow_external_lookup: bool = True,
) -> list[str]:
    """Check a list of reagents for dangerous incompatibilities."""
    if not physics_config:
        from chemconsensus.tools.physics_manager import physics_manager
        physics_config = physics_manager.config
        if not physics_config:
            logger.critical("Critical Audit Failure: physics_config must be provided to check_incompatibilities. 'Absolute Zero' violation.")
            physics_config = {}

    logger.info(f"Checking incompatibilities for mixture: {reagents}")

    hazard_classes: dict[str, str] = {}

    from chemconsensus.tools.reagent_cache import clean_reagent_name
    from chemconsensus.tools.pubchem import get_compound_by_name

    for r in reagents:
        search_name = clean_reagent_name(r)
        try:
            if not allow_external_lookup:
                h_class = _classify_hazard(search_name, None, physics_config)
            elif cache:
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
            logger.warning(f"Error classifying '{r}': {exc}")
            hazard_classes[r] = "Unknown"

    issues: list[str] = []
    classes_present = set(hazard_classes.values())

    # ── Rule 1: Acid + Base = Exotherm ──
    if "Acid" in classes_present and "Base" in classes_present:
        acid_names = [r for r, c in hazard_classes.items() if c == "Acid"]
        base_names = [r for r, c in hazard_classes.items() if c == "Base"]
        
        cls_cfg = physics_config.get("classification_thresholds", {})
        low_conc_m = cls_cfg.get("low_concentration_m")
        if low_conc_m is None:
            logger.critical("Critical Audit Failure: 'low_concentration_m' missing from physics_config. Using safety-pessimistic default (0.1).")
            low_conc_m = 0.1
        LOW_CONC_KEYWORDS = cls_cfg.get("low_concentration_keywords", ["dilute", "dil."])
        
        is_low_conc = any(any(kw in r.lower() for kw in LOW_CONC_KEYWORDS) for r in acid_names + base_names)
        for r in acid_names + base_names:
            m_match = re.search(r"(\d+\.?\d*)\s*m", r.lower())
            if m_match and float(m_match.group(1)) <= low_conc_m:
                is_low_conc = True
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


def check_cross_step_hazards(
    steps: list[dict],
    cache: Any = None,
    physics_config: dict[str, Any] | None = None,
    *,
    allow_external_lookup: bool = True,
) -> list[str]:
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
        step_num = step.get("step_number", "unknown")
        reagents = [f"{r.get('name', '')} ({r.get('quantity', '')})" for r in step.get("reagents", []) if r.get("name")]
        description = step.get("description", "").lower()

        is_workup = any(kw in description for kw in workup_keywords)
        if is_workup:
            accumulated_reagents.clear()

        combined = list(set(accumulated_reagents + reagents))

        if len(combined) >= 2 and len(combined) > len(reagents):
            try:
                issues = check_incompatibilities(
                    combined,
                    cache=cache,
                    physics_config=physics_config,
                    allow_external_lookup=allow_external_lookup,
                )
                for issue in issues:
                    all_issues.append(f"[Cross-Step: Step {step_num}] {issue}")
            except Exception as exc:
                logger.warning(f"Cross-step check failed at step {step_num}: {exc}")
                continue

        accumulated_reagents.extend(reagents)
        accumulated_reagents = list(set(accumulated_reagents))

    return all_issues


def estimate_reaction_energy(reagents: list[str], physics_config: dict[str, Any]) -> float:
    """Estimate the total potential energy (in Joules) released by a mixture.
    
    This is a first-order heuristic used for 'Scale-Awareness'.
    """
    total_joules = 0.0
    
    if not physics_config:
        from chemconsensus.tools.physics_manager import physics_manager
        physics_config = physics_manager.config
        if not physics_config:
            logger.critical("Critical Audit Failure: physics_config must be provided to estimate_reaction_energy. 'Absolute Zero' violation.")
            physics_config = {}

    enthalpy_cfg = physics_config.get("heuristic_enthalpies_kj_mol")
    if not enthalpy_cfg:
        logger.critical("Critical Audit Failure: 'heuristic_enthalpies_kj_mol' missing from physics_config. Using empty fallback.")
        enthalpy_cfg = {}
        
    ENTHALPY_MAP = {
        "Acid-Base": enthalpy_cfg.get("acid_base"),
        "Oxidizer-Org": enthalpy_cfg.get("oxidizer_organic"),
        "Water-Reactive": enthalpy_cfg.get("water_reactive"),
        "Grignard": enthalpy_cfg.get("grignard"),
    }
    
    # Validation against missing enthalpies
    for k, v in ENTHALPY_MAP.items():
        if v is None:
            logger.critical(f"Critical Audit Failure: Enthalpy constant '{k}' missing from physics_config. Using generic (50.0).")
            ENTHALPY_MAP[k] = 50.0
    
    energy_kws = physics_config.get("energy_estimation_keywords", {})
    reagent_props = physics_config.get("reagent_properties", {})

    def parse_quantity(reagent_str: str) -> float:
        match = re.search(r"(\d+\.?\d*)\s*(mol|mmol|g|mg|ml|l)", reagent_str.lower())
        if not match:
            fallback_moles = physics_config.get("noise_simulation_parameters", {}).get("fallback_reagent_moles", 0.5)
            logger.warning(f"Quantity detection failed for '{reagent_str}'. Defaulting to 'Critical Suspicion' ({fallback_moles} mol).")
            return float(fallback_moles)
            
        val = float(match.group(1))
        unit = match.group(2)
        if unit == "mmol": return val / 1000.0
        if unit == "mol": return val
        name_clean = reagent_str.split("(")[0].strip().lower()
        
        # Physics-Aware Lookup for MW and Density (replacing config-driven defaults)
        reagent_data = reagent_props.get(name_clean)
        fb_mw = physics_config.get("noise_simulation_parameters", {}).get("fallback_mol_weight", 50.0)
        fb_dens = physics_config.get("noise_simulation_parameters", {}).get("fallback_density", 1.0)
        
        if not reagent_data:
             logger.warning(f"Physical constant lookup failed for '{name_clean}'. Using safety-pessimistic defaults.")
             mw = float(fb_mw)
             dens = float(fb_dens)
        else:
             mw = reagent_data.get("mw", float(fb_mw))
             dens = reagent_data.get("density", float(fb_dens))
             
        if unit == "mg": return val / (mw * 1000.0)
        if unit == "g": return val / mw
        if unit == "ml": return (val * dens) / mw
        if unit == "l": return (val * 1000.0 * dens) / mw
        
        fb_moles = physics_config.get("noise_simulation_parameters", {}).get("fallback_reagent_moles", 0.5)
        return float(fb_moles)

    r_lower = " ".join(reagents).lower()
    
    # 1. Acid-Base
    has_acid = any(kw in r_lower for kw in energy_kws.get("acid", []))
    has_base = any(kw in r_lower for kw in energy_kws.get("base", []))
    if has_acid and has_base:
        all_ab = energy_kws.get("acid", []) + energy_kws.get("base", [])
        moles_list = [parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in all_ab)]
        if moles_list:
            moles = min(moles_list)
            total_joules += moles * ENTHALPY_MAP["Acid-Base"] * 1000.0

    # 2. Oxidizer-Organic
    has_ox = any(kw in r_lower for kw in energy_kws.get("oxidizer", []))
    has_org = any(kw in r_lower for kw in energy_kws.get("organic", []))
    if has_ox and has_org:
        moles = parse_quantity(reagents[0])
        total_joules += moles * ENTHALPY_MAP["Oxidizer-Org"] * 1000.0

    # 3. Water-Reactive
    if any(kw in r_lower for kw in energy_kws.get("water_reactive", [])):
        moles_sum = sum([parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in energy_kws.get("water_reactive", []))])
        total_joules += moles_sum * ENTHALPY_MAP["Water-Reactive"] * 1000.0

    return total_joules
