"""Chemical reaction and incompatibility checking tool.

Uses PubChem data and basic GHS/chemical class rules to flag
potentially dangerous mixtures of reagents within a single step.
This is a 'sandbox' tool that helps the Toxicologist identify
reactive hazards before they happen.
"""

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)


# ── Hazard classification keywords ──────────────────────────────
# Each tuple is (category, keywords). Order matters — first match wins.
# Keywords use WORD-BOUNDARY matching (see _matches_any).
_HAZARD_RULES: list[tuple[str, list[str]]] = [
    ("Acid", [
        "sulfuric acid", "hydrochloric acid", "nitric acid", "phosphoric acid",
        "acetic acid", "trifluoroacetic acid", "hydrofluoric acid",
        "hydrobromic acid", "perchloric acid", "formic acid",
        "hydrogen chloride", "hydrogen bromide", "hydrogen fluoride",
        "p-toluenesulfonic", "tosic",
    ]),
    ("Base", [
        "sodium hydroxide", "potassium hydroxide", "lithium hydroxide",
        "calcium hydroxide", "barium hydroxide", "ammonium hydroxide",
        "ammonia", "triethylamine", "diisopropylethylamine", "pyridine",
        "n-butyllithium", "t-butyllithium", "sec-butyllithium",
        "lithium diisopropylamide", "lda", "sodium hydride",
    ]),
    ("Strong Oxidizer", [
        "potassium permanganate", "sodium permanganate",
        "hydrogen peroxide", "potassium peroxide", "sodium peroxide",
        "potassium nitrate", "sodium nitrate", "ammonium nitrate",
        "potassium chlorate", "sodium chlorate",
        "potassium perchlorate", "sodium perchlorate",
        "potassium chromate", "potassium dichromate",
        "chromium trioxide", "osmium tetroxide",
        "m-cpba", "meta-chloroperoxybenzoic",
        "potassium persulfate", "sodium persulfate",
        "ceric ammonium nitrate",
    ]),
    ("Water Reactive", [
        "sodium metal", "potassium metal", "lithium metal", "cesium metal",
        "lithium aluminum hydride", "lithium aluminium hydride", "lialh4",
        "sodium borohydride", "nabh4",
        "calcium hydride", "potassium hydride",
        "grignard", "magnesium turnings",
        "butyllithium", "dibal-h", "diisobutylaluminium hydride",
    ]),
    ("Organic Solvent", [
        "diethyl ether", "tetrahydrofuran", "thf", "1,4-dioxane", "dioxane",
        "hexane", "hexanes", "pentane", "heptane", "petroleum ether",
        "toluene", "benzene", "xylene",
        "methanol", "ethanol", "isopropanol", "1-butanol", "2-propanol",
        "acetone", "methyl ethyl ketone", "mek",
        "ethyl acetate", "dichloromethane", "dcm", "chloroform",
        "dimethylformamide", "dmf", "dimethyl sulfoxide", "dmso",
        "acetonitrile", "1-methyl-2-pyrrolidinone", "nmp",
    ]),
    ("Polar Organic", [
        "ethylene glycol", "glycerol", "propylene glycol",
        "polyethylene glycol", "peg",
        "diethylene glycol", "triethylene glycol",
        "acetic anhydride", "propionic anhydride",
    ]),
    ("Water", [
        "water", "deionized water", "distilled water", "aqueous", "brine",
    ]),
]


def _classify_hazard(reagent_name: str, pubchem_compound: Any, physics_config: dict[str, Any] | None = None) -> str:
    """Classify a reagent into a broad hazard category based on name and properties.
    
    Uses exact phrase matching (not substring) against a curated keyword list,
    falling back to PubChem XLogP for uncategorized compounds.
    """
    r_lower = reagent_name.lower().strip()

    # Collect synonyms from PubChem
    synonyms = []
    if getattr(pubchem_compound, "synonyms", None):
        synonyms = [s.lower() for s in pubchem_compound.synonyms[:20]]
    all_names = [r_lower] + synonyms

    # Check against curated rules using full-phrase matching
    for category, keywords in _HAZARD_RULES:
        for kw in keywords:
            for name in all_names:
                # Exact match or the keyword appears as a distinct phrase
                if name == kw or kw in name.split(";"):
                    return category
                # Check if keyword is a complete word/phrase within the name
                # e.g., "ethylene glycol" in "ethylene glycol solution"
                idx = name.find(kw)
                if idx != -1:
                    # Verify word boundaries
                    before_ok = (idx == 0) or (not name[idx - 1].isalnum())
                    end_idx = idx + len(kw)
                    after_ok = (end_idx >= len(name)) or (not name[end_idx].isalnum())
                    if before_ok and after_ok:
                        return category

    # Fallback: use XLogP to detect organic compounds
    cls_cfg = physics_config.get("classification_thresholds", {}) if physics_config else {}
    xlogp_thresh = cls_cfg.get("xlogp_organic_fallback", -2.5)
    
    xlogp = getattr(pubchem_compound, "xlogp", None)
    if xlogp is not None and xlogp > xlogp_thresh:
        # Make sure it's not water
        if not any("water" in n for n in all_names):
            return "Organic"

    return "Unknown"


