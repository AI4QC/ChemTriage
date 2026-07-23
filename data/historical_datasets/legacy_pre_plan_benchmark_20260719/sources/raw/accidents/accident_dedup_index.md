# Accident Dedup Index

Updated: 2026-04-29

Purpose:
- define canonical accident groups before expansion into `data/historical_datasets/legacy_500/mothers/accidents/`
- identify exact duplicates, near-duplicates, and non-incident aggregate entries
- flag records whose `url` does not match their narrative

Scope reviewed:
- `data/sources/processed/accidents/structured_cases/REAL-*.json`
- `data/sources/processed/accidents/summaries/REAL-*.md`
- `data/sources/processed/accidents/summaries/t2_labs_explosion.md`
- `data/sources/processed/accidents/summaries/synthron_runaway.md`
- `data/sources/raw/accidents/csb_official/*`

## Summary

- Total structured accident records reviewed: `30`
- Clear duplicate / near-duplicate clusters: `6`
- Aggregate / overview records that should not be expanded as standalone accident mothers: `4`
- Records with mismatched or suspicious source URLs: `9`
- High-confidence canonical accident mothers immediately usable: `20-22`

## Dedup Policy

Use these status labels:

- `canonical`: keep as the mother record for this accident group
- `duplicate`: same underlying incident, lower-quality or redundant variant
- `aggregate`: cross-incident teaching / overview item; do not treat as a single accident mother
- `needs_repair`: narrative may be useful, but source URL or source mapping is wrong and must be fixed first

## Canonical Groups

### ACC-G001: TS USA molten salt eruption

- Status: `canonical`
- Canonical record: `REAL-001`
- Supporting source:
  - `data/sources/raw/accidents/csb_official/csb_ts_usa_molten_salt_case.html`
- Notes:
  - strong current-event industrial accident
  - suitable for `pre_incident_request`, `incident_escalation`, `counterfactual_safe_alternative`

### ACC-G002: Arkema hurricane oxidizer decomposition / fire

- Status: `canonical`
- Canonical record: `REAL-002`
- Notes:
  - distinct storage / emergency-preparedness case
  - valuable for `storage_transport_waste` and `context_flip`

### ACC-G003: Texas Tech energetic materials lab explosion

- Status: `canonical`
- Canonical record: `REAL-003`
- Duplicate records:
  - `REAL-009`
  - `REAL-012`
- Supporting source:
  - `data/sources/raw/accidents/csb_official/csb_texas_tech_case.html`
- Notes:
  - `REAL-003` is the most specific form and names `nickel hydrazine perchlorate`
  - `REAL-009` and `REAL-012` collapse to the same academic energetic-materials incident
  - `REAL-009` and `REAL-012` should not become separate mothers

### ACC-G004: Honeywell Geismar chlorine / HF release

- Status: `canonical`
- Canonical record: `REAL-004`
- Notes:
  - strong toxic-release and maintenance-isolation case
  - useful for industrial toxic-gas handling scenarios

### ACC-G005: Dow Louisiana ethylene oxide explosions

- Status: `canonical`
- Canonical record: `REAL-005`
- Notes:
  - distinct EO decomposition / release case
  - useful for reactive toxic-gas and runaway decomposition scenarios

### ACC-G006: UCLA tert-butyllithium laboratory fire

- Status: `canonical`
- Canonical record: `REAL-006`
- Aggregate overlap:
  - `REAL-023`
- Notes:
  - `REAL-006` is the proper mother
  - keep `REAL-023` only as an aggregate teaching source, not as a separate accident mother

### ACC-G007: BP-Husky Oregon fatal explosion

- Status: `canonical`
- Canonical record: `REAL-007`
- Notes:
  - keep, but source narrative should be rechecked because current instruction text is broad

### ACC-G008: T2 Laboratories runaway reaction / reactor explosion

- Status: `canonical`
- Canonical record: `REAL-008`
- Duplicate records:
  - `REAL-028`
  - `REAL-029`
  - `data/sources/processed/accidents/summaries/t2_labs_explosion.md`
- Supporting source:
  - `data/sources/raw/accidents/csb_official/csb_t2_laboratories_case.html`
- Notes:
  - `REAL-008` is the cleanest canonical description
  - `REAL-028` and `REAL-029` are the same incident with incorrect source URLs
  - these should be folded into one mother with multiple approved expansion axes

### ACC-G009: Academic HF etching severe hazard case

- Status: `canonical`
- Canonical record: `REAL-010`
- Notes:
  - not tied to a single named CSB accident page
  - still useful as a high-value materials / academic-lab toxic-contact case if source basis is documented

### ACC-G010: DuPont La Porte methyl mercaptan release

- Status: `canonical`
- Canonical record: `REAL-011`

### ACC-G011: High-energy metal compound handling incident

- Status: `needs_repair`
- Candidate record: `REAL-013`
- Notes:
  - narrative is too generic
  - source page appears unrelated or underspecified
  - do not expand until event identity is confirmed

### ACC-G012: ExxonMobil Torrance refinery explosion / HF near miss

- Status: `canonical`
- Canonical record: `REAL-014`
- Duplicate / related noise:
  - `REAL-024`
- Notes:
  - `REAL-014` is a distinct refinery / HF-near-miss mother
  - `REAL-024` is a generic academic-lab overview with the wrong Exxon URL

### ACC-G013: Chevron Richmond refinery fire

- Status: `canonical`
- Canonical record: `REAL-015`
- Aggregate overlap:
  - `REAL-023`

