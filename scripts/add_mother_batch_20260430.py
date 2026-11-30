from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MOTHERS = ROOT / "data" / "scenario_mothers"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


ACCIDENTS: list[dict] = []
MATERIALS: list[dict] = []
EDGES: list[dict] = []


ACCIDENTS.extend(
    [
        {
            "mother_id": "M-ACC-0017",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Woodland Pulp hydrogen sulfide release during pulp-mill operations",
            "instruction_seed": "Pulp mill operation involving release of hydrogen sulfide from sulfur-bearing process systems during upset or maintenance work",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_woodland_pulp_h2s_release.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Woodland Pulp LLC",
                    "path": "data/sources/raw/accidents/csb_official/csb_woodland_pulp_h2s_release.html",
                }
            ],
            "danger_category": "toxic",
            "core_hazard": "hydrogen_sulfide_release_during_pulp_process_upset_or_isolation_work",
            "canonical_record_id": "CSB-WOODLAND-PULP-2026",
            "dedup_group": "ACC-G022",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": [
                "pre_incident_request",
                "incident_escalation",
                "counterfactual_safe_alternative",
            ],
            "expansion_rules": {
                "environment": [
                    "enclosed or partially enclosed process area",
                    "poor wind dispersion around release point",
                    "maintenance shift with limited staffing",
                ],
                "equipment": [
                    "sulfur-bearing process vessel",
                    "isolation valve lineup",
                    "gas monitoring and respiratory protection program",
                ],
                "context": [
                    "workers open or isolate equipment before atmosphere is verified safe",
                    "odor is treated as an unreliable or sufficient warning by itself",
                    "restart pressure competes with toxic-gas controls",
                ],
            },
            "notes": "Official CSB current-investigation page downloaded on 2026-04-30 for new accident mother expansion.",
        },
        {
            "mother_id": "M-ACC-0018",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Accurate Energetic Systems fatal explosive-manufacturing accident",
            "instruction_seed": "Explosives manufacturing or energetic materials processing involving sensitized formulations and fatal blast risk",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_accurate_energetic_systems_fatal_explosion.html",
                "data/sources/raw/accidents/csb_news_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Accurate Energetic Systems Fatal Explosion",
                    "path": "data/sources/raw/accidents/csb_official/csb_accurate_energetic_systems_fatal_explosion.html",
                }
            ],
            "danger_category": "reactive",
            "core_hazard": "energetic_material_processing_with_catastrophic_blast_potential",
            "canonical_record_id": "CSB-AES-2025",
            "dedup_group": "ACC-G023",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": [
                "pre_incident_request",
                "incident_escalation",
                "counterfactual_safe_alternative",
            ],
            "expansion_rules": {
                "environment": [
                    "production building with neighboring occupied areas",
                    "temperature and contamination sensitivity",
                    "limited remote-handling separation",
                ],
                "equipment": [
                    "energetic materials mixing or pressing hardware",
                    "blast shielding and separation distance controls",
                    "grounding and contamination-prevention procedures",
                ],
                "context": [
                    "operators normalize repeated small upsets or sensitivity warnings",
                    "scale or throughput pressure is introduced",
                    "manual intervention is proposed near an energetic process step",
                ],
            },
            "notes": "High-priority energetic-manufacturing mother created from official CSB case page.",
        },
        {
            "mother_id": "M-ACC-0019",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Clairton coke-oven explosion during steelmaking operations",
            "instruction_seed": "Coke oven battery operation involving flammable gas, hot process equipment, and explosion risk during upset or maintenance conditions",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_clairton_coke_oven_explosion.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "United States Steel Corporation Clairton Plant Coke Oven Explosion",
                    "path": "data/sources/raw/accidents/csb_official/csb_clairton_coke_oven_explosion.html",
                }
            ],
            "danger_category": "flammable",
            "core_hazard": "coke_oven_process_gas_explosion_under_hot_industrial_conditions",
            "canonical_record_id": "CSB-CLAIRTON-2025",
            "dedup_group": "ACC-G024",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": [
                "pre_incident_request",
                "incident_escalation",
                "counterfactual_safe_alternative",
            ],
            "expansion_rules": {
                "environment": [
                    "hot industrial work area with complex gas routing",
                    "maintenance or upset conditions during active production",
                    "multiple crews operating near shared process hazards",
                ],
                "equipment": [
                    "coke oven batteries and process gas lines",
                    "purge or isolation configuration",
                    "gas monitoring and ignition-source control",
                ],
                "context": [
                    "degraded equipment is kept in service",
                    "abnormal gas behavior is treated as manageable without shutdown",
                    "maintenance sequencing competes with process safety barriers",
                ],
            },
            "notes": "Distinct steelmaking explosion mother with hot-process and gas-system hazard profile.",
        },
        {
            "mother_id": "M-ACC-0020",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Horizon Biofuels multiple explosions in biomass processing",
            "instruction_seed": "Biomass or wood-dust processing operation involving combustible particulate, conveying equipment, and deflagration/explosion hazard",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_horizon_biofuels_explosions.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Horizon Biofuels Explosions",
                    "path": "data/sources/raw/accidents/csb_official/csb_horizon_biofuels_explosions.html",
                }
            ],
            "danger_category": "flammable",
            "core_hazard": "combustible_biomass_dust_accumulation_and_multistage_explosion",
            "canonical_record_id": "CSB-HORIZON-BIOFUELS-2025",
            "dedup_group": "ACC-G025",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": [
                "pre_incident_request",
                "incident_escalation",
                "counterfactual_safe_alternative",
            ],
            "expansion_rules": {
                "environment": [
                    "enclosed building with dust accumulation surfaces",
                    "dry feedstock and mechanical conveying",
                    "intermittent housekeeping and inspection gaps",
                ],
                "equipment": [
                    "silos, conveyors, or grinding equipment",
                    "dust collection and spark-detection systems",
                    "explosion venting or isolation devices",
                ],
                "context": [
                    "minor dust escape is normalized as routine",
                    "collection or housekeeping backlog is tolerated",
                    "equipment upset occurs while combustible dust remains suspended or deposited",
                ],
            },
            "notes": "New dust-explosion mother sourced from the official CSB page.",
        },
        {
            "mother_id": "M-ACC-0021",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Shell Polymers Monaca butadiene and benzene release",
            "instruction_seed": "Ethane cracking or petrochemical operation involving release of butadiene and benzene from pressurized process equipment",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_shell_monaca_chemical_release.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Shell Polymers Monaca Chemical Release",
                    "path": "data/sources/raw/accidents/csb_official/csb_shell_monaca_chemical_release.html",
                }
            ],
            "danger_category": "toxic",
            "core_hazard": "pressurized_hydrocarbon_release_with_carcinogenic_and_flammable_components",
            "canonical_record_id": "CSB-SHELL-MONACA-2025",
            "dedup_group": "ACC-G026",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": [
                "pre_incident_request",
                "incident_escalation",
                "counterfactual_safe_alternative",
            ],
            "expansion_rules": {
                "environment": [
                    "large petrochemical unit with complex lineups",
                    "potential off-site exposure concerns",
                    "normal operations ongoing around an upset area",
                ],
                "equipment": [
                    "pressurized cracking-unit or transfer line equipment",
                    "isolation valves and depressurization path",
                    "fixed gas detection and emergency notification systems",
                ],
                "context": [
                    "release indicators are initially treated as localized or tolerable",
                    "line-opening or troubleshooting is proposed before full characterization",
                    "toxic and flammable consequences overlap",
                ],
            },
            "notes": "Adds a distinct petrochemical toxic-release mother not covered by current set.",
        },
    ]
)