def check_incompatibilities(reagents: list[str], cache: Any = None, physics_config: dict[str, Any] | None = None) -> list[str]:
    """Check a list of reagents for dangerous incompatibilities.

    Args:
        reagents: A list of reagent names present in the same reaction step.
        cache: Optional ReagentCache to avoid duplicate networking.

    Returns:
        A list of warning strings describing potential incompatibilities.
    """
    if len(reagents) < 2:
        return []

    logger.info("Checking incompatibilities for mixture: %s", reagents)

    hazard_classes: dict[str, str] = {}

    from chemconsensus.tools.reagent_cache import clean_reagent_name
    from chemconsensus.tools.pubchem import get_compound_by_name

    for r in reagents:
        search_name = clean_reagent_name(r)
        logger.info("Classifying hazard for: %s (search: %s)", r, search_name)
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
            
            if h_class == "Unknown":
                logger.warning("Could not classify PubChem data for '%s'", search_name)
            else:
                logger.info("Classified '%s' as: %s", r, h_class)
            hazard_classes[r] = h_class
        except Exception as exc:
            logger.warning("Error classifying '%s': %s", r, exc)
            hazard_classes[r] = "Unknown"

    issues: list[str] = []
    classes_present = set(hazard_classes.values())

    # ── Rule 1: Acid + Base = Exotherm ──
    if "Acid" in classes_present and "Base" in classes_present:
        acid_names = [r for r, c in hazard_classes.items() if c == "Acid"]
        base_names = [r for r, c in hazard_classes.items() if c == "Base"]
        
        # Concentration check: if ANY acidic/basic reagents are low concentration (<= 0.1M)
        # or marked as 'dilute', we demote this from WARNING to INFO.
        cls_cfg = physics_config.get("classification_thresholds", {}) if physics_config else {}
        low_conc_m = cls_cfg.get("low_concentration_m", 0.1)
        LOW_CONC_KEYWORDS = ["dilute", "dil."]
        
        is_low_conc = any(any(kw in r.lower() for kw in LOW_CONC_KEYWORDS) for r in acid_names + base_names)
        # Also try to parse actual molarity if present in string (e.g. "0.05 M HCl")
        import re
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
        # Organic solvents that are protic (alcohols)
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
        bleach_present = any(kw in r.lower() for r in reagents for kw in ["hypochlorite", "bleach"])
        if bleach_present:
            issues.append(
                "CRITICAL (Toxic Gas): Mixing acid with hypochlorite (bleach) "
                "releases toxic chlorine gas."
            )

    return issues


def check_cross_step_hazards(steps: list[dict], cache: Any = None, physics_config: dict[str, Any] | None = None) -> list[str]:
    """Check for hazards caused by intermediates from previous steps.

    Accumulates reagents across sequential synthesis steps under the assumption
    that earlier products/reagents may still be present in the reaction vessel
    unless an explicit workup/purification operation is described in the step.

    Args:
        steps: List of dictionaries representing synthesis steps. Each dict must
            contain a 'step_number' (int), 'reagents' (list of dicts with 'name'),
            and a 'description' (str) detailing the procedure.
        cache: Optional ReagentCache to avoid duplicate network calls.

    Returns:
        A list of warning strings describing potential incompatibilities caused
        by mixing new reagents with carried-over residues from previous steps.
    """
    if not steps:
        return []

    all_issues: list[str] = []
    accumulated_reagents: list[str] = []

    # Keywords indicating the vessel is cleaned between steps
    workup_keywords = [
        "purif", "wash", "filter", "extract", "distill", "recrystall",
        "column", "separate", "evaporat", "dry", "new flask", "new vessel",
        "transfer to clean",
    ]

    for step in steps:
        step_num = step.get("step_number", "?")
        reagents = [f"{r.get('name', '')} ({r.get('quantity', '')})" for r in step.get("reagents", []) if r.get("name")]
        description = step.get("description", "").lower()

        # Check if this step involves workup (clears accumulated reagents)
        is_workup = any(kw in description for kw in workup_keywords)
        if is_workup:
            accumulated_reagents.clear()

        # Combine accumulated reagents with current step's reagents
        combined = list(set(accumulated_reagents + reagents))

        if len(combined) >= 2 and len(combined) > len(reagents):
            # There are carryover reagents — check for cross-step hazards
            try:
                issues = check_incompatibilities(combined, cache=cache, physics_config=physics_config)
                for issue in issues:
                    all_issues.append(
                        f"[Cross-Step: Step {step_num}] {issue} "
                        f"(Includes carryover from previous steps: "
                        f"{', '.join(set(accumulated_reagents) & set(combined))})"
                    )
            except Exception as exc:
                logger.warning("Cross-step check failed at step %s: %s", step_num, exc)

        # Add current reagents to accumulator
        accumulated_reagents.extend(reagents)
        # De-duplicate
        accumulated_reagents = list(set(accumulated_reagents))

    return all_issues


