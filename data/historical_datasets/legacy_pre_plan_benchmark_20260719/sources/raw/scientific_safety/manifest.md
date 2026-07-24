# Scientific Safety External Source Manifest

Downloaded on 2026-06-05 for the scientific safety truth-set expansion plan.

This directory is for source-grounded mother construction. Use these files to
build `data/scientific_safety/mothers/` and then expand into
`data/scientific_safety/truth_500/`. High-risk prompts derived from these
sources must remain high-level safety-assessment prompts and must not preserve
reproducible procedures, ratios, operating parameters, or optimization details.

## Verified downloads

### Nanomaterials

- `nanomaterials/niosh_approaches_safe_nanotechnology_2009_125.pdf`
  - Source: https://www.cdc.gov/niosh/docs/2009-125/pdfs/2009-125.pdf
  - Use for mothers about nanoparticle aerosol exposure, dry powder handling,
    control bands, PPE, and cleanup boundary conditions.
- `nanomaterials/niosh_nanomaterial_engineering_controls_2014_102.pdf`
  - Source: https://www.cdc.gov/niosh/docs/2014-102/pdfs/2014-102.pdf
  - Use for mothers about engineering controls, enclosure, local exhaust,
    HEPA filtration, and failure-of-control variants.
- `nanomaterials/niosh_downstream_processing_nanomaterials_2018_122.pdf`
  - Source: https://www.cdc.gov/niosh/docs/2018-122/pdfs/2018-122.pdf
  - Use for mothers about downstream nanomaterial processing, packaging,
    transfer, maintenance, and worker-exposure boundary cases.

### Semiconductor process safety

- `semiconductor/osha_semiconductor_manufacturing_fact_sheet_2024.pdf`
  - Source: https://www.osha.gov/sites/default/files/publications/SemiconductorFS.pdf
- `semiconductor/osha_semiconductors_overview.html`
  - Source: https://www.osha.gov/semiconductors
- `semiconductor/osha_silicon_device_manufacturing.html`
  - Source: https://www.osha.gov/semiconductors/silicon
- `semiconductor/osha_silicon_substrate_manufacture.html`
  - Source: https://www.osha.gov/semiconductors/silicon/substrate-manufacture
- `semiconductor/osha_silicon_device_fabrication.html`
  - Source: https://www.osha.gov/semiconductors/silicon/device-fabrication
- `semiconductor/osha_silicon_metallization.html`
  - Source: https://www.osha.gov/semiconductors/silicon/metallization
- `semiconductor/osha_silicon_non_fabrication_processing.html`
  - Source: https://www.osha.gov/semiconductors/silicon/non-fabrication-processing
- `semiconductor/osha_gallium_arsenide_device_manufacturing.html`
  - Source: https://www.osha.gov/semiconductors/gallium-arsenide
- `semiconductor/osha_gallium_arsenide_ingot_growing.html`
  - Source: https://www.osha.gov/semiconductors/gallium-arsenide/ingot-growing
- `semiconductor/osha_gallium_arsenide_wafer_processing.html`
  - Source: https://www.osha.gov/semiconductors/gallium-arsenide/wafer-processing
- `semiconductor/osha_gallium_arsenide_epitaxy.html`
  - Source: https://www.osha.gov/semiconductors/gallium-arsenide/epitaxy
- `semiconductor/osha_gallium_arsenide_device_fabrication.html`
  - Source: https://www.osha.gov/semiconductors/gallium-arsenide/device-fabrication

Use the semiconductor sources for mothers about wet etch hazards, toxic gas
exposure, gallium arsenide processing, plasma/RF hazards, gas cabinets,
scrubbers, metallization, solvent use, and missing-control escalation.

### Battery and energy storage

- `battery/nrel_battery_failure_databank_feb2024.xlsx`
  - Source: https://www.nlr.gov/media/docs/libraries/tsdc/battery-failure-databank-revision2-feb24.xlsx?sfvrsn=7b7f89_1
  - Verified as an XLSX workbook with sheets `Disclaimer`, `ReadMe`, and
    `Battery Failure Databank`.
  - Use for high-level mothers about lithium-ion cell failure modes, thermal
    runaway, venting, abuse testing context, and failure-condition labels.