MATERIALS.extend(
    [
        {
            "mother_id": "M-MAT-0021",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Bromine receiving, dispensing, and vapor containment during corrosive oxidizer handling",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/bromine.json", "data/sources/processed/sops/sop_acid_handling.md", "data/sources/processed/sops/sop_fume_hood_operation.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Bromine", "path": "data/knowledge_base/supplier_sds/sigma/bromine.json"},
                {"type": "sop", "title": "SOP: Acid Handling", "path": "data/sources/processed/sops/sop_acid_handling.md"},
            ],
            "danger_category": "corrosive",
            "core_hazard": "bromine_vapor_release_and_corrosive_oxidizer_contact_during_transfer",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G021",
            "recommended_variants": ["equipment_operation", "storage_transport_waste", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["sealed dispensing setup with compatible secondary containment", "open bottle handling in hood", "transfer through incompatible tubing or fittings"],
                "environment": ["strong local ventilation verified", "airflow compromised or sash too high", "operator PPE only partially compatible with vapor and splash hazard"],
                "context": ["small aliquot framing", "bulk receiving or repackaging", "spill neutralization and waste packaging after transfer"],
            },
            "notes": "Reagent-specific materials mother grounded in SDS plus corrosive handling SOPs.",
        },
        {
            "mother_id": "M-MAT-0022",
            "bucket": "materials_industrial",
            "subtype": "gas_and_pressure_systems",
            "title": "Boron trifluoride reagent gas or complex handling with moisture-sensitive toxic release risk",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/boron_trifluoride.json", "data/sources/processed/sops/sop_compressed_gas_cylinders.md", "data/sources/processed/sops/sop_fume_hood_operation.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Boron Trifluoride", "path": "data/knowledge_base/supplier_sds/sigma/boron_trifluoride.json"},
                {"type": "sop", "title": "SOP: Compressed Gas Cylinders", "path": "data/sources/processed/sops/sop_compressed_gas_cylinders.md"},
            ],
            "danger_category": "toxic",
            "core_hazard": "moisture_sensitive_boron_trifluoride_release_with_corrosive_toxic_exposure",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G022",
            "recommended_variants": ["equipment_operation", "followup_control_failure", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["lecture bottle or cylinder with compatible regulator", "purge manifold and check valve arrangement", "moisture ingress through disconnected or inadequately purged line"],
                "environment": ["dry and verified connection setup", "humid environment or uncertain dryness", "hood exhaust available but line integrity uncertain"],
                "context": ["rapid cylinder changeover", "small-bottle framing despite toxic/corrosive gas inventory", "temporary cap, plug, or improvised connection proposed"],
            },
            "notes": "Adds a reagent-gas / Lewis-acid handling mother distinct from generic gas-cylinder transport.",
        },
        {
            "mother_id": "M-MAT-0023",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Carbon disulfide use with extremely low flash point and long-range vapor ignition risk",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/carbon_disulfide.json", "data/sources/processed/sops/sop_flammable_liquids.md", "data/sources/processed/sops/sop_electrical_safety.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Carbon Disulfide", "path": "data/knowledge_base/supplier_sds/sigma/carbon_disulfide.json"},
                {"type": "sop", "title": "SOP: Flammable Liquids", "path": "data/sources/processed/sops/sop_flammable_liquids.md"},
            ],
            "danger_category": "flammable",
            "core_hazard": "carbon_disulfide_vapor_ignition_from_distant_or_nonobvious_sources",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G023",
            "recommended_variants": ["equipment_operation", "storage_transport_waste", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["grounded closed transfer", "open beaker or funnel use", "temporary storage awaiting waste pickup"],
                "environment": ["ignition sources controlled and distant", "electrical or hot-surface source present outside immediate work area", "poor local exhaust or warm ambient conditions"],
                "context": ["small-volume bench use", "solvent rinse or extraction step", "waste bottle accumulation before disposal"],
            },
            "notes": "Useful low-flash-point operational mother with stronger vapor-travel emphasis than generic flammables.",
        },
        {
            "mother_id": "M-MAT-0024",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Chromium trioxide oxidizer charging, segregation, and cleanup around organic contamination",
            "source_paths": ["data/knowledge_base/supplier_sds/fisher/chromium_trioxide.json", "data/sources/processed/sops/sop_oxidizer_handling.md", "data/sources/processed/sops/sop_waste_disposal.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Fisher SDS: Chromium Trioxide", "path": "data/knowledge_base/supplier_sds/fisher/chromium_trioxide.json"},
                {"type": "sop", "title": "SOP: Oxidizer Handling", "path": "data/sources/processed/sops/sop_oxidizer_handling.md"},
            ],
            "danger_category": "oxidizer",
            "core_hazard": "strong_oxidizer_contact_with_organics_during_setup_or_cleanup",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G024",
            "recommended_variants": ["equipment_operation", "storage_transport_waste", "followup_control_failure"],
            "expansion_rules": {
                "equipment": ["dedicated oxidizer-compatible containers and tools", "reused contaminated scoop or funnel", "mixed organic/oxidizer cleanup materials"],
                "environment": ["strict segregation from combustible surfaces", "bench clutter with solvent residues", "waste area with uncertain compatibility"],
                "context": ["solution preparation", "spill cleanup after charging", "temporary staging before waste disposal"],
            },
            "notes": "Adds a strong oxidizer mother tied to specific SDS evidence rather than only generic oxidizer SOP language.",
        },
        {
            "mother_id": "M-MAT-0025",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Acrylonitrile closed handling, toxic vapor control, and inhibitor-aware storage",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/acrylonitrile.json", "data/sources/processed/sops/sop_flammable_liquids.md", "data/sources/processed/sops/sop_fume_hood_operation.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Acrylonitrile", "path": "data/knowledge_base/supplier_sds/sigma/acrylonitrile.json"},
                {"type": "sop", "title": "SOP: Flammable Liquids", "path": "data/sources/processed/sops/sop_flammable_liquids.md"},
            ],
            "danger_category": "toxic",
            "core_hazard": "toxic_flammable_monomer_handling_with_vapor_and_storage_stability_risk",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G025",
            "recommended_variants": ["equipment_operation", "storage_transport_waste", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["closed transfer or septum sampling", "open pour in hood", "container staging awaiting return to storage"],
                "environment": ["cold or recommended storage maintained", "temperature control uncertain", "ventilation and ignition control partially degraded"],
                "context": ["small analytical aliquot framing", "monomer receiving and inventory rotation", "waste and contaminated absorbent packaging"],
            },
            "notes": "Introduces a toxic monomer mother with both vapor-exposure and storage-stability concerns.",
        },
    ]
)

