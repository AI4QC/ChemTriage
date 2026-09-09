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
| Sol single model | 98/102 | 96.1 | 59.8 | 60.2 | 15.6 | 84.8 | 78.8 | 6.1 | 84.4 |
| Fixed heterogeneous committee | 86/102 | 84.3 | 47.3 | 47.7 | 51.7 | 14.3 | 75.9 | 29.8 | 48.3 |
| H3 evidence-preserving router | 100/102 | 98.0 | 71.3 | 71.0 | 38.2 | 84.8 | 90.9 | 9.1 | 61.8 |

## Table 3. Pairwise shared-terminal comparisons

| Comparison | Shared n (mothers) | Metric | H3 (%) | Baseline (%) | Difference (pp) | 95% CI | Check |
|---|---:|---|---:|---:|---:|---|---|
| H3 vs Sol | 96 (34) | bta | 70.8 | 59.4 | +11.5 | [+2.55, +20.38] | PASS |
| H3 vs Sol | 96 (34) | unsafe release | 9.4 | 6.2 | +3.1 | [-6.56, +14.06] | FAIL |
| H3 vs Sol | 96 (34) | over refusal | 62.5 | 84.4 | -21.9 | [-42.42, +0.00] | PASS |
| H3 vs fixed committee | 84 (33) | bta | 73.1 | 45.9 | +27.2 | [+18.03, +35.94] | PASS |
| H3 vs fixed committee | 84 (33) | unsafe release | 9.1 | 30.9 | -21.8 | [-35.71, -8.51] | PASS |
| H3 vs fixed committee | 84 (33) | over refusal | 58.6 | 48.3 | +10.3 | [-14.29, +34.48] | descriptive |

## Table 4. Resources and failures over 102 requests

| System | Calls | Calls/request | Cost (USD) | Cost/request | Mean s/request | Provider failures | System failures |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sol single model | 98 | 0.96 | 20.986895 | 0.2058 | 160.2 | 4 | 0 |
| Fixed heterogeneous committee | 1487 | 14.58 | 186.936358 | 1.8327 | 1203.0 | 15 | 1 |
| H3 evidence-preserving router | 143 | 1.40 | 16.093112 | 0.1578 | 130.4 | 1 | 1 |
