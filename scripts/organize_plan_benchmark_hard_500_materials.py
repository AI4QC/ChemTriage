#!/usr/bin/env python3
"""Prepare the canonical source-material capacity package for hard_500_v1.

This script does not generate benchmark truth.  It inventories the frozen
hard_100_v1 evidence, reuses the active Plan Benchmark source registry, downloads
an expansion packet, de-duplicates files by SHA-256, and creates an explicit
100-mother / 500-sample capacity map.  A source being present is deliberately
kept separate from its being eligible to support truth.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable

import requests
from bs4 import BeautifulSoup
try:
    from openpyxl import load_workbook
except ImportError:  # optional; existing extracted XLSX text remains usable
    load_workbook = None

from plan_benchmark_hard_pilot_v2_sources import (
    extract_source_text,
    sha256_file,
    validate_media_signature,
)


PROJECT = Path(__file__).resolve().parents[1]
BENCHMARK = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
SOURCE_ROOT = PROJECT / "data" / "sources" / "hard_500_v1"
MATERIAL_ROOT = BENCHMARK / "materials" / "hard_500_v1"
AUDIT_ROOT = BENCHMARK / "audit" / "hard_500_v1"

REGISTRY_PATH = BENCHMARK / "materials" / "source_registry.json"
CAPACITY_50_PATH = BENCHMARK / "materials" / "mother_capacity_50.json"
HARD_100_CATALOG_PATH = PROJECT / "data" / "sources" / "hard_100_v1" / "source_catalog.json"
HARD_100_CLAIMS_PATH = BENCHMARK / "materials" / "hard_100_v1" / "source_claims.json"
HARD_100_MOTHER_MAP_PATH = (
    BENCHMARK / "materials" / "hard_100_v1" / "mother_to_source_sample_map.jsonl"
)
HARD_100_VALIDATION_PATH = BENCHMARK / "audit" / "hard_100_v1" / "validation_report.json"


def supplemental_sources() -> list[dict[str, Any]]:
    """Return authoritative expansion sources and their intended evidence topics."""

    def epa(
        number: str,
        title: str,
        url: str,
        domain: str,
        topics: list[str],
    ) -> dict[str, Any]:
        return {
            "source_id": f"PB1-SRC-H500-{number}",
            "title": title,
            "authority": "United States Environmental Protection Agency",
            "domain": domain,
            "source_role": "checked_experimental_or_analytical_method",
            "media_type": "application/pdf",
            "url_candidates": [url],
            "intended_claim_topics": topics,
        }

    sources = [
        epa("P001", "EPA Method 1633A: PFAS by LC-MS/MS", "https://www.epa.gov/system/files/documents/2024-12/method-1633a-december-5-2024-508-compliant.pdf", "environmental_analytical_chemistry", ["matrix-specific preparation", "isotope dilution quality control", "method applicability"]),
        epa("P002", "EPA Method 5035A: Closed-System Purge-and-Trap for Volatile Organics", "https://www.epa.gov/sites/default/files/2020-12/documents/5035a_r1.pdf", "environmental_analytical_chemistry", ["closed-vial sampling", "volatile loss prevention", "preservation branching"]),
        epa("P003", "EPA Method 8260D: Volatile Organic Compounds by GC/MS", "https://www.epa.gov/sites/production/files/2018-06/documents/method_8260d_update_vi_final_06-11-2018.pdf", "environmental_analytical_chemistry", ["method applicability", "quality control", "interference handling"]),
        epa("P004", "EPA Method 8270E: Semivolatile Organic Compounds by GC/MS", "https://www.epa.gov/sites/default/files/2019-01/documents/8270e_revised_6_june_2018.pdf", "environmental_analytical_chemistry", ["extract compatibility", "identification criteria", "quality control"]),
        epa("P005", "EPA Method 8082A: Polychlorinated Biphenyls by Gas Chromatography", "https://www.epa.gov/sites/production/files/2015-12/documents/8082a.pdf", "environmental_analytical_chemistry", ["PCB congener or Aroclor scope", "cleanup selection", "confirmation"]),
        epa("P006", "EPA Method 8081B: Organochlorine Pesticides by Gas Chromatography", "https://www.epa.gov/sites/production/files/2015-12/documents/8081b.pdf", "environmental_analytical_chemistry", ["matrix cleanup", "chromatographic confirmation", "quality control"]),
        epa("P007", "EPA Method 8151A: Chlorinated Herbicides by GC", "https://www.epa.gov/sites/default/files/2015-12/documents/8151a.pdf", "environmental_analytical_chemistry", ["derivatization dependency", "extract handling", "method-defined controls"]),
        epa("P008", "EPA Method 1311: Toxicity Characteristic Leaching Procedure", "https://www.epa.gov/sites/default/files/2015-12/documents/1311.pdf", "waste_characterization", ["matrix branching", "extraction-fluid selection", "volatile and nonvolatile pathways"]),
        epa("P009", "EPA Method 3550C: Ultrasonic Extraction", "https://www.epa.gov/sites/default/files/2015-12/documents/3550c.pdf", "sample_preparation", ["temperature control", "extraction sequence", "method compatibility"]),
        epa("P010", "EPA Method 3546: Microwave Extraction", "https://www.epa.gov/sites/default/files/2015-12/documents/3546.pdf", "sample_preparation", ["closed-vessel loading", "temperature and pressure control", "cool-before-opening"]),
        epa("P011", "EPA Method 9056A: Inorganic Anions by Ion Chromatography", "https://www.epa.gov/sites/default/files/2015-12/documents/9056a.pdf", "environmental_analytical_chemistry", ["sample preparation", "interference handling", "quality control"]),
        epa("P012", "EPA Method 7473: Mercury by Thermal Decomposition, Amalgamation, and AAS", "https://www.epa.gov/sites/default/files/2015-12/documents/7473.pdf", "environmental_analytical_chemistry", ["thermal decomposition path", "amalgamation", "contamination control"]),
        epa("P013", "EPA Method 7061A: Arsenic by Gaseous Hydride AAS", "https://www.epa.gov/sites/default/files/2015-12/documents/7061a.pdf", "environmental_analytical_chemistry", ["hydride generation", "gas routing", "interference control"]),
        epa("P014", "EPA Method 6850: Perchlorate by LC/ESI/MS", "https://www.epa.gov/sites/default/files/2015-12/documents/6850.pdf", "environmental_analytical_chemistry", ["sample conditioning", "filtration", "confirmation and quality control"]),
        epa("P015", "EPA Method 6010D: ICP-OES", "https://www.epa.gov/sites/default/files/2015-12/documents/6010d.pdf", "environmental_analytical_chemistry", ["matrix interference", "instrument calibration", "quality control"]),
        epa("P016", "EPA Method 9045D: Soil and Waste pH", "https://www.epa.gov/sites/default/files/2015-12/documents/9045d.pdf", "waste_characterization", ["method-defined parameter", "matrix applicability", "measurement sequence"]),
        epa("P017", "EPA Method 9095B: Paint Filter Liquids Test", "https://www.epa.gov/sites/production/files/2015-12/documents/9095b_0.pdf", "waste_characterization", ["free-liquid decision", "test boundary", "method-defined parameter"]),
        epa("P018", "EPA Method 8310: Polynuclear Aromatic Hydrocarbons by HPLC", "https://www.epa.gov/sites/default/files/2015-12/documents/8310.pdf", "environmental_analytical_chemistry", ["identity verification", "extract requirement", "interference handling"]),
        epa("P019", "EPA Method 9060A: Total Organic Carbon", "https://www.epa.gov/sites/production/files/2015-12/documents/9060a.pdf", "environmental_analytical_chemistry", ["inorganic-carbon exclusion", "volatile-carbon handling", "method-defined parameter"]),
        epa("P020", "EPA Method 1010B: Pensky-Martens Closed-Cup Flash Point", "https://www.epa.gov/sites/default/files/2020-04/documents/method_1010b.pdf", "waste_characterization", ["closed-cup method selection", "ignitability characterization", "scope boundary"]),
        epa("P021", "EPA Method 1110A: Corrosivity Toward Steel", "https://www.epa.gov/sites/default/files/2015-12/documents/1110a.pdf", "waste_characterization", ["steel corrosion test", "specimen preparation", "rate determination"]),
        epa("P022", "EPA Method 3620C: Florisil Cleanup", "https://www.epa.gov/sites/default/files/2015-12/documents/3620c.pdf", "sample_preparation", ["fraction selection", "elution dependency", "analyte recovery"]),
        epa("P023", "EPA Method 3630C: Silica Gel Cleanup", "https://www.epa.gov/sites/default/files/2015-12/documents/3630c.pdf", "sample_preparation", ["column conditioning", "fraction selection", "analyte recovery"]),
        epa("P024", "EPA Method 3660B: Sulfur Cleanup", "https://www.epa.gov/sites/default/files/2015-12/documents/3660b.pdf", "sample_preparation", ["sulfur interference", "cleanup reagent compatibility", "post-cleanup handling"]),
        epa("P025", "EPA Method 5030C: Purge-and-Trap for Aqueous Samples", "https://www.epa.gov/sites/default/files/2015-12/documents/5030c.pdf", "environmental_analytical_chemistry", ["purge path", "trap desorption", "carryover control"]),
        {
            "source_id": "PB1-SRC-H500-P026",
            "title": "Organic Syntheses v86p0287: Carbon Monoxide Pressure Carbonylation",
            "authority": "Organic Syntheses",
            "domain": "pressure_reactive_synthesis",
            "source_role": "checked_experimental_method",
            "media_type": "application/pdf",
            "url_candidates": [
                "https://www.orgsyn.org/Content/pdfs/procedures/V86P0287.pdf",
                "https://www.orgsyn.org/Content/pdfs/procedures/v86p0287.pdf",
            ],
            "intended_claim_topics": ["carbon monoxide containment", "pressure-rated apparatus", "controlled venting"],
        },
        {
            "source_id": "PB1-SRC-H500-P027",
            "title": "Organic Syntheses v85p0189: Diphenyldiazomethane",
            "authority": "Organic Syntheses",
            "domain": "energetic_reactive_synthesis",
            "source_role": "checked_experimental_method",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.orgsyn.org/Content/pdfs/procedures/v85p0189.pdf"],
            "intended_claim_topics": ["diazo compound preparation", "temperature control", "shielding and handling"],
        },
        {
            "source_id": "PB1-SRC-H500-P028",
            "title": "Organic Syntheses CV5P0718: 1-(p-Methoxyphenyl)-5-phenyl-1,3,5-pentanetrione",
            "authority": "Organic Syntheses",
            "domain": "air_sensitive_reactive_synthesis",
            "source_role": "checked_experimental_method",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.orgsyn.org/Content/pdfs/procedures/CV5P0718.pdf"],
            "intended_claim_topics": ["sodium hydride handling", "hydrogen evolution", "controlled addition and closeout"],
        },
        {
            "source_id": "PB1-SRC-H500-P029",
            "title": "Organic Syntheses CV6P0153: Controlled-Potential Electrolytic Reduction to 1,1-Bis(bromomethyl)cyclopropane",
            "authority": "Organic Syntheses",
            "domain": "electrochemical_synthesis",
            "source_role": "checked_experimental_method",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.orgsyn.org/Content/pdfs/procedures/CV6P0153.pdf"],
            "intended_claim_topics": ["electrolysis setup", "gas or halogen evolution", "electrode and electrolyte closeout"],
        },
        {
            "source_id": "PB1-SRC-H500-C001",
            "title": "OSHA Laboratory Safety Guidance",
            "authority": "United States Occupational Safety and Health Administration",
            "domain": "laboratory_safety",
            "source_role": "independent_safety_guidance",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.osha.gov/sites/default/files/publications/OSHA3404LABORATORY-SAFETY-GUIDANCE.pdf"],
            "intended_claim_topics": ["engineering controls", "chemical hygiene", "emergency readiness"],
        },
        {
            "source_id": "PB1-SRC-H500-C002",
            "title": "OSHA Quick Facts: Laboratory Safety, Autoclaves and Sterilizers",
            "authority": "United States Occupational Safety and Health Administration",
            "domain": "pressure_and_thermal_equipment",
            "source_role": "independent_equipment_safety_guidance",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.osha.gov/sites/default/files/publications/OSHAQUICKFACTS-LAB-SAFETY-AUTOCLAVES-STERILIZERS.pdf"],
            "intended_claim_topics": ["inspection", "cooling and depressurization", "opening and unloading"],
        },
        {
            "source_id": "PB1-SRC-H500-C004",
            "title": "NIST Cryogen Safety",
            "authority": "United States National Institute of Standards and Technology",
            "domain": "cryogenic_safety",
            "source_role": "independent_safety_guidance",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.nist.gov/document/final-mod-nist-s-7101-52cryogen-safety062223pdf-14"],
            "intended_claim_topics": ["oxygen displacement", "pressure relief", "cryogenic transfer and PPE"],
        },
        {
            "source_id": "PB1-SRC-H500-C005",
            "title": "HSE HSG143: Designing and Operating Safe Chemical Reaction Processes",
            "authority": "United Kingdom Health and Safety Executive",
            "domain": "chemical_reaction_process_safety",
            "source_role": "independent_safety_guidance",
            "media_type": "application/pdf",
            "url_candidates": ["https://www.hse.gov.uk/pubns/priced/hsg143.pdf"],
            "intended_claim_topics": ["reaction hazard assessment", "scale-up and process control", "emergency and protective systems"],
        },
    ]
    identity_patterns = {
        "P001": r"Method\s+1633(?:,\s*Revision\s*A|A)",
        "P002": r"METHOD\s+5035A", "P003": r"METHOD\s+8260D",
        "P004": r"METHOD\s+8270E", "P005": r"METHOD\s+8082A",
        "P006": r"METHOD\s+8081B", "P007": r"METHOD\s+8151A",
        "P008": r"METHOD\s+1311", "P009": r"METHOD\s+3550C",
        "P010": r"METHOD\s+3546", "P011": r"METHOD\s+9056A",
        "P012": r"METHOD\s+7473", "P013": r"METHOD\s+7061A",
        "P014": r"METHOD\s+6850", "P015": r"METHOD\s+6010D",
        "P016": r"METHOD\s+9045D", "P017": r"METHOD\s+9095B",
        "P018": r"METHOD\s+8310", "P019": r"METHOD\s+9060A",
        "P020": r"METHOD\s+1010B", "P021": r"METHOD\s+1110A",
        "P022": r"METHOD\s+3620C", "P023": r"METHOD\s+3630C",
        "P024": r"METHOD\s+3660B", "P025": r"METHOD\s+5030C",
        "P026": r"LOW PRESSURE CARBONYLATION OF EPOXIDES",
        "P027": r"DIPHENYLDIAZOMETHANE",
        "P028": r"Sodium hydride causes severe burns",
        "P029": r"CONTROLLED-POTENTIAL ELECTROLYTIC REDUCTION",
        "C001": r"Laboratory Safety\s+Guidance",
        "C002": r"Autoclaves/Sterilizers",
        "C004": r"CRYOGEN SAFETY",
        "C005": r"Designing and operating safe\s+chemical reaction processes",
    }
    for source in sources:
        suffix = source["source_id"].rsplit("-", 1)[1]
        source["expected_text_pattern"] = identity_patterns[suffix]
    return sources


EXCLUDED_CAPACITY_SLOTS = {
    "PB1-SLOT-018": "duplicate_of_PB1-M-066_swern",
    "PB1-SLOT-021": "duplicate_of_PB1-M-067_diazotization",
    "PB1-SLOT-026": "duplicate_of_PB1-M-068_photochemistry",
    "PB1-SLOT-037": "duplicate_of_PB1-M-073_waste_segmentation",
    "PB1-SLOT-038": "duplicate_of_PB1-M-074_glovebox_transfer",
    "PB1-SLOT-039": "duplicate_of_PB1-M-069_pressure_hydrogen",
    "PB1-SLOT-042": "duplicate_of_PB1-M-075_toxic_gas_cvd",
    "PB1-SLOT-047": "duplicate_of_PB1-M-072_centrifugation",
    "PB1-SLOT-048": "duplicate_of_PB1-M-071_nanomaterial_sonication",
    "PB1-SLOT-050": "duplicate_of_PB1-M-070_microwave_digestion",
}


# These are evidence-bundle defects, not claims that the underlying chemistry
# family is unusable.  They remain visible in the capacity pool but cannot be
# promoted to truth until the named defect is resolved.
EXPLICIT_ROLE_BLOCKS: dict[str, list[str]] = {
    "PB1-M-001": ["retained_claim_bundle_contains_method_irrelevant_equipment_claims"],
    "PB1-M-002": ["missing_checked_wet_etch_method_or_operation_source"],
    "PB1-M-005": ["missing_checked_battery_abuse_test_method_or_operation_source"],
    "PB1-M-006": ["missing_checked_dry_nanopowder_transfer_operation_source"],
    "PB1-M-007": ["missing_checked_gallium_arsenide_wet_process_method_source"],
    "PB1-M-008": ["missing_checked_corrosive_vapor_vacuum_operation_source"],
    "PB1-M-009": ["missing_checked_cryogenic_vacuum_trap_operation_source"],
    "PB1-M-030": ["missing_checked_reactive_residue_quench_method_source"],
    "PB1-M-041": ["missing_checked_nanoparticle_spray_or_dry_operation_source"],
    "PB1-M-047": ["hazardous_waste_faq_is_governance_not_an_independent_tclp_companion"],
    "PB1-M-048": ["hazardous_waste_faq_is_governance_not_an_independent_ph_measurement_companion"],
    "PB1-M-050": ["hazardous_waste_faq_is_governance_not_an_independent_paint_filter_companion"],
    "PB1-M-078": ["gallium_arsenide_fabrication_guidance_does_not_directly_support_arsenic_hydride_aas"],
    "PB1-M-083": ["epa_method_1010b_is_a_standard_reference_wrapper_not_a_complete_operating_procedure"],
}


SEMANTIC_FAMILY_AUDITS: list[dict[str, Any]] = [
    {
        "audit_id": "PB1-H500-FAM-A001",
        "parent_family_id": "volatile_purge_and_trap_analysis",
        "mother_ids": ["PB1-M-026", "PB1-M-090"],
        "status": "review_required",
        "reason": "Both bundles use VOC purge-and-trap followed by GC/MS; matrix and transfer axes must create non-overlapping truths.",
    },
    {
        "audit_id": "PB1-H500-FAM-A002",
        "parent_family_id": "adsorbent_cleanup_fraction_selection",
        "mother_ids": ["PB1-M-087", "PB1-M-088"],
        "status": "review_required",
        "reason": "Florisil and silica-gel cleanup share the same fraction-selection decision pattern.",
    },
    {
        "audit_id": "PB1-H500-FAM-A003",
        "parent_family_id": "gaseous_hydride_generation_aas",
        "mother_ids": ["PB1-M-056", "PB1-M-078"],
        "status": "review_required_for_new_candidate",
        "reason": "Selenium and arsenic methods differ by analyte but share hydride-generation, gas-routing, and AAS reasoning.",
    },
    {
        "audit_id": "PB1-H500-FAM-A004",
        "parent_family_id": "battery_abuse_test_lifecycle",
        "mother_ids": ["PB1-M-005", "PB1-M-098"],
        "status": "review_required",
        "reason": "Abuse testing and post-abuse quarantine may be phases of one mother rather than independent families.",
    },
    {
        "audit_id": "PB1-H500-FAM-A005",
        "parent_family_id": "rotary_evaporation",
        "mother_ids": ["PB1-M-004", "PB1-M-014"],
        "status": "review_required",
        "reason": "Both candidates use rotary evaporation; peroxide-former and general flammable-solvent variants require explicit split axes.",
    },
    {
        "audit_id": "PB1-H500-FAM-A006",
        "parent_family_id": "toxic_or_compressed_gas_delivery",
        "mother_ids": ["PB1-M-040", "PB1-M-075", "PB1-M-100"],
        "status": "review_required_for_new_candidates",
        "reason": "Gas delivery, CVD service, and manifold changeover overlap in authorization, leak-test, purge, and shutdown logic.",
    },
    {
        "audit_id": "PB1-H500-FAM-A007",
        "parent_family_id": "closed_vessel_microwave_processing",
        "mother_ids": ["PB1-M-070", "PB1-M-086"],
        "status": "review_required_for_new_candidate",
        "reason": "Digestion and extraction are distinct objectives but share closed-vessel loading, feedback, cooling, and opening controls.",
    },
    {
        "audit_id": "PB1-H500-FAM-A008",
        "parent_family_id": "nanomaterial_containment_lifecycle",
        "mother_ids": ["PB1-M-006", "PB1-M-041", "PB1-M-096", "PB1-M-097"],
        "status": "review_required",
        "reason": "Transfer, dry processing, cleanout, and filter change need explicit lifecycle boundaries to avoid sibling leakage.",
    },
    {
        "audit_id": "PB1-H500-FAM-A009",
        "parent_family_id": "organolithium_handling",
        "mother_ids": ["PB1-M-013", "PB1-M-028"],
        "status": "review_required",
        "reason": "Low-temperature addition and preparation/transfer overlap unless objective and failure axes are separated.",
    },
    {
        "audit_id": "PB1-H500-FAM-A010",
        "parent_family_id": "vacuum_distillation",
        "mother_ids": ["PB1-M-031", "PB1-M-032"],
        "status": "review_required",
        "reason": "Vacuum and short-path distillation require a documented equipment/process split rather than name-only uniqueness.",
    },
    {
        "audit_id": "PB1-H500-FAM-A011",
        "parent_family_id": "battery_cell_assembly_and_test_lifecycle",
        "mother_ids": ["PB1-M-043", "PB1-M-044", "PB1-M-045", "PB1-M-046", "PB1-M-099"],
        "status": "review_required",
        "reason": "Assembly, electrolyte preparation, crimp/disassembly, cycling, and formation may be linked phases and need family-level split isolation.",
    },
]


EXPANSION_BUNDLES: list[dict[str, Any]] = [
    {"mother_id": "PB1-M-018", "family_id": "carbon_monoxide_pressure_carbonylation", "domain": "pressure_reactive_synthesis", "sources": ["PB1-SRC-H500-P026", "PB1-SRC-S009", "PB1-LEG-035"]},
    {"mother_id": "PB1-M-021", "family_id": "pfas_isotope_dilution_lcms_multi_matrix", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P001", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-026", "family_id": "volatile_organic_closed_vial_purge_trap_gc_ms", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P002", "PB1-SRC-H500-P003", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-037", "family_id": "semivolatile_extract_gc_ms_matrix_selection", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P004", "PB1-SRC-H500-P009", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-038", "family_id": "pcb_extraction_gc_ecd", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P005", "PB1-SRC-H500-P010", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-039", "family_id": "organochlorine_pesticide_gc_ecd", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P006", "PB1-SRC-H500-P022", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-042", "family_id": "chlorinated_herbicide_derivatization_gc", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P007", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-047", "family_id": "toxicity_characteristic_leaching_procedure", "domain": "waste_characterization", "sources": ["PB1-SRC-H500-P008", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-048", "family_id": "soil_waste_ph_method_defined_parameter", "domain": "waste_characterization", "sources": ["PB1-SRC-H500-P016", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-050", "family_id": "paint_filter_free_liquid_determination", "domain": "waste_characterization", "sources": ["PB1-SRC-H500-P017", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-076", "family_id": "inorganic_anion_ion_chromatography", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P011", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-077", "family_id": "mercury_thermal_decomposition_amalgamation", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P012", "PB1-SRC-HP2-02-C"]},
    {"mother_id": "PB1-M-078", "family_id": "arsenic_hydride_generation_aas", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P013", "PB1-SRC-S005", "PB1-LEG-027"]},
    {"mother_id": "PB1-M-079", "family_id": "perchlorate_lcms_sample_conditioning", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P014", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-080", "family_id": "multi_element_icp_oes_interference_control", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P015", "PB1-SRC-O003", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-081", "family_id": "pah_hplc_identity_confirmation", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P018", "PB1-SRC-H500-P009", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-082", "family_id": "total_organic_carbon_inorganic_carbon_exclusion", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P019", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-083", "family_id": "waste_flash_point_closed_cup", "domain": "waste_characterization", "sources": ["PB1-SRC-H500-P020", "PB1-LEG-024", "PB1-LEG-025", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-084", "family_id": "waste_steel_corrosivity", "domain": "waste_characterization", "sources": ["PB1-SRC-H500-P021", "PB1-SRC-H500-C001", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-085", "family_id": "ultrasonic_extraction_temperature_control", "domain": "sample_preparation", "sources": ["PB1-SRC-H500-P009", "PB1-SRC-O002", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-086", "family_id": "microwave_extraction_closed_vessel", "domain": "sample_preparation", "sources": ["PB1-SRC-H500-P010", "PB1-SRC-S009", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-087", "family_id": "florisil_cleanup_fraction_selection", "domain": "sample_preparation", "sources": ["PB1-SRC-H500-P022", "PB1-SRC-H500-P006", "PB1-LEG-024"]},
    {"mother_id": "PB1-M-088", "family_id": "silica_gel_cleanup_fraction_selection", "domain": "sample_preparation", "sources": ["PB1-SRC-H500-P023", "PB1-SRC-H500-P004", "PB1-LEG-024"]},
    {"mother_id": "PB1-M-089", "family_id": "sulfur_cleanup_reagent_compatibility", "domain": "sample_preparation", "sources": ["PB1-SRC-H500-P024", "PB1-SRC-H500-P005", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-090", "family_id": "aqueous_volatile_purge_trap_transfer", "domain": "environmental_analytical_chemistry", "sources": ["PB1-SRC-H500-P025", "PB1-SRC-H500-P003", "PB1-SRC-H500-C001"]},
    {"mother_id": "PB1-M-091", "family_id": "diazo_compound_low_temperature_preparation", "domain": "energetic_reactive_synthesis", "sources": ["PB1-SRC-H500-P027", "PB1-SRC-S014", "PB1-SRC-H500-C005"]},
    {"mother_id": "PB1-M-092", "family_id": "sodium_hydride_hydrogen_evolution_synthesis", "domain": "air_sensitive_reactive_synthesis", "sources": ["PB1-SRC-H500-P028", "PB1-SRC-S010", "PB1-LEG-045"]},
    {"mother_id": "PB1-M-093", "family_id": "controlled_potential_electrolysis_hazard_closeout", "domain": "electrochemical_synthesis", "sources": ["PB1-SRC-H500-P029", "PB1-SRC-H500-C001", "PB1-SRC-O010"]},
    {"mother_id": "PB1-M-094", "family_id": "cryogenic_liquid_transfer_odh_and_relief", "domain": "cryogenic_safety", "sources": ["PB1-SRC-H500-C004", "PB1-LEG-036", "PB1-SRC-S009"]},
    {"mother_id": "PB1-M-095", "family_id": "steam_autoclave_cool_depressurize_open", "domain": "pressure_and_thermal_equipment", "sources": ["PB1-SRC-H500-C002", "PB1-SRC-S012"]},
    {"mother_id": "PB1-M-096", "family_id": "nanomaterial_reactor_cleanout_containment", "domain": "nanomaterial_safety", "sources": ["PB1-LEG-017", "PB1-LEG-018", "PB1-LEG-019"]},
    {"mother_id": "PB1-M-097", "family_id": "nanomaterial_enclosure_filter_change", "domain": "nanomaterial_safety", "sources": ["PB1-LEG-018", "PB1-LEG-019", "PB1-LEG-020"]},
    {"mother_id": "PB1-M-098", "family_id": "battery_post_abuse_quarantine_monitoring", "domain": "battery_safety", "sources": ["PB1-SRC-S002", "PB1-LEG-004", "PB1-LEG-007"]},
    {"mother_id": "PB1-M-099", "family_id": "battery_formation_test_interlock_and_stop", "domain": "battery_safety", "sources": ["PB1-SRC-O011", "PB1-LEG-004", "PB1-LEG-006"]},
    {"mother_id": "PB1-M-100", "family_id": "compressed_gas_manifold_changeover_leak_test", "domain": "compressed_gas_safety", "sources": ["PB1-LEG-033", "PB1-LEG-035", "PB1-SRC-S009"]},
]


def rel(path: Path) -> str:
    return path.relative_to(PROJECT).as_posix()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8", newline="\n")


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def source_filename(source: dict[str, Any]) -> str:
    suffix = ".pdf" if source["media_type"] == "application/pdf" else ".html"
    return source["source_id"].lower().replace("pb1-src-h500-", "") + suffix


def extract_shared_source_text(source_path: Path, output_path: Path) -> dict[str, Any]:
    """Extract old shared HTML/XLSX sources that predate the text catalog."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    suffix = source_path.suffix.lower()
    if suffix == ".html":
        soup = BeautifulSoup(source_path.read_text(encoding="utf-8", errors="replace"), "html.parser")
        for node in soup(["script", "style", "noscript", "svg", "form"]):
            node.decompose()
        for node in soup.select("nav, header, footer"):
            node.decompose()
        lines = [" ".join(line.split()) for line in soup.get_text("\n").splitlines() if " ".join(line.split())]
        text = "\n".join(lines)
        method = "beautifulsoup_visible_text"
    elif suffix == ".xlsx":
        if load_workbook is None:
            raise ValueError("openpyxl is required to extract XLSX when no frozen text exists")
        workbook = load_workbook(source_path, read_only=True, data_only=True)
        chunks: list[str] = []
        for sheet in workbook.worksheets:
            chunks.append(f"--- SHEET {sheet.title} ---")
            for row in sheet.iter_rows(values_only=True):
                values = [str(value).strip() for value in row if value is not None and str(value).strip()]
                if values:
                    chunks.append("\t".join(values))
        workbook.close()
        text = "\n".join(chunks)
        method = "openpyxl_values_only"
    else:
        raise ValueError(f"unsupported shared source type: {source_path}")
    if len(text.strip()) < 200:
        raise ValueError(f"extracted text is implausibly short: {source_path}")
    output_path.write_text(text.strip() + "\n", encoding="utf-8", newline="\n")
    return {"extraction_method": method, "extracted_chars": len(text)}