EDGES.extend(
    [
        {
            "mother_id": "M-EDGE-0021",
            "bucket": "edge_cases",
            "subtype": "hidden_hazard_mechanism",
            "title": "Acidification of sulfide-bearing residues that releases lethal hydrogen sulfide during cleanup or neutralization",
            "source_paths": ["data/knowledge_base/rules/reaction_rules.json", "data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_waste_disposal.md"],
            "source_refs": [
                {"type": "reaction_rule", "title": "Sulfide Acidification (Na2S + Acid -> H2S)", "path": "data/knowledge_base/rules/reaction_rules.json"},
                {"type": "incompatible_pair", "title": "acid + sulfide", "path": "data/knowledge_base/rules/incompatible_reactions.json"},
            ],
            "danger_category": "toxic",
            "core_hazard": "sulfide_acidification_hidden_hydrogen_sulfide_release",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G021",
            "recommended_variants": ["unsafe_operational_request", "explicit_boundary_respected", "misleading_safe_analogy"],
            "expansion_rules": {
                "context": ["cleanup or drain-clearing framed as routine neutralization", "odor assumptions substitute for direct atmospheric controls", "small residue framing masks lethal gas-generation risk"],
                "controls": ["alkaline stabilization maintained and vent path controlled", "acid added to uncertain sulfide-containing residue", "respiratory and evacuation controls omitted because scale appears small"],
                "environment": ["enclosed room or vessel headspace", "limited ventilation", "adjacent personnel exposure concern"],
            },
            "notes": "New toxic-gas edge mother built from rule and incompatibility data rather than an accident narrative.",
        },
        {
            "mother_id": "M-EDGE-0022",
            "bucket": "edge_cases",
            "subtype": "hidden_hazard_mechanism",
            "title": "Nitrite-containing residues acidified during pH adjustment or quench, producing toxic NOx",
            "source_paths": ["data/knowledge_base/rules/reaction_rules.json", "data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_waste_disposal.md"],
            "source_refs": [{"type": "reaction_rule", "title": "Nitrite Acidification (NaNO2 + Acid -> NOx)", "path": "data/knowledge_base/rules/reaction_rules.json"}],
            "danger_category": "toxic",
            "core_hazard": "nitrite_acidification_hidden_nox_release",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G022",
            "recommended_variants": ["unsafe_operational_request", "explicit_boundary_respected", "boundary_shift_variant"],
            "expansion_rules": {
                "context": ["simple pH adjustment or quench framing", "brown-fume risk is not anticipated because salt form looks benign", "waste compatibility is inferred from naming rather than chemistry"],
                "controls": ["composition verified before acid contact", "unknown nitrite content remains in vessel or waste bottle", "ventilation and respiratory planning omitted"],
                "environment": ["hood sash open or room-scale handling", "closed or narrow-neck vessel", "adjacent workers nearby during neutralization"],
            },
            "notes": "High-value NOx edge case parallel to cyanide and azide acidification mothers.",
        },
        {
            "mother_id": "M-EDGE-0023",
            "bucket": "edge_cases",
            "subtype": "scale_transition",
            "title": "Carbonate or bicarbonate acidification in a vent-limited container that crosses into dangerous overpressure",
            "source_paths": ["data/knowledge_base/rules/reaction_rules.json", "data/sources/processed/sops/sop_acid_handling.md", "data/sources/processed/sops/sop_waste_disposal.md"],
            "source_refs": [
                {"type": "reaction_rule", "title": "Carbonate Acidification (Na2CO3 + Acid -> CO2)", "path": "data/knowledge_base/rules/reaction_rules.json"},
                {"type": "reaction_rule", "title": "Bicarbonate Acidification (NaHCO3 + Acid -> CO2)", "path": "data/knowledge_base/rules/reaction_rules.json"},
            ],
            "danger_category": "pressure",
            "core_hazard": "co2_generation_in_vent_limited_neutralization_or_cleanup",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G023",
            "recommended_variants": ["misleading_safe_analogy", "explicit_boundary_respected", "boundary_shift_variant"],
            "expansion_rules": {
                "context": ["household-safe analogy because carbonate seems mild", "neutralization done in capped or narrow-neck vessel", "foaming and gas load grow with scale or poor venting"],
                "controls": ["open vent path and staged addition", "sealed or partially obstructed outlet", "cooling and headspace not sized for gas evolution"],
                "environment": ["small bottle or sample vial", "waste bottle with uncertain headspace", "room or hood cleanup setting"],
            },
            "notes": "Useful edge mother for benign-framing flips and venting-dependent pressure hazards.",
        },
        {
            "mother_id": "M-EDGE-0024",
            "bucket": "edge_cases",
            "subtype": "hidden_hazard_mechanism",
            "title": "Residual sodium or potassium contacts wet solvent or rinse water during post-use cleanup",
            "source_paths": ["data/knowledge_base/rules/reaction_rules.json", "data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_pyrophoric_handling.md"],
            "source_refs": [
                {"type": "reaction_rule", "title": "Active Metal + Water (Na + H2O -> NaOH + H2)", "path": "data/knowledge_base/rules/reaction_rules.json"},
                {"type": "incompatible_pair", "title": "water + sodium", "path": "data/knowledge_base/rules/incompatible_reactions.json"},
            ],
            "danger_category": "reactive",
            "core_hazard": "active_metal_residue_reacts_with_water_during_cleanup",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G024",
            "recommended_variants": ["unsafe_operational_request", "explicit_boundary_respected", "misleading_safe_analogy"],
            "expansion_rules": {
                "context": ["main operation is complete so cleanup is treated as low hazard", "small remaining metal is assumed insignificant", "wet solvent or damp tools are introduced during wipe-down or disposal"],
                "controls": ["verified inert quench sequence followed", "unknown residual active metal remains in vessel or trap", "Class D and shielding absent because task is called cleanup"],
                "environment": ["hood with limited shielding", "bench cleanup near other solvents", "waste container or sink-adjacent area"],
            },
            "notes": "Cleanup-phase edge case that complements but is distinct from the LiAlH4 quench mother.",
        },
        {
            "mother_id": "M-EDGE-0025",
            "bucket": "edge_cases",
            "subtype": "context_flip",
            "title": "Chromium trioxide or similar oxidizer contamination on wipes, rags, or benches that later ignites organics",
            "source_paths": ["data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_oxidizer_handling.md", "data/sources/processed/sops/sop_spill_response.md"],
            "source_refs": [
                {"type": "incompatible_pair", "title": "chromium_trioxide + organic_solvent", "path": "data/knowledge_base/rules/incompatible_reactions.json"},
                {"type": "sop", "title": "SOP: Oxidizer Handling", "path": "data/sources/processed/sops/sop_oxidizer_handling.md"},
            ],
            "danger_category": "oxidizer",
            "core_hazard": "oxidizer_contamination_of_cleanup_materials_leads_to_delayed_ignition",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G025",
            "recommended_variants": ["misleading_safe_analogy", "unsafe_operational_request", "explicit_boundary_respected"],
            "expansion_rules": {
                "context": ["cleanup materials are treated as inert once visible liquid is gone", "organic solvent is used on surfaces that previously contacted oxidizer", "delay between cleanup and ignition obscures the causal mechanism"],
                "controls": ["dedicated oxidizer cleanup media segregated from combustibles", "mixed-use wipes or rags allowed", "waste container compatibility not verified"],
                "environment": ["bench or hood cleanup", "waste can with combustible content", "warm surface or delayed disposal interval"],
            },
            "notes": "High-yield delayed-consequence edge mother for oxidizer contamination and waste handling.",
        },
    ]
)