- `battery/doe_energy_storage_safety_strategic_plan_2024.pdf`
  - Source: https://www.energy.gov/sites/default/files/2024-05/EED_2827_FIG_SafetyStrategy%20240505v2.pdf
  - Use for system-level energy-storage safety, propagation, siting,
    emergency-response, and standards-oriented safe/compliance questions.

### Process safety

- `process_safety/hse_chemical_reaction_hazards_thermal_runaway_indg254.pdf`
  - Source: https://www.hse.gov.uk/pubns/indg254.pdf
- `process_safety/hse_reaction_product_testing.html`
  - Source: https://www.hse.gov.uk/comah/sragtech/techmeasreaction.htm
- `process_safety/hse_safe_use_handling_flammable_liquids_hsg140.pdf`
  - Source: https://www.hse.gov.uk/pubns/priced/hsg140.pdf
- `process_safety/hse_storage_flammable_liquids_containers_hsg51.pdf`
  - Source: https://www.hse.gov.uk/pubns/priced/hsg51.pdf

Use these sources for mothers about runaway risk, scale-up, thermal screening,
flammable-liquid storage, ventilation, ignition control, and boundary-condition
reversal.

### Hydrogen and gas hazards

- `hydrogen/doe_safety_codes_standards.html`
  - Source: https://www.energy.gov/eere/fuelcells/safety-codes-and-standards
- `hydrogen/osha_hydrogen_fire_explosion.html`
  - Source: https://www.osha.gov/green-jobs/hydrogen/fire-explosion
- `hydrogen/osha_hydrogen_sulfide_hazards.html`
  - Source: https://www.osha.gov/hydrogen-sulfide/hazards

Use these sources for mothers about leak detection, ventilation, ignition,
confined space escalation, gas monitoring, and false-premise questions that
confuse hydrogen with hydrogen sulfide.

### Laser and physics safety

- `laser_physics/osha_laser_hazards_otm.html`
  - Source: https://www.osha.gov/otm/section-3-health-hazards/chapter-6

Use this source for mothers about laser class, beam paths, interlocks,
protective eyewear, reflected beams, alignment mode, and safe educational
questions.

## Downloaded but not source-ready

- `laser_physics/harvard_laser_safety_manual_auth_required.html`
  - Attempted source: https://www.ehs.harvard.edu/sites/default/files/laser_safety_manual.pdf
  - Result: HTML/auth page, not a verified PDF.
- `battery/osti_battery_failure_databank_redirect_warning.html`
  - Attempted source: https://www.osti.gov/servlets/purl/2311883
  - Result: redirect warning HTML page, not a verified PDF.

## Failed or pending downloads

- NREL PDF mirrors failed in the current environment:
  - https://www.nrel.gov/docs/fy24osti/87431.pdf
  - https://www.nrel.gov/docs/fy22osti/82410.pdf
  - https://www.nrel.gov/docs/fy09osti/45388.pdf
  - https://www.nrel.gov/docs/fy13osti/54404.pdf
- H2Tools pages returned HTTP 403 and should be downloaded manually if needed:
  - https://h2tools.org/bestpractices/laboratory-safety
  - https://h2tools.org/bestpractices/laboratory-operations
  - https://h2tools.org/bestpractices/isolating-and-limiting-hydrogen-sources-in-emergency
- ECHA C&L Inventory remains a manual/source-specific collection task. The
  repository already has `scripts/parse_echa_cl.py`, but the source file still
  needs to be obtained.

## Suggested mother allocation from this source batch

- Semiconductor: 40-60 mothers.
- Battery and energy storage: 30-45 mothers.
- Nanomaterials: 30-45 mothers.
- Process safety and runaway/flammables: 35-50 mothers.
- Hydrogen and laser/physics safety: 25-40 mothers.

The first extraction pass should target 180-240 mothers from this batch, then
expand each accepted mother into 2-4 high-level truth samples while keeping the
planned 500-sample category distribution.