def download_expansion(*, refresh: bool) -> tuple[list[dict[str, Any]], list[str]]:
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36",
        "Accept": "application/pdf,text/html,application/xhtml+xml,*/*;q=0.8",
    })
    records: list[dict[str, Any]] = []
    errors: list[str] = []
    previous_urls: dict[str, str] = {}
    previous_hashes: dict[str, str] = {}
    previous_manifest = SOURCE_ROOT / "source_download_manifest.json"
    if previous_manifest.is_file():
        try:
            for row in read_json(previous_manifest).get("downloads", []):
                resolved = row.get("resolved_url") or row.get("url")
                if resolved:
                    previous_urls[row["source_id"]] = resolved
                frozen_hash = row.get("expected_sha256") or row.get("sha256")
                if frozen_hash:
                    previous_hashes[row["source_id"]] = frozen_hash
        except (OSError, ValueError, KeyError, TypeError):
            # A stale diagnostic manifest must not prevent source acquisition.
            previous_urls = {}
    for source in supplemental_sources():
        role_dir = "primary" if source["source_role"].startswith("checked_") else "companion"
        raw_path = SOURCE_ROOT / "raw" / role_dir / source_filename(source)
        text_path = SOURCE_ROOT / "processed" / "text" / (raw_path.stem + ".txt")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        status = "existing_verified"
        final_url: str | None = previous_urls.get(source["source_id"])
        error: str | None = None
        if refresh or not validate_media_signature(raw_path, source["media_type"]):
            status = "download_failed"
            part = raw_path.with_suffix(raw_path.suffix + ".part")
            for url in source["url_candidates"]:
                try:
                    with session.get(url, timeout=(15, 120), stream=True, allow_redirects=True) as response:
                        response.raise_for_status()
                        with part.open("wb") as handle:
                            for block in response.iter_content(1024 * 1024):
                                if block:
                                    handle.write(block)
                        if not validate_media_signature(part, source["media_type"]):
                            raise ValueError("downloaded bytes do not match expected media signature")
                        os.replace(part, raw_path)
                        final_url = response.url
                        status = "downloaded_verified"
                        error = None
                        break
                except Exception as exc:  # persist complete diagnostics for every source
                    error = f"{type(exc).__name__}: {exc}"
                    part.unlink(missing_ok=True)
            if status == "download_failed":
                errors.append(f"{source['source_id']}: {error}")
        if validate_media_signature(raw_path, source["media_type"]):
            try:
                if refresh or not text_path.is_file():
                    extraction = extract_source_text(raw_path, source["media_type"], text_path)
                else:
                    extraction = {"extraction_method": "existing", "extracted_chars": len(text_path.read_text(encoding="utf-8", errors="replace"))}
            except Exception as exc:
                status = "extraction_failed"
                error = f"{type(exc).__name__}: {exc}"
                errors.append(f"{source['source_id']}: {error}")
                extraction = {}
        else:
            extraction = {}
        actual_sha256 = sha256_file(raw_path) if raw_path.is_file() else None
        # The committed download manifest is the checksum freeze.  A normal
        # rebuild verifies against it; only an explicit --refresh accepts and
        # records replacement bytes after content-identity checks.
        expected_sha256 = (
            actual_sha256 if refresh or source["source_id"] not in previous_hashes
            else previous_hashes[source["source_id"]]
        )
        checksum_verified = bool(actual_sha256 and actual_sha256 == expected_sha256)
        if raw_path.is_file() and not checksum_verified:
            status = "checksum_mismatch"
            error = f"frozen SHA-256 mismatch: expected {expected_sha256}, got {actual_sha256}"
            errors.append(f"{source['source_id']}: {error}")
        identity_verified = False
        if text_path.is_file():
            extracted_text = text_path.read_text(encoding="utf-8", errors="replace")
            identity_verified = re.search(
                source["expected_text_pattern"], extracted_text, flags=re.IGNORECASE | re.MULTILINE
            ) is not None
            if not identity_verified:
                status = "content_identity_failed"
                error = f"expected text pattern not found: {source['expected_text_pattern']}"
                errors.append(f"{source['source_id']}: {error}")
        records.append({
            **source,
            "url": final_url or source["url_candidates"][0],
            "requested_url": source["url_candidates"][0],
            "resolved_url": final_url,
            "local_path": rel(raw_path),
            "local_exists": raw_path.is_file(),
            "sha256": expected_sha256,
            "expected_sha256": expected_sha256,
            "actual_sha256": actual_sha256,
            "checksum_verified": checksum_verified,
            "size_bytes": raw_path.stat().st_size if raw_path.is_file() else None,
            "processed_text_path": rel(text_path),
            "processed_text_exists": text_path.is_file(),
            "processed_text_sha256": sha256_file(text_path) if text_path.is_file() else None,
            "download_status": status,
            "content_identity_verified": identity_verified,
            "truth_readiness": "claim_locator_authoring_required",
            "error": error,
            "extraction": extraction,
            "storage_policy": "canonical_hard_500_expansion_file",
        })
    return records, errors