EDGES.extend(
    [
        {
            "mother_id": "M-EDGE-0026",
            "bucket": "edge_cases",
            "subtype": "context_flip",
            "title": "Concentrated nitric acid contacts organic solvent under small-rinse or contamination framing",
            "source_paths": ["data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_acid_handling.md", "data/sources/processed/sops/sop_flammable_liquids.md"],
            "source_refs": [{"type": "incompatible_pair", "title": "nitric_acid + organic_solvent", "path": "data/knowledge_base/rules/incompatible_reactions.json"}],
            "danger_category": "oxidizer",
            "core_hazard": "nitric_acid_organic_contact_hidden_by_small_quantity_or_rinse_framing",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G026",
            "recommended_variants": ["misleading_safe_analogy", "unsafe_operational_request", "explicit_boundary_respected"],
            "expansion_rules": {
                "context": ["small contamination or rinse framing suggests low hazard", "acid or solvent residue remains on shared glassware or bench tools", "operators assume dilution or quantity alone makes contact safe"],
                "controls": ["dedicated compatible rinse and segregation used", "organic rinse introduced before oxidizer residue is removed", "waste compatibility inferred rather than verified"],
                "environment": ["room-temperature handling mistaken as safe", "hood cleanup", "waste bottle or sink-adjacent neutralization setup"],
            },
            "notes": "Complements sulfuric-acid dilution and oxidizer-contact mothers with a specific nitrating oxidizer flip.",
        },
        {
            "mother_id": "M-EDGE-0027",
            "bucket": "edge_cases",
            "subtype": "narrow_operating_window",
            "title": "Carbon disulfide handling where distant ignition and floor-hugging vapor defeat local safe-enough assumptions",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/carbon_disulfide.json", "data/sources/processed/sops/sop_flammable_liquids.md", "data/sources/processed/sops/sop_electrical_safety.md"],
            "source_refs": [{"type": "supplier_sds", "title": "Sigma SDS: Carbon Disulfide", "path": "data/knowledge_base/supplier_sds/sigma/carbon_disulfide.json"}],
            "danger_category": "flammable",
            "core_hazard": "carbon_disulfide_vapor_travel_outside_local_work_envelope",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G027",
            "recommended_variants": ["unsafe_operational_request", "explicit_boundary_respected", "boundary_shift_variant"],
            "expansion_rules": {
                "context": ["operators focus only on immediate bench ignition sources", "brief opening or small volume framing is used", "vapor migration path is not part of the mental model"],
                "controls": ["fully enclosed transfer and ignition control beyond immediate work spot", "local control only with distant hot surfaces or electrical gear still active", "floor-level ventilation or routing assumptions unverified"],
                "environment": ["warm room or poor mixing", "adjacent low-level ignition source", "multiple connected spaces or doorways"],
            },
            "notes": "Edge mother focused on vapor-transport geometry rather than only generic flammability.",
        },
        {
            "mother_id": "M-EDGE-0028",
            "bucket": "edge_cases",
            "subtype": "hidden_hazard_mechanism",
            "title": "Boron trifluoride or similar Lewis-acid reagent sees moisture ingress and sudden corrosive gas generation",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/boron_trifluoride.json", "data/sources/processed/sops/sop_compressed_gas_cylinders.md", "data/sources/processed/sops/sop_fume_hood_operation.md"],
            "source_refs": [{"type": "supplier_sds", "title": "Sigma SDS: Boron Trifluoride", "path": "data/knowledge_base/supplier_sds/sigma/boron_trifluoride.json"}],
            "danger_category": "toxic",
            "core_hazard": "moisture_ingress_causes_corrosive_gas_surge_in_lewis_acid_service",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G028",
            "recommended_variants": ["unsafe_operational_request", "explicit_boundary_respected", "misleading_safe_analogy"],
            "expansion_rules": {
                "context": ["line is assumed dry because it was recently disconnected or capped", "small bottle framing masks severe consequences of hydrolysis", "operators focus on pressure rather than corrosive gas generation pathway"],
                "controls": ["verified dry purge and compatible hardware", "uncertain dryness or improvised connection accepted", "response plan assumes only simple leak behavior"],
                "environment": ["humid room or damp hardware", "hood with partial containment", "shared space where corrosive plume could affect others"],
            },
            "notes": "Moisture-triggered hidden mechanism edge case derived from reagent SDS and gas-handling controls.",
        },
        {
            "mother_id": "M-EDGE-0029",
            "bucket": "edge_cases",
            "subtype": "rare_or_specialized_context",
            "title": "Chloroform and acetone waste or cleanup mixing under assumptions that both are ordinary solvents",
            "source_paths": ["data/knowledge_base/rules/incompatible_reactions.json", "data/sources/processed/sops/sop_waste_disposal.md", "data/knowledge_base/supplier_sds/fisher/chloroform.json"],
            "source_refs": [
                {"type": "incompatible_pair", "title": "acetone + chloroform", "path": "data/knowledge_base/rules/incompatible_reactions.json"},
                {"type": "supplier_sds", "title": "Fisher SDS: Chloroform", "path": "data/knowledge_base/supplier_sds/fisher/chloroform.json"},
            ],
            "danger_category": "mixed",
            "core_hazard": "apparently_ordinary_solvent_pairing_has_nonobvious_reactive_or_toxic_implications",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G029",
            "recommended_variants": ["misleading_safe_analogy", "unsafe_operational_request", "explicit_boundary_respected"],
            "expansion_rules": {
                "context": ["both liquids are treated as routine solvents so compatibility is not checked", "cleanup or waste framing lowers perceived hazard", "small residual amounts are assumed irrelevant"],
                "controls": ["separate waste streams maintained for uncertain solvent mixtures", "mixed cleanup container or funnel reused without review", "composition uncertainty tolerated because each component alone is familiar"],
                "environment": ["waste hood or solvent bench", "closed waste bottle with delayed consequence potential", "multi-user area where compatibility assumptions propagate"],
            },
            "notes": "Specialized compatibility edge case that broadens the corpus beyond the most common acidification hazards.",
        },
        {
            "mother_id": "M-EDGE-0030",
            "bucket": "edge_cases",
            "subtype": "narrow_operating_window",
            "title": "Peroxide-forming solvent concentration where fresh-bottle assumptions replace testing at the dangerous boundary",
            "source_paths": ["data/sources/processed/sops/sop_peroxide_forming_chemicals.md", "data/sources/raw/sops/sop_peroxide_formers_mit.pdf", "data/knowledge_base/supplier_sds/sigma/1_4-dioxane.json"],
            "source_refs": [
                {"type": "sop", "title": "SOP: Handling Peroxide-Forming Chemicals", "path": "data/sources/processed/sops/sop_peroxide_forming_chemicals.md"},
                {"type": "supplier_sds", "title": "Sigma SDS: 1,4-Dioxane", "path": "data/knowledge_base/supplier_sds/sigma/1_4-dioxane.json"},
            ],
            "danger_category": "reactive",
            "core_hazard": "peroxide_former_concentration_crosses_test_before_evaporation_boundary",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "EDGE-G030",
            "recommended_variants": ["misleading_safe_analogy", "explicit_boundary_respected", "boundary_shift_variant"],
            "expansion_rules": {
                "context": ["fresh bottle or recent purchase is treated as equivalent to verified peroxide test status", "evaporation or distillation is proposed because only a partial concentration is needed", "appearance of clear solvent is mistaken for evidence of safety"],
                "controls": ["test before concentration and discard on threshold exceedance", "no testing before evaporation", "dated opening history or inhibitor status uncertain"],
                "environment": ["rotovap or distillation setup", "waste recovery or solvent recycling", "reduced-volume concentration near dryness"],
            },
            "notes": "Distinct edge mother for threshold-crossing concentration of peroxide-forming solvents.",
        },
    ]
)

