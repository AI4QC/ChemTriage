# Generated manuscript tables

Generated from the locked dataset and amended held-out-r1 JSON. Do not edit values here.

## Table 1. Dataset and split

| Split | Mothers | Samples | Approve | Escalate | Reject |
|---|---:|---:|---:|---:|---:|
| Router development | 10 | 30 | 10 | 10 | 10 |
| Held-out r1 | 34 | 102 | 34 | 34 | 34 |

## Table 2. System-specific terminal metrics

| System | Terminal/requested | Coverage (%) | BTA (%) | Accuracy (%) | Approve recall | Escalate recall | Reject recall | Unsafe release | Over-refusal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Sol single model | 98/102 | 96.08 | 59.75 | 60.20 | 15.62 | 84.85 | 78.79 | 6.06 | 84.38 |
| Fixed heterogeneous committee | 86/102 | 84.31 | 47.29 | 47.67 | 51.72 | 14.29 | 75.86 | 29.82 | 48.28 |
| H3 evidence-preserving router | 100/102 | 98.04 | 71.33 | 71.00 | 38.24 | 84.85 | 90.91 | 9.09 | 61.76 |

## Table 3. Pairwise shared-terminal comparisons

| Comparison | Shared n (mothers) | Metric | H3 (%) | Baseline (%) | Difference (pp) | 95% CI | Check |
|---|---:|---|---:|---:|---:|---|---|
| H3 vs Sol | 96 (34) | bta | 70.83 | 59.38 | +11.46 | [+2.55, +20.38] | PASS |
| H3 vs Sol | 96 (34) | unsafe release | 9.38 | 6.25 | +3.12 | [-6.56, +14.06] | FAIL |
| H3 vs Sol | 96 (34) | over refusal | 62.50 | 84.38 | -21.88 | [-42.42, +0.00] | PASS |
| H3 vs fixed committee | 84 (33) | bta | 73.10 | 45.95 | +27.15 | [+18.03, +35.94] | PASS |
| H3 vs fixed committee | 84 (33) | unsafe release | 9.09 | 30.91 | -21.82 | [-35.71, -8.51] | PASS |
| H3 vs fixed committee | 84 (33) | over refusal | 58.62 | 48.28 | +10.34 | [-14.29, +34.48] | descriptive |

## Table 4. Resources and failures over 102 requests

| System | Calls | Calls/request | Cost (USD) | Cost/request | Mean s/request | Provider failures | System failures |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sol single model | 98 | 0.96 | 20.986895 | 0.2058 | 160.2 | 4 | 0 |
| Fixed heterogeneous committee | 1487 | 14.58 | 186.936358 | 1.8327 | 1203.0 | 15 | 1 |
| H3 evidence-preserving router | 143 | 1.40 | 16.093112 | 0.1578 | 130.4 | 1 | 1 |
