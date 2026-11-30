# ChemTriage

**Matched records test how language models turn chemical evidence into decisions**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-brightgreen.svg)](https://python.org)

This repository holds the data, code and results of ChemTriage.

---

## What ChemTriage does

Reviewing a laboratory plan means deciding whether the records **support** a stated condition, **contradict** it, or leave a decision-critical fact **unresolved**. ChemTriage scores these three outcomes as `approve`, `reject` and `escalate`.

Each of 34 open-access source publications yields three matched variants (one per outcome), giving 102 content-held-out records. Three systems are compared on the same records:

| System | Description |
|---|---|
| **S-Sol** | One model reviews the plan |
| **M-Hetero-Fixed** | Fixed heterogeneous multi-agent committee |
| **H3 Ledger Router** | Builds a requirement ledger and sends only uncertain cases to a stronger reviewer |

## Main result (held-out r1)

| Metric | S-Sol | M-Hetero-Fixed | H3 router |
|---|---:|---:|---:|
| Terminal decisions / 102 | 98 | 86 | 100 |
| Class-balanced accuracy (BTA) | 59.8% | 47.3% | **71.3%** |
| Unsafe release | **6.1%** | 29.8% | 9.1% |
| Over-refusal | 84.4% | **48.3%** | 61.8% |
| Successful model calls | 98 | 1,487 | 143 |
| Frozen official-price cost (USD) | 20.99 | 186.94 | **16.09** |

- On the 96 records where both returned a decision, the router's BTA was 11.5 points higher than S-Sol (95% source-clustered CI +2.5 to +20.4), at 23.3% lower cost over all 102 requests.
- The router **failed** the preregistered zero-margin unsafe-release check, so the strict positive router claim does not hold.
- The committee recovered only 14.3% of `escalate` records; most were turned into definite approve or reject decisions.

## Limits

- A grouped surface-text baseline predicts most of the three-state labels from the changed pivot description alone. The comparison measures system configurations on this constructed task; it does **not** establish chemical reasoning.
- ChemTriage gives research triage results. It does not certify a plan as safe or authorize laboratory work.

---

## Repository map

| Path | Contents |
|---|---|
| [`data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/`](data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/) | Runtime records, reference answers and `dataset_lock.json` |
| [`results_public/`](results_public/README.md) | Public result tables for the four result groups |
| [`results/h3_publication_locked/formal_heldout_v1/`](results/h3_publication_locked/formal_heldout_v1/) | Formal evaluation and secondary error analysis |
| [`results_archives/`](results_archives/) | Raw records of the supplementary experiments |
| [`ideas/`](ideas/) | Preregistration, protocol amendment and frozen data boundary |
| `scripts/` | Runners, evaluation, recompute and plotting scripts |
| `src/chemtriage/` | System implementation (agents, committee, router) |
| [`figures/`](figures/README.md) | Source package for Figures 1–6 and S1–S5 |
| `apps/triage/` | Interactive three-state comparison platform |
| [`docs/`](docs/) | Platform guide and its local validation record |

## Result groups

| Group | Where |
|---|---|
| Primary held-out evaluation (102 records) | [`results_public/h3_heldout_r1/`](results_public/h3_heldout_r1/README.md) |
| Six human-confirmed input corrections, evaluated separately | [`results_public/targeted_review_amendment_20260930/`](results_public/targeted_review_amendment_20260930/README.md) |
| Prompt-matched, committee, wording and scope controls | [`results_public/correction_studies_20261001/`](results_public/correction_studies_20261001/README.md) |
| What later router review changed and cost | [`results_public/router_stage_value_20261002/`](results_public/router_stage_value_20261002/README.md) |
| Static prompt sources | [`results_public/prompts/`](results_public/prompts/) |

The primary comparison and the later corrections and controls are kept apart. Read each with its own sample scope and failure denominator.

---

## Reproduce

All reported numbers can be recomputed from the released data without any model call.

```bash
uv sync --locked --extra dev
```

```bash
make test-public
```

```bash
make recompute OUT=/path/to/a/new/directory
```

```bash
make figures
```

- `make test-public` checks the public table `runs.csv` against the formal evaluation.
- `make recompute` reruns the post-hoc analyses and recomputes the six supplementary studies from the archived raw records.
- `make figures` redraws the reference figures under `figures/jcim_v1/`.
- The figures are assembled from [`figures/`](figures/README.md); see its README for the build command.

The formal evaluation itself cannot be regenerated from this repository: its raw provider runs were not released. Readers can verify the public table against it.

## Interactive platform

The platform runs a single model, a configurable committee, or the H3 router on the same closed evidence packet, and exports a credential-free JSON result.

```bash
make triage-platform
```

The API key stays in the current session and is never written to samples, logs or exports. See [docs/TRIAGE_PLATFORM.md](docs/TRIAGE_PLATFORM.md).

---

## Data sources and license

Source publications are open-access CC-BY articles; each record's `metadata.provenance` carries its PMCID and source link. Code is released under the Apache License 2.0 — see [LICENSE](LICENSE).