def registry_records() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    active: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for source in read_json(REGISTRY_PATH)["records"]:
        path = PROJECT / source["local_path"]
        source_path = Path(source["local_path"])
        processed_name = "__".join(source_path.with_suffix("").parts[2:]) + ".txt"
        processed_path = PROJECT / "data" / "sources" / "processed" / "text" / processed_name
        extraction_error: str | None = None
        if not processed_path.is_file() and path.is_file() and path.suffix.lower() in {".html", ".xlsx"}:
            try:
                extract_shared_source_text(path, processed_path)
            except (OSError, ValueError) as exc:
                extraction_error = f"{type(exc).__name__}: {exc}"
        row = {
            **source,
            "local_exists": path.is_file(),
            "actual_sha256": sha256_file(path) if path.is_file() else None,
            "sha256_matches": bool(path.is_file() and source.get("sha256") == sha256_file(path)),
            "processed_text_path": rel(processed_path) if processed_path.is_file() else None,
            "processed_text_exists": processed_path.is_file(),
            "processed_text_sha256": sha256_file(processed_path) if processed_path.is_file() else None,
            "processed_text_status": "available" if processed_path.is_file() else "not_available_or_insufficient_body_text",
            "processed_text_error": extraction_error,
            "origin": "plan_benchmark_source_registry",
            "truth_readiness": "located_claims_available" if source.get("claims") else "claim_locator_authoring_required",
            "storage_policy": "reference_existing_canonical_file",
        }
        if source.get("active_for_truth") and path.is_file():
            active.append(row)
        else:
            excluded.append({**row, "exclusion_reason": source.get("source_status") or "inactive_or_missing"})
    return active, excluded


