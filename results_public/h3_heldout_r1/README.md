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

## Post-hoc approve/escalate discrimination

`escalation_discrimination_posthoc.json` is a separate secondary analysis of
the terminal rows in `runs.csv`. It reports the escalate rate on truth-escalate
and truth-approve records, their difference (Youden's J), and 95% percentile
intervals from 10,000 source-paper-mother bootstrap draws. Reject-truth records
are removed before the bootstrap cluster population is formed. H3, S-Sol, and
M-Hetero-Fixed contribute 67, 65, and 57 boundary-terminal records from 34, 33,
and 33 informative mothers, respectively.

H3 and S-Sol share 96 terminal records across all three truth classes. The
paired J comparison uses the 64 truth-approve or truth-escalate records among
them (32 per class) from 33 informative mothers. The H3-minus-Sol J difference
is +18.8 percentage points with a 95% interval of -3.1 to +41.5. The point
estimate favors H3; the direct interval includes zero.

Regenerate the JSON and figure with:

```bash
uv run --locked --extra paper python scripts/analyze_escalation_discrimination.py \
  --json-out results_public/h3_heldout_r1/escalation_discrimination_posthoc.json
uv run --locked --extra paper python scripts/plot_escalation_discrimination.py
```

This analysis does not modify the frozen primary evaluator or its result.

Run the committed-artifact check with:

```bash
uv run --locked --extra dev python -m pytest \
  tests/test_h3_heldout_r1_public_results.py -q
```
