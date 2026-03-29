# OpenClaw Supplier Capture Prototype

## Goal

Use a real browser agent to collect supplier product data for a small pilot set,
then convert the captured output into normalized JSON records for ChemConsensus.

This prototype is **not** designed for unattended bulk crawling. It is designed
for low-volume, reviewable capture with evidence attached to every record.

## Pilot Scope

Start with the 10 reagents listed in
[openclaw_sigma_pilot_reagents.txt](/Users/nagato/workspace/ChemConsensus/docs/openclaw_sigma_pilot_reagents.txt).

Supplier target for prototype:
- Sigma-Aldrich

## Agent Task Prompt

Use this as the browser-agent prompt template.

```text
Task: Capture structured supplier product data for one reagent from Sigma-Aldrich.

Input reagent: {{REAGENT_NAME}}

Rules:
1. Use a normal browser session.
2. Search Sigma-Aldrich for the reagent name.
3. Choose the most relevant product page for the exact reagent, not a kit or unrelated derivative.
4. Extract only fields that are visible on the page or linked SDS page.
5. If a field is missing, use null instead of guessing.
6. If product identity is ambiguous, set needs_review=true.
7. If the page is blocked, challenged, or unavailable, stop and return an error object instead of retrying aggressively.
8. Keep evidence_text short and factual.

Return exactly one JSON object with this schema:
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "product_title": "Acetone, ACS reagent, >=99.5%",
  "product_code": "270725",
  "cas_number": "67-64-1",
  "purity": "ACS reagent, >=99.5%",
  "grade": "ACS reagent",
  "package_sizes": ["100 mL", "1 L"],
  "offers": [
    {"package_size": "100 mL", "price": "27.40", "currency": "USD"},
    {"package_size": "1 L", "price": "66.50", "currency": "USD"}
  ],
  "unit_price": "27.40",
  "currency": "USD",
  "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/270725",
  "ghs_hazard_codes": ["H225", "H319", "H336"],
  "signal_word": "Danger",
  "storage_temp": "room temperature",
  "commercially_available": true,
  "needs_review": false,
  "capture_confidence": 0.92,
  "evidence_text": "Page shows catalog 270725, CAS 67-64-1, ACS reagent >=99.5%, and visible hazard labels H225 H319 H336.",
  "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "captured_at": "2026-03-29T18:00:00Z"
}
```

## Error Object

If the page is blocked or no reliable product match is found, return:

```json
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "product_title": null,
  "product_code": null,
  "cas_number": null,
  "purity": null,
  "grade": null,
  "package_sizes": [],
  "offers": [],
  "unit_price": null,
  "currency": null,
  "product_url": "https://www.sigmaaldrich.com/",
  "sds_url": null,
  "ghs_hazard_codes": [],
  "signal_word": null,
  "storage_temp": null,
  "commercially_available": null,
  "needs_review": true,
  "capture_confidence": 0.0,
  "evidence_text": "Blocked by challenge page before product details were visible.",
  "evidence_url": "https://www.sigmaaldrich.com/",
  "captured_at": "2026-03-29T18:00:00Z"
}
```

## Processing Command

If the browser agent writes newline-delimited JSON to `captures/sigma_pilot.jsonl`,
run:

```bash
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/supplier_sds_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

## Review Rules

- Any record with `needs_review=true` must be checked manually before large-scale use.
- Any record missing `product_code` or `cas_number` should be treated as low-trust.
- Do not treat this prototype as a bulk crawler until the first 10-record batch is reviewed.