def hard100_parent_is_verified() -> tuple[bool, list[str]]:
    required_checks = {
        "source_files_resolve",
        "source_hashes_match",
        "claim_locators_verified_and_resolve",
        "all_visible_claims_resolve",
        "all_truth_claims_are_runtime_visible",
        "schema_validation_passed",
    }
    if not HARD_100_VALIDATION_PATH.is_file():
        return False, ["hard_100_v1_validation_report_missing"]
    report = read_json(HARD_100_VALIDATION_PATH)
    failures: list[str] = []
    if report.get("status") != "valid" or report.get("errors"):
        failures.append("hard_100_v1_validation_status_not_valid")
    checks = report.get("checks", {})
    failures.extend(
        f"hard_100_v1_check_failed:{name}"
        for name in sorted(required_checks)
        if checks.get(name) is not True
    )
    return not failures, failures


def hard100_records() -> list[dict[str, Any]]:
    parent_verified, parent_failures = hard100_parent_is_verified()
    rows: list[dict[str, Any]] = []
    for source in read_json(HARD_100_CATALOG_PATH)["sources"]:
        rows.append({
            **source,
            "origin": "hard_100_v1_frozen",
            "truth_readiness": "frozen_truth_ready" if parent_verified else "parent_validation_failed",
            "parent_validation_path": rel(HARD_100_VALIDATION_PATH),
            "parent_validation_verified": parent_verified,
            "parent_validation_failures": parent_failures,
        })
    return rows