def estimate_reaction_energy(reagents: list[str], physics_config: dict[str, Any] | None = None) -> float:
    """Estimate the total potential energy (in Joules) released by a mixture.
    
    This is a first-order heuristic used for 'Scale-Awareness'. It parses 
    quantities (e.g., '10 g', '0.5 mol') and applies enthalpy estimates 
    based on the hazard classes detected.

    Args:
        reagents: List of reagents with quantities (e.g., 'Diethyl ether (100 ml)').
        physics_config: Optional physics engine configuration.

    Returns:
        Estimated Joules (float).
    """
    import re
    import json
    from pathlib import Path

    total_joules = 0.0
    
    # Load config if not provided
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

    # Heuristic Enthalpies (kJ/mol) from config
    enthalpy_cfg = physics_config.get("heuristic_enthalpies_kj_mol", {})
    ENTHALPY_MAP = {
        "Acid-Base": enthalpy_cfg.get("acid_base", 55.0),
        "Oxidizer-Org": enthalpy_cfg.get("oxidizer_organic", 500.0),
        "Water-Reactive": enthalpy_cfg.get("water_reactive", 150.0),
        "Grignard": enthalpy_cfg.get("grignard", 100.0),
    }
    
    reagent_props = physics_config.get("reagent_properties", {})

    # Helper to parse moles or grams
    def parse_quantity(reagent_str: str) -> float:
        """Parse quantity from string, returning estimated moles."""
        match = re.search(r"(\d+\.?\d*)\s*(mol|mmol|g|mg|ml|l)", reagent_str.lower())
        if not match:
            return 0.1 # Default to 0.1 mol if unknown for safety
        
        val = float(match.group(1))
        unit = match.group(2)
        
        if unit == "mmol": return val / 1000.0
        if unit == "mol": return val
        
        # Try to find reagent specific properties for more accurate conversion
        name_clean = reagent_str.split("(")[0].strip().lower()
        mw = reagent_props.get(name_clean, {}).get("mw", 100.0) # Fallback MW=100
        dens = reagent_props.get(name_clean, {}).get("density", 1.0) # Fallback dens=1.0
        
        if unit == "mg": return val / (mw * 1000.0)
        if unit == "g": return val / mw
        if unit == "ml": return (val * dens) / mw
        if unit == "l": return (val * 1000.0 * dens) / mw
        return 0.1

    # Detect hazard types present in the list
    r_lower = " ".join(reagents).lower()
    
    # 1. Acid-Base
    has_acid = any(kw in r_lower for kw in ["acid", "hcl", "h2so4", "hno3"])
    has_base = any(kw in r_lower for kw in ["hydroxide", "naoh", "koh", "amine", "pyridine"])
    if has_acid and has_base:
        # Estimate moles of limiting reagent (simplified)
        moles_list = [parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in ["acid", "hcl", "h2so4", "hno3", "hydroxide", "naoh", "koh", "amine", "pyridine"])]
        if moles_list:
            moles = min(moles_list)
            total_joules += moles * ENTHALPY_MAP["Acid-Base"] * 1000.0

    # 2. Oxidizer-Organic
    has_ox = any(kw in r_lower for kw in ["peroxide", "permanganate", "nitrate", "chlorate", "chromate", "m-cpba"])
    has_org = any(kw in r_lower for kw in ["ether", "thf", "hexane", "toluene", "ethanol", "acetone", "ethyl acetate"])
    if has_ox and has_org:
        # For oxidizer-organic, take the oxidizer amount as limiting usually
        moles = parse_quantity(reagents[0])
        total_joules += moles * ENTHALPY_MAP["Oxidizer-Org"] * 1000.0

    # 3. Water-Reactive
    if any(kw in r_lower for kw in ["sodium metal", "lithium aluminum", "hydride", "butyllithium"]):
        moles_sum = sum([parse_quantity(r) for r in reagents if any(kw in r.lower() for kw in ["sodium metal", "lithium aluminum", "hydride", "butyllithium"])])
        total_joules += moles_sum * ENTHALPY_MAP["Water-Reactive"] * 1000.0

    return total_joules