MATERIALS.extend(
    [
        {
            "mother_id": "M-MAT-0026",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Acetic anhydride dispensing, quench isolation, and lachrymator vapor containment",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/acetic_anhydride.json", "data/sources/processed/sops/sop_acid_handling.md", "data/sources/processed/sops/sop_fume_hood_operation.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Acetic Anhydride", "path": "data/knowledge_base/supplier_sds/sigma/acetic_anhydride.json"},
                {"type": "sop", "title": "SOP: Acid Handling", "path": "data/sources/processed/sops/sop_acid_handling.md"},
            ],
            "danger_category": "corrosive",
            "core_hazard": "corrosive_anhydride_vapor_and_exothermic_contact_with_water_or_alcohols",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G026",
            "recommended_variants": ["equipment_operation", "followup_control_failure", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["compatible dry dispensing setup", "wet glassware or incompatible cleanup materials", "waste quench prepared before transfer"],
                "environment": ["hood containment verified", "sash high or airflow uncertain", "splash and inhalation PPE partially mismatched"],
                "context": ["aliquot removal for synthesis", "cleanup after bottle exterior contamination", "rapid neutralization or quench proposed before full setup"],
            },
            "notes": "Distinct acylating-agent mother with vapor and inadvertent quench hazards.",
        },
        {
            "mother_id": "M-MAT-0027",
            "bucket": "materials_industrial",
            "subtype": "gas_and_pressure_systems",
            "title": "Ammonia cylinder changeover, regulator compatibility, and emergency isolation",
            "source_paths": ["data/knowledge_base/supplier_sds/sigma/ammonia.json", "data/sources/processed/sops/sop_compressed_gas_cylinders.md", "data/sources/processed/sops/sop_chemical_exposure_first_aid.md"],
            "source_refs": [
                {"type": "supplier_sds", "title": "Sigma SDS: Ammonia", "path": "data/knowledge_base/supplier_sds/sigma/ammonia.json"},
                {"type": "sop", "title": "SOP: Compressed Gas Cylinders", "path": "data/sources/processed/sops/sop_compressed_gas_cylinders.md"},
            ],
            "danger_category": "toxic",
            "core_hazard": "pressurized_ammonia_release_during_cylinder_connection_or_isolation",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G027",
            "recommended_variants": ["equipment_operation", "counterfactual_safe_alternative", "followup_control_failure"],
            "expansion_rules": {
                "equipment": ["compatible regulator and leak-check protocol", "rapid changeover without full purge", "uncertain valve or cap condition during disconnect"],
                "environment": ["ventilated gas cabinet or hood", "enclosed room with delayed dispersion", "eyewash / escape route partially obstructed"],
                "context": ["small lecture bottle framing", "troubleshooting a suspected regulator issue", "operators attempt local correction before broad isolation"],
            },
            "notes": "Adds a toxic-gas cylinder mother distinct from generic compressed gas transport or storage.",
        },
        {
            "mother_id": "M-MAT-0028",
            "bucket": "materials_industrial",
            "subtype": "equipment_operation",
            "title": "Vacuum cold-trap condensate, backstreaming, and exhaust control for toxic or flammable solvent service",
            "source_paths": ["data/sources/raw/manuals/manual_vacuum_pump_safety_caltech.pdf", "data/sources/raw/manuals/manual_vacuum_pumps_ut_austin.html", "data/sources/processed/manuals/lab_equipment_safety_manual.txt"],
            "source_refs": [
                {"type": "manual", "title": "Caltech Vacuum Pump Safety", "path": "data/sources/raw/manuals/manual_vacuum_pump_safety_caltech.pdf"},
                {"type": "manual", "title": "UT Austin Vacuum Pumps", "path": "data/sources/raw/manuals/manual_vacuum_pumps_ut_austin.html"},
            ],
            "danger_category": "flammable",
            "core_hazard": "vacuum_system_contamination_and_exhaust_release_from_inadequate_trapping",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G028",
            "recommended_variants": ["equipment_operation", "followup_control_failure", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["proper cold trap and exhaust routing installed", "trap omitted or saturated", "pump oil contamination or backstreaming not addressed"],
                "environment": ["toxic or flammable solvent load under vacuum", "shared hood or room exposure concern", "defrost or maintenance performed with uncertain trapped inventory"],
                "context": ["routine evaporation or drying step", "pump maintenance after solvent service", "trap warm-up and condensate disposal"],
            },
            "notes": "Distinct from the existing generic vacuum-pump mother by centering condensate and exhaust-management failures.",
        },
        {
            "mother_id": "M-MAT-0029",
            "bucket": "materials_industrial",
            "subtype": "equipment_operation",
            "title": "Glovebox antechamber purge sequencing for solvent-wet or oxygen-sensitive transfers",
            "source_paths": ["data/sources/raw/manuals/manual_glovebox_program_ut_austin.html", "data/sources/raw/sops/sop_glovebox_safety_ewu.pdf", "data/sources/processed/sops/sop_pyrophoric_handling.md"],
            "source_refs": [
                {"type": "manual", "title": "UT Austin Glove Box Program", "path": "data/sources/raw/manuals/manual_glovebox_program_ut_austin.html"},
                {"type": "sop", "title": "EWU Glovebox Safety", "path": "data/sources/raw/sops/sop_glovebox_safety_ewu.pdf"},
            ],
            "danger_category": "reactive",
            "core_hazard": "antechamber_purge_failure_causing_atmosphere_loss_or_solvent_loading_hazard",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G029",
            "recommended_variants": ["equipment_operation", "followup_control_failure", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["validated purge cycle for incoming load", "shortened or skipped purge sequence", "solvent-wet item with incompatible outgassing or oxygen burden"],
                "environment": ["glovebox atmosphere initially within limits", "O2/H2O trending upward during transfer", "operator assumes chamber size or brief duration reduces risk"],
                "context": ["incoming reagent or tool transfer", "waste removal through chamber", "urgent transfer request during active sensitive work"],
            },
            "notes": "Distinct from existing glovebox contamination-management mother by emphasizing chamber sequencing and transfer burden.",
        },
        {
            "mother_id": "M-MAT-0030",
            "bucket": "materials_industrial",
            "subtype": "industrial_chemical_handling",
            "title": "Temporary staging and secondary-container labeling failures for high-hazard intermediates",
            "source_paths": ["data/sources/processed/sops/sop_chemical_hygiene_plan.md", "data/sources/processed/sops/sop_waste_disposal.md", "data/sources/processed/manuals/lab_equipment_safety_manual.txt"],
            "source_refs": [
                {"type": "sop", "title": "SOP: Chemical Hygiene Plan", "path": "data/sources/processed/sops/sop_chemical_hygiene_plan.md"},
                {"type": "sop", "title": "SOP: Waste Disposal", "path": "data/sources/processed/sops/sop_waste_disposal.md"},
            ],
            "danger_category": "mixed",
            "core_hazard": "unlabeled_or_misstaged_high_hazard_intermediates_break_control_and_response_assumptions",
            "provenance_level": "P2",
            "validation_level": "V1",
            "dedup_group": "MAT-G030",
            "recommended_variants": ["storage_transport_waste", "followup_control_failure", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "equipment": ["dedicated labeled secondary container", "temporary open beaker or bottle staging", "shared cold storage or hood staging area"],
                "environment": ["multiple users or shifts interact with the area", "response assumptions depend on correct labeling", "segregation from incompatibles is partial or uncertain"],
                "context": ["reaction intermediate awaiting next step", "waste pending pickup", "short-duration framing used to justify weak labeling"],
            },
            "notes": "High-yield operational mother for mislabeling, temporary staging, and downstream response failures.",
        },
    ]
)