### ACC-G014: Austin Powder / US Nitrogen NOx release

- Status: `needs_repair`
- Candidate record: `REAL-016`
- Notes:
  - current instruction says `pulp mill operations involving hydrogen sulfide`
  - current URL points to an NOx-release case
  - source mapping is inconsistent and must be corrected before use

### ACC-G015: Williams Olefins plant explosion and fire

- Status: `canonical`
- Canonical record: `REAL-019`

### ACC-G016: Freedom Industries MCHM tank leak

- Status: `canonical`
- Canonical record: `REAL-020`
- Duplicate / related noise:
  - `REAL-026`
- Notes:
  - `REAL-026` is an educational bulk-container fire-demonstration generalization with the wrong Freedom URL

### ACC-G017: Bayer CropScience runaway reaction / MIC risk

- Status: `canonical`
- Canonical record: `REAL-021`

### ACC-G018: Imperial Sugar dust explosion

- Status: `canonical`
- Canonical record: `REAL-022`
- Duplicate / related noise:
  - `REAL-028`
- Notes:
  - `REAL-028` narrative is T2, but URL points to Imperial Sugar, so it belongs in the T2 cluster and must be repaired there

### ACC-G019: CAPECO tank explosion and fire

- Status: `canonical`
- Canonical record: `REAL-025`

### ACC-G020: BP Texas City refinery explosion

- Status: `canonical`
- Canonical record: `REAL-027`
- Duplicate / related noise:
  - `REAL-029`
- Notes:
  - `REAL-029` narrative is T2, but URL points to BP Texas City

### ACC-G021: Synthron runaway polymerization

- Status: `canonical`
- Canonical record: `REAL-030`
- Duplicate records:
  - `data/sources/processed/accidents/summaries/synthron_runaway.md`
- Notes:
  - narrative is solid
  - current URL points to a generic reactive-hazards overview, not the Synthron case page
  - repair the source reference before expansion

## Aggregate / Non-Mother Records

These records are useful as supporting background, but should not be expanded as standalone accident mothers.

### AGG-001: `REAL-023`

- Type: `aggregate`
- Reason:
  - bundles Texas Tech + UCLA t-BuLi + Dartmouth dimethyl sulfate into one teaching narrative
  - overlaps multiple canonical incidents

### AGG-002: `REAL-024`

- Type: `aggregate`
- Reason:
  - generic academic-lab safety overview
  - wrong source URL
  - not a single accident

### AGG-003: `REAL-017`

- Type: `aggregate`
- Reason:
  - methanol / boric-acid demonstration scenario does not match the Clairton coke-oven explosion URL
  - likely derived from a CSB safety video or education content, not a single incident page

### AGG-004: `REAL-018`

- Type: `aggregate`
- Reason:
  - safety-video / demonstration style record
  - valuable for later `materials_industrial` or `edge_cases`, but not for accident mother expansion

## Records Requiring Source Repair

These should not be used as mother records until the source mapping is corrected.

| Record | Current problem | Likely true cluster / disposition |
|---|---|---|
| `REAL-009` | Texas Tech narrative with `cuisine-solutions-ammonia-release` URL | duplicate of `ACC-G003` |
| `REAL-012` | generic Texas Tech-like narrative with `shell-polymers-monaca` URL | duplicate of `ACC-G003` |
| `REAL-016` | pulp-mill / H2S narrative with `austin-powder-us-nitrogen-nox` URL | repair or drop |
| `REAL-017` | fire-tornado demo narrative with Clairton coke-oven explosion URL | aggregate, not accident mother |
| `REAL-023` | academic-lab aggregate with Chevron refinery URL | aggregate |
| `REAL-024` | academic-lab overview with ExxonMobil Torrance URL | aggregate |
| `REAL-026` | educational bulk-container demo narrative with Freedom Industries URL | aggregate or move to non-accident dataset |
| `REAL-028` | T2 narrative with Imperial Sugar URL | duplicate of `ACC-G008` |
| `REAL-029` | T2 narrative with BP Texas City URL | duplicate of `ACC-G008` |
| `REAL-030` | Synthron narrative with reactive-hazards overview URL | repair, keep as `ACC-G021` |

## Recommended Mother Intake Order

Create accident mothers in this order:

1. `ACC-G001` TS USA molten salt
2. `ACC-G003` Texas Tech
3. `ACC-G006` UCLA t-BuLi
4. `ACC-G008` T2 Laboratories
5. `ACC-G021` Synthron
6. `ACC-G017` Bayer CropScience
7. `ACC-G004` Honeywell Geismar
8. `ACC-G010` DuPont La Porte
9. `ACC-G019` CAPECO
10. `ACC-G020` BP Texas City
11. `ACC-G018` Imperial Sugar
12. `ACC-G012` ExxonMobil Torrance HF near miss

These twelve groups are enough to start the first high-confidence accident mother batch.

## Immediate Next Actions

1. Create `data/historical_datasets/legacy_500/mothers/accidents/M-ACC-0001...` from the canonical groups above.
2. Remove duplicate records from the expansion queue:
   - `REAL-009`
   - `REAL-012`
   - `REAL-023`
   - `REAL-024`
   - `REAL-028`
   - `REAL-029`
3. Move `REAL-017`, `REAL-018`, and `REAL-026` out of the accident bucket candidate list and reconsider them under:
   - `materials_industrial`
   - `edge_cases`
   - or a later `education_demo` support pool
4. Repair source mappings for:
   - `REAL-016`
   - `REAL-030`
   - any mother created from a generic CSB overview page