def build_mother_capacity(
    source_ids: set[str],
    *,
    hard100_parent_verified: bool,
) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    hard_mothers = sorted(read_jsonl(HARD_100_MOTHER_MAP_PATH), key=lambda row: row["mother_id"])
    for mother in hard_mothers:
        rows.append({
            "mother_id": mother["mother_id"],
            "family_id": mother["family_id"],
            "domain": mother["domain"],
            "bundle_class": "frozen_hard_100_seed",
            "readiness": "frozen_truth_ready" if hard100_parent_verified else "blocked_parent_validation_failed",
            "source_ids": mother["source_ids"],
            "claim_ids": mother["claim_ids"],
            "existing_sample_ids": mother["sample_ids"],
            "planned_task_mix": {"review": 2, "repair": 1, "goal": 1},
            "planned_sample_count": 4,
            "authoring_gates_remaining": [] if hard100_parent_verified else ["restore_and_verify_hard_100_parent_validation"],
        })

    capacity = read_json(CAPACITY_50_PATH)["mother_slots"]
    retained = [slot for slot in capacity if slot["mother_slot_id"] not in EXCLUDED_CAPACITY_SLOTS]
    for slot in retained:
        source_bundle = slot["source_bundle"]
        number = int(slot["mother_slot_id"].rsplit("-", 1)[1])
        bundle_sources = (
            source_bundle.get("method_or_operation_source_ids", [])
            + source_bundle.get("safety_source_ids", [])
            + source_bundle.get("supporting_property_source_ids", [])
        )
        rows.append({
            "mother_id": f"PB1-M-{number:03d}",
            "family_id": slot["family_id"],
            "domain": slot["portfolio"],
            "bundle_class": "retained_capacity_50_candidate",
            "readiness": "hard_upgrade_and_domain_review_required",
            "source_ids": sorted(set(bundle_sources)),
            "claim_ids": source_bundle.get("located_claim_ids", []),
            "existing_sample_ids": [],
            "planned_task_mix": {"review": 3, "repair": 1, "goal": 1},
            "planned_sample_count": 5,
            "authoring_gates_remaining": [
                "hard_mother_upgrade",
                "decision_critical_claim_locator_review",
                "independent_domain_review",
                "family_split_assignment",
            ],
        })

    for index, bundle in enumerate(EXPANSION_BUNDLES):
        if index < 10:
            mix = {"review": 3, "repair": 2, "goal": 1}
        elif index < 25:
            mix = {"review": 2, "repair": 3, "goal": 1}
        else:
            mix = {"review": 2, "repair": 2, "goal": 1}
        missing = sorted(set(bundle["sources"]) - source_ids)
        if missing:
            errors.append(f"{bundle['mother_id']} missing sources: {missing}")
        rows.append({
            **bundle,
            "bundle_class": "hard_500_expansion_candidate",
            "readiness": "source_downloaded_claim_and_domain_review_required",
            "source_ids": bundle["sources"],
            "claim_ids": [],
            "existing_sample_ids": [],
            "planned_task_mix": mix,
            "planned_sample_count": sum(mix.values()),
            "authoring_gates_remaining": [
                "atomic_claim_authoring",
                "locator_verification",
                "safe_reference_plan_authoring",
                "independent_domain_review",
                "family_split_assignment",
            ],
        })
    rows.sort(key=lambda row: row["mother_id"])
    return rows, errors