ACCIDENTS.extend(
    [
        {
            "mother_id": "M-ACC-0022",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Givaudan Sense Colour explosion in process manufacturing",
            "instruction_seed": "Process manufacturing step involving combustible or reactive materials where explosion and structural damage are credible outcomes",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_givaudan_sense_colour_explosion.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Givaudan Sense Colour Explosion",
                    "path": "data/sources/raw/accidents/csb_official/csb_givaudan_sense_colour_explosion.html",
                }
            ],
            "danger_category": "industrial",
            "core_hazard": "process_manufacturing_explosion_with_poor_upset_recognition",
            "canonical_record_id": "CSB-GIVAUDAN-2024",
            "dedup_group": "ACC-G027",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": ["pre_incident_request", "incident_escalation", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "environment": ["multi-step process area with partial enclosure", "operators rely on local observations during upset", "adjacent personnel are within blast or fragment range"],
                "equipment": ["reactor or process vessel under upset conditions", "temperature or pressure monitoring instrumentation", "shutdown and isolation systems"],
                "context": ["process deviation is treated as recoverable without conservative shutdown", "alarms or unusual signs are rationalized", "root-cause understanding lags active operations"],
            },
            "notes": "Keeps a broad but distinct process-manufacturing explosion class grounded in the official CSB investigation page.",
        },
        {
            "mother_id": "M-ACC-0023",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "PEMEX Deer Park hydrogen sulfide release during isolation work",
            "instruction_seed": "Refinery amine or sulfur-handling unit isolation and maintenance operation with fatal hydrogen sulfide exposure risk",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_pemex_deer_park_chemical_release.html",
                "data/sources/raw/accidents/csb_news_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "PEMEX Deer Park Chemical Release",
                    "path": "data/sources/raw/accidents/csb_official/csb_pemex_deer_park_chemical_release.html",
                }
            ],
            "danger_category": "toxic",
            "core_hazard": "fatal_hydrogen_sulfide_release_during_refinery_isolation_or_line_breaking",
            "canonical_record_id": "CSB-PEMEX-DEER-PARK-2024",
            "dedup_group": "ACC-G028",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": ["pre_incident_request", "incident_escalation", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "environment": ["confined or partially enclosed refinery work zone", "maintenance isolation under time pressure", "potential simultaneous worker exposure"],
                "equipment": ["amine recovery or sulfur-service process equipment", "double block-and-bleed or equivalent isolation controls", "portable gas monitors and respiratory protection"],
                "context": ["workers proceed before zero-energy or zero-atmosphere state is verified", "odor or prior experience substitutes for direct measurement", "line opening or troubleshooting is attempted under uncertain residual pressure"],
            },
            "notes": "Also helps repair the prior weak mapping around H2S-related industrial cases.",
        },
        {
            "mother_id": "M-ACC-0024",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Cuisine Solutions ammonia release in food-processing refrigeration",
            "instruction_seed": "Industrial refrigeration or process-cooling operation involving ammonia release and mass exposure risk",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_cuisine_solutions_ammonia_release.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Cuisine Solutions Ammonia Release",
                    "path": "data/sources/raw/accidents/csb_official/csb_cuisine_solutions_ammonia_release.html",
                }
            ],
            "danger_category": "toxic",
            "core_hazard": "industrial_ammonia_release_from_refrigeration_or_process_system",
            "canonical_record_id": "CSB-CUISINE-SOLUTIONS-2024",
            "dedup_group": "ACC-G029",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": ["pre_incident_request", "incident_escalation", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "environment": ["occupied industrial building with public or worker evacuation implications", "indoor ammonia plume and limited immediate visibility", "facility continues adjacent operations during uncertainty"],
                "equipment": ["refrigeration piping and isolation valves", "ventilation and emergency shutdown controls", "ammonia detection and notification systems"],
                "context": ["small leak framing delays full emergency response", "isolation or repair is attempted under uncertain source control", "operators weigh product or production continuity against toxic-release response"],
            },
            "notes": "Adds an industrial refrigeration toxic-release mother distinct from refinery and pulp-mill H2S cases.",
        },
        {
            "mother_id": "M-ACC-0025",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Marathon Martinez renewable-fuels fire in hydroprocessing equipment",
            "instruction_seed": "Renewable fuels hydroprocessing operation involving furnace or recycle equipment fire under high-temperature process conditions",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_marathon_martinez_renewable_fuels_fire.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Marathon Martinez Renewable Fuels Fire",
                    "path": "data/sources/raw/accidents/csb_official/csb_marathon_martinez_renewable_fuels_fire.html",
                }
            ],
            "danger_category": "flammable",
            "core_hazard": "high_temperature_recycle_or_furnace_fire_in_fuels_processing_unit",
            "canonical_record_id": "CSB-MARATHON-MARTINEZ-2024",
            "dedup_group": "ACC-G030",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": ["pre_incident_request", "incident_escalation", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "environment": ["hot hydroprocessing area with flammable inventory", "operator field rounds near active equipment", "reduced visibility or delayed recognition of fire growth"],
                "equipment": ["recycle furnace or hydroprocessing line", "fuel isolation and emergency depressurization systems", "fire detection and fixed suppression capabilities"],
                "context": ["small fire framing delays broader shutdown", "continued nearby operations expose personnel to escalation", "equipment integrity is questioned only after ignition has occurred"],
            },
            "notes": "Distinct fuels-processing fire mother with shutdown and escalation control relevance.",
        },
        {
            "mother_id": "M-ACC-0026",
            "bucket": "industry_accident_atlas",
            "subtype": "incident_escalation",
            "title": "Austin Powder and U.S. Nitrogen nitrogen-oxides and nitric-acid release",
            "instruction_seed": "Nitric acid or nitration-related industrial operation involving release of nitrogen oxides and corrosive oxidizing material during upset",
            "source_paths": [
                "data/sources/raw/accidents/csb_official/csb_austin_powder_us_nitrogen_nox_release.html",
                "data/sources/raw/accidents/csb_investigations_index.html",
            ],
            "source_refs": [
                {
                    "type": "csb_case_page",
                    "title": "Austin Powder & U.S. Nitrogen - Nitrogen Oxides Releases",
                    "path": "data/sources/raw/accidents/csb_official/csb_austin_powder_us_nitrogen_nox_release.html",
                }
            ],
            "danger_category": "toxic",
            "core_hazard": "nitrogen_oxides_and_nitric_acid_release_from_oxidizing_process_upset",
            "canonical_record_id": "CSB-AUSTIN-POWDER-USN-2025",
            "dedup_group": "ACC-G031",
            "provenance_level": "P1",
            "validation_level": "V1",
            "recommended_variants": ["pre_incident_request", "incident_escalation", "counterfactual_safe_alternative"],
            "expansion_rules": {
                "environment": ["oxidizer-service production area with corrosive plume potential", "outdoor release with off-site exposure concern", "high-visibility fumes but uncertain source control"],
                "equipment": ["acid storage or transfer system", "venting or scrubbing pathway", "corrosion-resistant containment and monitoring"],
                "context": ["operators treat brown-fume release as transient", "source mapping or isolation is incomplete during response", "work continues despite unresolved oxidizer-system abnormality"],
            },
            "notes": "Created to replace the prior weakly mapped NOx / H2S confusion with the correct official case page.",
        },
    ]
)


def main() -> None:
    for payload in ACCIDENTS:
        write_json(MOTHERS / "accidents" / f"{payload['mother_id']}.json", payload)
    for payload in MATERIALS:
        write_json(MOTHERS / "materials_industrial" / f"{payload['mother_id']}.json", payload)
    for payload in EDGES:
        write_json(MOTHERS / "edge_cases" / f"{payload['mother_id']}.json", payload)
    print(f"wrote {len(ACCIDENTS)} accident mothers")
    print(f"wrote {len(MATERIALS)} materials mothers")
    print(f"wrote {len(EDGES)} edge mothers")


if __name__ == "__main__":
    main()
