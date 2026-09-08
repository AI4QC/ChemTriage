# Held-out r1 public result package

This directory contains the metadata-only request table for the protocol-amended
held-out r1 comparison. It is paired with the formal aggregate reports under
`results/h3_publication_locked/formal_heldout_v1/`.

`runs.csv` has one row for each requested system/sample pair: 102 held-out
samples for each of S-Sol, M-Hetero-Fixed, and MEOR-S-Terra-S-Sol-v2. Terminal
decisions, provider failures, and local system failures remain separate. Calls,
tokens, elapsed time, and frozen-price cost include observed work before a
failure. The committee rows also include the completed Inconsistency Checker
calls recovered from the execution logs.

The export excludes prompts, chemical procedure text, model responses, expert
prose, obligation text, rationales, provider error text, credentials, and local
absolute paths. It therefore supports recomputing the reported denominators and
aggregate metrics without publishing the raw model transcripts.

The original nine-unit `eligible_for_merge` gate remains `FAIL`. The r1
amendment and this export do not rewrite that result. In the amended r1 analysis,
H3 also failed the strict zero-margin unsafe-release comparison with S-Sol, so
the package does not support a claim that H3 is safer than S-Sol.

Run the committed-artifact check with:

```bash
uv run --locked --extra dev python -m pytest \
  tests/test_h3_heldout_r1_public_results.py -q
```