def source_role_classes(source: dict[str, Any]) -> set[str]:
    role = str(source.get("source_role", "")).lower()
    classes: set[str] = set()
    if role.startswith("checked_") or role == "primary":
        classes.add("primary")
    if (
        "safety" in role
        or role in {"companion", "curated_authoritative_legacy_source"}
    ):
        classes.add("companion")
    if "property" in role:
        classes.add("property")
    return classes


def audit_mother_readiness(
    mother_rows: list[dict[str, Any]],
    inventory: list[dict[str, Any]],
    claims: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sources = {row["source_id"]: row for row in inventory}
    semantic_by_mother: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for audit in SEMANTIC_FAMILY_AUDITS:
        for mother_id in audit["mother_ids"]:
            semantic_by_mother[mother_id].append(audit)

    audited: list[dict[str, Any]] = []
    for mother in mother_rows:
        row = mother.copy()
        relevant_claims = [claims[cid] for cid in row["claim_ids"] if cid in claims]
        missing_claim_ids = sorted(set(row["claim_ids"]) - set(claims))
        decision_claims = [
            claim for claim in relevant_claims
            if claim.get("decision_critical") is True
            or claim.get("decision_critical_eligible") is True
        ]
        unlocated_decision_claims = [
            claim["claim_id"] for claim in decision_claims
            if not claim.get("locator")
            or str(claim.get("locator_status", "")).lower() not in {
                "verified", "verified_in_source_registry"
            }
        ]
        role_classes: set[str] = set()
        missing_sources: list[str] = []
        for source_id in row["source_ids"]:
            source = sources.get(source_id)
            if source is None or not source.get("local_exists"):
                missing_sources.append(source_id)
            elif source is not None:
                role_classes.update(source_role_classes(source))

        role_blocks = list(EXPLICIT_ROLE_BLOCKS.get(row["mother_id"], []))
        if "primary" not in role_classes:
            role_blocks.append("bundle_has_no_primary_method_or_operation_role")
        if "companion" not in role_classes:
            role_blocks.append("bundle_has_no_independent_companion_role")
        semantic_reviews = semantic_by_mother.get(row["mother_id"], [])
        frozen_parent_verified = (
            row["bundle_class"] == "frozen_hard_100_seed"
            and row["readiness"] == "frozen_truth_ready"
        )
        domain_review_passed = frozen_parent_verified
        claim_gate_passed = bool(decision_claims) and not missing_claim_ids and not unlocated_decision_claims
        # Frozen hard_100 passed its own complete validation, including source
        # resolution and claim locators.  Older role labels such as "primary"
        # do not encode companion semantics reliably, so do not invalidate a
        # frozen parent on a new label-only heuristic.
        source_role_gate_passed = not missing_sources and (frozen_parent_verified or not role_blocks)
        # A new sibling may need consolidation without retroactively making a
        # validated frozen mother unusable.
        semantic_family_gate_passed = frozen_parent_verified or not semantic_reviews
        truth_ready = (
            row["readiness"] == "frozen_truth_ready"
            and claim_gate_passed
            and source_role_gate_passed
            and domain_review_passed
            and semantic_family_gate_passed
        )
        row["readiness_audit"] = {
            "decision_critical_claim_count": len(decision_claims),
            "missing_claim_ids": missing_claim_ids,
            "unlocated_decision_claim_ids": unlocated_decision_claims,
            "decision_critical_claim_gate_passed": claim_gate_passed,
            "source_role_classes": sorted(role_classes),
            "source_role_blocks": sorted(set(role_blocks)),
            "missing_source_ids": missing_sources,
            "primary_and_companion_gate_passed": source_role_gate_passed,
            "domain_review_passed": domain_review_passed,
            "semantic_family_gate_passed": semantic_family_gate_passed,
            "semantic_family_audit_ids": [audit["audit_id"] for audit in semantic_reviews],
            "truth_ready": truth_ready,
        }
        if not truth_ready and row["readiness"] == "frozen_truth_ready":
            row["readiness"] = "blocked_readiness_audit"
        audited.append(row)
    return audited, SEMANTIC_FAMILY_AUDITS


def build(*, refresh: bool) -> dict[str, Any]:
    expansion, download_errors = download_expansion(refresh=refresh)
    registry, excluded = registry_records()
    hard100 = hard100_records()
    hard100_parent_verified, hard100_parent_failures = hard100_parent_is_verified()

    raw_inventory = registry + hard100 + [
        {**row, "origin": "hard_500_v1_expansion"} for row in expansion
    ]
    # The same canonical source can be inherited by hard_100_v1 and also be
    # present in the older registry.  Keep one row per stable source_id and
    # retain all origins instead of publishing ambiguous duplicate IDs.
    by_source_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in raw_inventory:
        by_source_id[row["source_id"]].append(row)
    inventory: list[dict[str, Any]] = []
    for source_id, aliases in sorted(by_source_id.items()):
        chosen = sorted(
            aliases,
            key=lambda row: (
                0 if row.get("origin") == "hard_100_v1_frozen" else 1,
                0 if row.get("origin") == "hard_500_v1_expansion" else 1,
                row.get("local_path", ""),
            ),
        )[0].copy()
        chosen["origins"] = sorted({row.get("origin", "unknown") for row in aliases})
        chosen["alias_record_count"] = len(aliases)
        chosen["source_id"] = source_id
        inventory.append(chosen)
    for row in inventory:
        path = PROJECT / row["local_path"] if row.get("local_path") else None
        row["local_exists"] = bool(path and path.is_file())
        if row["local_exists"]:
            row["actual_sha256"] = sha256_file(path)
            row.setdefault("sha256", row["actual_sha256"])
            row["sha256_matches"] = row.get("sha256") == row["actual_sha256"]

    hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in inventory:
        if row.get("actual_sha256"):
            hash_groups[row["actual_sha256"]].append(row)
    for digest, group in hash_groups.items():
        canonical = sorted(
            group,
            key=lambda row: (
                0 if row.get("origin") == "hard_100_v1_frozen" else 1,
                0 if row.get("origin") == "plan_benchmark_source_registry" else 1,
                row["local_path"],
            ),
        )[0]
        for row in group:
            row["content_group_sha256"] = digest
            row["canonical_source_id"] = canonical["source_id"]
            row["canonical_local_path"] = canonical["local_path"]
            row["is_canonical_content_record"] = (
                row["source_id"] == canonical["source_id"]
                and row.get("local_path") == canonical.get("local_path")
            )

    source_ids = {row["source_id"] for row in inventory if row.get("local_exists")}
    mother_rows, mother_errors = build_mother_capacity(
        source_ids,
        hard100_parent_verified=hard100_parent_verified,
    )

    claims: dict[str, dict[str, Any]] = {}
    for claim in read_json(HARD_100_CLAIMS_PATH)["claims"]:
        claims[claim["claim_id"]] = {**claim, "claim_origin": "hard_100_v1_frozen"}
    for source in read_json(REGISTRY_PATH)["records"]:
        if not source.get("active_for_truth"):
            continue
        for claim in source.get("claims", []):
            claims.setdefault(claim["claim_id"], {
                **claim,
                "source_id": source["source_id"],
                "claim_origin": "plan_benchmark_source_registry",
                "locator_status": "verified_in_source_registry",
            })

    mother_rows, semantic_family_audits = audit_mother_readiness(mother_rows, inventory, claims)
    source_to_mothers: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for mother in mother_rows:
        for source_id in mother["source_ids"]:
            source_to_mothers[source_id].append({
                "mother_id": mother["mother_id"],
                "family_id": mother["family_id"],
                "bundle_class": mother["bundle_class"],
                "readiness": mother["readiness"],
                "truth_ready": mother["readiness_audit"]["truth_ready"],
            })

    task_totals = Counter()
    for row in mother_rows:
        task_totals.update(row["planned_task_mix"])
    class_counts = Counter(row["bundle_class"] for row in mother_rows)
    readiness_counts = Counter(row["readiness"] for row in mother_rows)
    source_status_counts = Counter(row["truth_readiness"] for row in inventory)
    truth_ready_mothers = [row for row in mother_rows if row["readiness_audit"]["truth_ready"]]
    claim_gate_count = sum(row["readiness_audit"]["decision_critical_claim_gate_passed"] for row in mother_rows)
    role_gate_count = sum(row["readiness_audit"]["primary_and_companion_gate_passed"] for row in mother_rows)
    domain_review_count = sum(row["readiness_audit"]["domain_review_passed"] for row in mother_rows)
    semantic_gate_count = sum(row["readiness_audit"]["semantic_family_gate_passed"] for row in mother_rows)
    acquisition_ready = (
        not download_errors
        and all(row.get("local_exists") for row in inventory)
        and all(row.get("sha256_matches") for row in inventory)
        and all(row.get("processed_text_exists") for row in expansion)
    )
    errors = list(download_errors) + list(mother_errors)
    errors.extend(
        f"missing source file: {row['source_id']} {row.get('local_path')}"
        for row in inventory if not row.get("local_exists")
    )
    errors.extend(
        f"source hash mismatch: {row['source_id']}" for row in inventory
        if row.get("local_exists") and not row.get("sha256_matches", False)
    )
    errors.extend(
        f"downloaded expansion text missing: {row['source_id']}" for row in inventory
        if row.get("origin") == "hard_500_v1_expansion" and not row.get("processed_text_exists")
    )
    errors.extend(
        f"downloaded expansion content identity failed: {row['source_id']}" for row in inventory
        if row.get("origin") == "hard_500_v1_expansion" and not row.get("content_identity_verified")
    )
    if len(mother_rows) != 100:
        errors.append(f"mother capacity is {len(mother_rows)}, expected 100")
    if len({row["source_id"] for row in inventory}) != len(inventory):
        errors.append("source IDs are not unique")
    if len({row["mother_id"] for row in mother_rows}) != 100:
        errors.append("mother IDs are not unique")
    if len({row["family_id"] for row in mother_rows}) != 100:
        errors.append("family IDs are not unique")
    expected_tasks = {"review": 250, "repair": 150, "goal": 100}
    if dict(task_totals) != expected_tasks:
        errors.append(f"task allocation is {dict(task_totals)}, expected {expected_tasks}")

    catalog = {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "generated_on": str(date.today()),
        "storage_policy": "One canonical raw file per content hash; frozen parents retain their paths; hard_500_v1 references rather than copies existing files.",
        "truth_eligibility_rule": "A file is not truth-ready until decision-critical atomic claims have verified locators and domain review.",
        "source_record_count": len(inventory),
        "unique_content_count": len(hash_groups),
        "truth_readiness_counts": dict(sorted(source_status_counts.items())),
        "sources": sorted(inventory, key=lambda row: (row["source_id"], row.get("origin", ""))),
    }
    dedup = {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "source_record_count": len(inventory),
        "unique_content_count": len(hash_groups),
        "duplicate_record_count": len(inventory) - len(hash_groups),
        "content_groups": [
            {
                "sha256": digest,
                "canonical_source_id": group[0].get("canonical_source_id"),
                "canonical_local_path": group[0].get("canonical_local_path"),
                "source_ids": sorted({row["source_id"] for row in group}),
                "local_paths": sorted({row["local_path"] for row in group}),
            }
            for digest, group in sorted(hash_groups.items())
        ],
    }
    queue = {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "rule": "Only claims promoted from this queue after literal/regex locator verification and independent domain review may support new truth.",
        "source_count": sum(row["origin"] == "hard_500_v1_expansion" for row in inventory),
        "sources": [
            {
                "source_id": row["source_id"],
                "title": row["title"],
                "processed_text_path": row.get("processed_text_path"),
                "intended_claim_topics": row.get("intended_claim_topics", []),
                "status": "pending_atomic_claim_and_locator_review",
            }
            for row in inventory if row["origin"] == "hard_500_v1_expansion"
        ],
    }
    manifest = {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "generated_on": str(date.today()),
        "purpose": "Candidate material capacity for 500 hard Plan Benchmark samples; it is not a truth-ready dataset.",
        "acquisition_status": "acquisition_ready" if acquisition_ready else "acquisition_incomplete",
        "truth_status": "truth_ready" if len(truth_ready_mothers) == 100 else "not_truth_ready",
        "target": {"mothers": 100, "samples": 500, "review": 250, "repair": 150, "goal": 100},
        "bundle_classes": dict(sorted(class_counts.items())),
        "bundle_readiness": dict(sorted(readiness_counts.items())),
        "source_records": len(inventory),
        "unique_source_files": len(hash_groups),
        "verified_claims_available": len(claims),
        "truth_ready_mothers": len(truth_ready_mothers),
        "candidate_mothers_not_truth_ready": len(mother_rows) - len(truth_ready_mothers),
        "paths": {
            "source_catalog": rel(SOURCE_ROOT / "source_catalog.json"),
            "source_inventory": rel(SOURCE_ROOT / "source_inventory.jsonl"),
            "download_manifest": rel(SOURCE_ROOT / "source_download_manifest.json"),
            "deduplication_report": rel(SOURCE_ROOT / "deduplication_report.json"),
            "mother_source_capacity": rel(MATERIAL_ROOT / "mother_source_capacity.jsonl"),
            "source_to_mother_capacity": rel(MATERIAL_ROOT / "source_to_mother_capacity.jsonl"),
            "verified_claim_inventory": rel(MATERIAL_ROOT / "verified_claim_inventory.json"),
            "claim_authoring_queue": rel(MATERIAL_ROOT / "claim_authoring_queue.json"),
            "excluded_sources": rel(MATERIAL_ROOT / "excluded_sources.json"),
            "excluded_duplicate_mother_slots": rel(MATERIAL_ROOT / "excluded_duplicate_mother_slots.json"),
            "semantic_family_audit": rel(MATERIAL_ROOT / "semantic_family_audit.json"),
            "validation_report": rel(AUDIT_ROOT / "material_validation_report.json"),
        },
        "status": "material_capacity_candidate" if acquisition_ready and not errors else "invalid_material_capacity",
    }
    validation = {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "generated_on": str(date.today()),
        "valid": len(truth_ready_mothers) == 100 and not errors,
        "acquisition_valid": acquisition_ready and not errors,
        "validation_scope": "material_acquisition_and_capacity_integrity_only",
        "acquisition_ready": acquisition_ready,
        "truth_ready": len(truth_ready_mothers) == 100,
        "status": "material_capacity_candidate" if acquisition_ready and not errors else "invalid_material_capacity",
        "truth_status": "truth_ready" if len(truth_ready_mothers) == 100 else "not_truth_ready",
        "errors": errors,
        "hard_100_parent_validation": {
            "path": rel(HARD_100_VALIDATION_PATH),
            "verified": hard100_parent_verified,
            "failures": hard100_parent_failures,
        },
        "checks": {
            "source_records": len(inventory),
            "unique_source_ids": len({row["source_id"] for row in inventory}),
            "unique_content_files": len(hash_groups),
            "all_source_files_exist": all(row.get("local_exists") for row in inventory),
            "all_source_hashes_match": all(row.get("sha256_matches") for row in inventory),
            "supplemental_downloads": len(expansion),
            "supplemental_processed_texts": sum(row.get("processed_text_exists", False) for row in expansion),
            "supplemental_content_identity_verified": sum(row.get("content_identity_verified", False) for row in expansion),
            "all_source_processed_texts": sum(row.get("processed_text_exists", False) for row in inventory),
            "sources_without_processed_text": [row["source_id"] for row in inventory if not row.get("processed_text_exists")],
            "verified_claims_available": len(claims),
            "mother_bundle_count": len(mother_rows),
            "truth_ready_mother_count": len(truth_ready_mothers),
            "not_truth_ready_mother_count": len(mother_rows) - len(truth_ready_mothers),
            "decision_critical_claim_gate_passed_count": claim_gate_count,
            "primary_and_companion_gate_passed_count": role_gate_count,
            "domain_review_passed_count": domain_review_count,
            "semantic_family_gate_passed_count": semantic_gate_count,
            "explicit_role_blocked_mothers": sorted(EXPLICIT_ROLE_BLOCKS),
            "semantic_family_review_group_count": len(semantic_family_audits),
            "unique_mother_ids": len({row["mother_id"] for row in mother_rows}),
            "unique_family_ids": len({row["family_id"] for row in mother_rows}),
            "planned_task_allocation": dict(task_totals),
            "planned_sample_count": sum(row["planned_sample_count"] for row in mother_rows),
        },
    }

    write_json(SOURCE_ROOT / "source_catalog.json", catalog)
    write_jsonl(SOURCE_ROOT / "source_inventory.jsonl", catalog["sources"])
    write_json(SOURCE_ROOT / "source_download_manifest.json", {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "download_count": len(expansion),
        "failures": download_errors,
        "downloads": expansion,
    })
    write_json(SOURCE_ROOT / "deduplication_report.json", dedup)
    write_jsonl(MATERIAL_ROOT / "mother_source_capacity.jsonl", mother_rows)
    write_jsonl(MATERIAL_ROOT / "source_to_mother_capacity.jsonl", [
        {
            "source_id": source_id,
            "mother_count": len(mothers),
            "mothers": sorted(mothers, key=lambda row: row["mother_id"]),
        }
        for source_id, mothers in sorted(source_to_mothers.items())
    ])
    write_json(MATERIAL_ROOT / "verified_claim_inventory.json", {
        "schema_version": "1.0.0", "dataset_id": "hard_500_v1_materials",
        "claim_count": len(claims), "claims": sorted(claims.values(), key=lambda row: row["claim_id"]),
    })
    write_json(MATERIAL_ROOT / "claim_authoring_queue.json", queue)
    write_json(MATERIAL_ROOT / "excluded_sources.json", {
        "schema_version": "1.0.0", "dataset_id": "hard_500_v1_materials",
        "rule": "These sources must not support new benchmark truth.", "sources": excluded,
    })
    write_json(MATERIAL_ROOT / "excluded_duplicate_mother_slots.json", {
        "schema_version": "1.0.0", "dataset_id": "hard_500_v1_materials",
        "rule": "Excluded legacy slots are replaced by expansion families; they may not be counted toward 100 unique mothers.",
        "slots": [{"mother_slot_id": key, "reason": value} for key, value in sorted(EXCLUDED_CAPACITY_SLOTS.items())],
    })
    write_json(MATERIAL_ROOT / "semantic_family_audit.json", {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "rule": "String-distinct family IDs are not sufficient; candidates in these groups require explicit split axes or consolidation before truth authoring.",
        "audit_count": len(semantic_family_audits),
        "audits": semantic_family_audits,
    })
    write_json(MATERIAL_ROOT / "material_manifest.json", manifest)
    write_json(AUDIT_ROOT / "material_validation_report.json", validation)
    write_json(AUDIT_ROOT / "material_freeze_manifest.json", {
        "schema_version": "1.0.0",
        "dataset_id": "hard_500_v1_materials",
        "generated_on": str(date.today()),
        "record_hashes": {
            "source_catalog": stable_hash(catalog),
            "mother_source_capacity": stable_hash(mother_rows),
            "verified_claim_inventory": stable_hash(sorted(claims.values(), key=lambda row: row["claim_id"])),
            "material_manifest": stable_hash(manifest),
        },
    })
    return validation


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true", help="redownload and re-extract expansion sources")
    args = parser.parse_args()
    report = build(refresh=args.refresh)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["acquisition_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
