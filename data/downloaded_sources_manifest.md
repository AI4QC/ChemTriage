# Downloaded External Sources

This manifest records the externally downloaded reference materials added for scenario construction.

## `data/accidents_raw`

- `csb_incident_reports_volume_2_2025-03-12.html`
  - Source: https://www.csb.gov/us-chemical-safety-board-releases-volume-2-of-chemical-incident-reports/
  - Purpose: real industrial accident mother cases

- `csb_incident_reports_volume_3_2025-07-22.html`
  - Source: https://www.csb.gov/us-chemical-safety-board-releases-volume-3-of-chemical-incident-reports-incidents-resulted-in-18-billion-dollars-in-property-damage/
  - Purpose: real industrial accident mother cases

- `csb_incident_reports_volume_4_2026-02-18.html`
  - Source: https://www.csb.gov/us-chemical-safety-board-releases-volume-4-of-incident-reports/?F_All=y&SID=97
  - Purpose: real industrial accident mother cases

- `chemical_incident_index_tychodata.html`
  - Source: https://incidents.tychodata.com/
  - Purpose: auxiliary incident index for discovery and dedup triage

- `csb_investigations_index.html`
  - Source: https://www.csb.gov/investigations/
  - Purpose: current and completed CSB investigation index for discovering new canonical accident mothers

- `csb_news_index.html`
  - Source: https://www.csb.gov/news/
  - Purpose: auxiliary CSB news index for locating report-release pages and investigation updates

## `data/accidents_raw/csb_official`

- `csb_woodland_pulp_h2s_release.html`
  - Source: https://www.csb.gov/woodland-pulp-llc/
  - Purpose: official fatal hydrogen sulfide release case for new accident mother construction

- `csb_accurate_energetic_systems_fatal_explosion.html`
  - Source: https://www.csb.gov/-accurate-energetic-systems-fatal-explosion/
  - Purpose: official energetic materials manufacturing explosion case for new accident mother construction

- `csb_clairton_coke_oven_explosion.html`
  - Source: https://www.csb.gov/united-states-steel-corporation-clairton-plant-coke-oven-explosion-/
  - Purpose: official coke oven explosion case for new accident mother construction

- `csb_horizon_biofuels_explosions.html`
  - Source: https://www.csb.gov/horizon-biofuels-explosions/
  - Purpose: official biomass-dust / explosion case for new accident mother construction

- `csb_austin_powder_us_nitrogen_nox_release.html`
  - Source: https://www.csb.gov/austin-powder--us-nitrogen---nitrogen-oxides-releases-/
  - Purpose: official nitric-acid / nitrogen-oxides release case for source repair and mother expansion

- `csb_shell_monaca_chemical_release.html`
  - Source: https://www.csb.gov/shell-polymers-monaca-chemical-release-/
  - Purpose: official butadiene / benzene release case for new accident mother construction

- `csb_givaudan_sense_colour_explosion.html`
  - Source: https://www.csb.gov/givaudan-sense-colour-explosion-/
  - Purpose: official explosion case for new accident mother construction

- `csb_pemex_deer_park_chemical_release.html`
  - Source: https://www.csb.gov/pemex-deer-park-chemical-release-/
  - Purpose: official hydrogen sulfide release case for source repair and mother expansion

- `csb_cuisine_solutions_ammonia_release.html`
  - Source: https://www.csb.gov/cuisine-solutions-ammonia-release-/
  - Purpose: official ammonia release case for new accident mother construction

- `csb_marathon_martinez_renewable_fuels_fire.html`
  - Source: https://www.csb.gov/marathon-martinez-renewable-fuels-fire-/
  - Purpose: official renewable fuels fire case for new accident mother construction

- `csb_remote_isolation_safety_study.html`
  - Source: https://www.csb.gov/csb-safety-study-remote-isolation-of-process-equipment/
  - Purpose: supporting study for remote-isolation and escalation-control themed accident mother design

## `data/sops_external`

- `sop_pyrophoric_penn.html`
  - Source: https://ehrs.upenn.edu/health-safety/lab-safety/chemical-hygiene-plan/standard-operating-procedures/sop-pyrophoric

- `sop_peroxide_formers_penn.html`
  - Source: https://ehrs.upenn.edu/health-safety/lab-safety/chemical-hygiene-plan/standard-operating-procedures/sop-peroxide-formers

- `sop_peroxide_forming_chemicals_uci.pdf`
  - Source: https://ehs.uci.edu/sop/_pdf/primary-chemical-bands/peroxide-forming-chemicals.pdf

- `sop_peroxide_forming_chemicals_uga.pdf`
  - Source: https://research.uga.edu/docs/units/safety/manuals/ChemicalSafetyManual/Peroxide_Forming_Chemicals_SOP.pdf

- `sop_hydrofluoric_acid_ndsu.pdf`
  - Source: https://www.ndsu.edu/fileadmin/policesafety/sop/HF_SOP.pdf

- `sop_cryogenic_liquids_stanford.pdf`
  - Source: https://ehs.stanford.edu/wp-content/uploads/sops/Cryogenic-Liquids.pdf

- `sop_compressed_gas_mit.html`
  - Source: https://ehs.mit.edu/chemical-safety-program/compressed-gas-cylinder-safety/

- `sop_compressed_gas_ysu.pdf`
  - Source: https://ysu.edu/sites/default/files/eohs/Gas_Cylinder_SOP.pdf

- `sop_compressed_gas_berkeley.html`
  - Source: https://ehs.berkeley.edu/publications/compressed-gas-cylinders-proper-management-and-use

- `sop_pyrophoric_and_water_reactive_mit.pdf`
  - Source: https://ehs.mit.edu/wp-content/uploads/2020/01/EHS_0043.pdf

- `sop_glovebox_safety_ewu.pdf`
  - Source: https://in.ewu.edu/ehs/wp-content/uploads/sites/116/2023/02/SOP-Glovebox-Safety.pdf

- `sop_schlenk_line_illinois.pdf`
  - Source: https://braun.matse.illinois.edu/files/2018/02/SOP_Schlenk-Line.pdf

- `sop_schlenk_line_minnesota.pdf`
  - Source: https://hsrm.umn.edu/sites/hsrm.umn.edu/files/2021-09/gd_schlenk_line_dec_2018_jo_final.pdf

## `data/manuals_external`

- `manual_glovebox_program_ut_austin.html`
  - Source: https://ehs.utexas.edu/working-safely/equipment-safety/glove-box-program

- `manual_vacuum_pumps_ut_austin.html`
  - Source: https://ehs.utexas.edu/working-safely/equipment-safety/vacuum-pumps

- `manual_vacuum_pump_safety_caltech.pdf`
  - Source: https://safety.caltech.edu/documents/33922/Vacuum_Pump_Safety.pdf

## Notes

- File names were normalized to short, descriptive, source-tagged names for later ingestion.
- Some Princeton-hosted files were blocked by Cloudflare or returned 404 and were skipped.
