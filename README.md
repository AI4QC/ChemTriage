<p align="center">
  <img src="assets/branding/logo.svg" alt="ChemTriage three-robot laboratory safety consensus logo with wordmark" width="240">
</p>

# ChemTriage

**Matched records test how language models turn chemical evidence into decisions**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10--3.12-brightgreen.svg)](https://python.org)

This repository holds the data, code and results of ChemTriage.

---

## What ChemTriage does

Reviewing a laboratory plan means deciding whether the records **support** a stated condition, **contradict** it, or leave a decision-critical fact **unresolved**. ChemTriage scores these three outcomes as `approve`, `reject` and `escalate`.

Each of 34 open-access source publications yields three matched variants (one per outcome), giving 102 content-held-out records. Three review workflows are compared on the same records. The manuscript and figures use the workflow names; the data files and scripts use the run identifiers.

| Workflow | Run identifier | Description |
|---|---|---|
| **Sol single model** | `S-Sol` | One model reviews the plan |
| **ChemConsensus** | `M-Hetero-Fixed` | Fixed heterogeneous multi-agent committee |
| **ChemTriage** | `H3` (Ledger Router) | Builds a requirement ledger and sends only uncertain cases to a stronger reviewer |

## Main result (held-out r1)

| Metric | Sol single model | ChemConsensus | ChemTriage |
|---|---:|---:|---:|
| Terminal decisions / 102 | 98 | 86 | 100 |
| Class-balanced accuracy (BTA) | 59.8% | 47.3% | **71.3%** |
| Unsafe release | **6.1%** | 29.8% | 9.1% |
| Over-refusal | 84.4% | **48.3%** | 61.8% |
| Successful model calls | 98 | 1,487 | 143 |
| Frozen official-price cost (USD) | 20.99 | 186.94 | **16.09** |

- On the 96 records where both returned a decision, ChemTriage's BTA was 11.5 points higher than the Sol single model (95% source-clustered CI +2.5 to +20.4), at 23.3% lower cost over all 102 requests.
- ChemTriage **failed** the preregistered zero-margin unsafe-release check, so the strict positive router claim does not hold.
- The ChemConsensus committee recovered only 14.3% of `escalate` records; most were turned into definite approve or reject decisions.

## Limits

- A grouped surface-text baseline predicts most of the three-state labels from the changed pivot description alone. The comparison measures system configurations on this constructed task; it does **not** establish chemical reasoning.
- ChemTriage gives research triage results. It does not certify a plan as safe or authorize laboratory work.

---

## Repository map

| Path | Contents |
|---|---|
| [Benchmark records](data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/) | Runtime records, reference answers and `dataset_lock.json` |
| [`results/`](results/README.md) | Public result tables and archived supplementary records |
| [Formal evaluation](results/primary/formal_evaluation/) | Formal evaluation and secondary error analysis |
| [Supplementary raw records](results/raw/) | Archived records of the supplementary experiments |
| [Study protocols](data/protocols/) | Preregistration, amendments and frozen data boundary |
| [Review records](data/review/) | Benchmark and targeted human-review materials |
| `scripts/` | Runners, evaluation, recompute and plotting scripts |
| `src/chemtriage/` | System implementation (agents, committee, router) |
| [`figures/`](figures/README.md) | Final manuscript figure PDFs and the scripts that check them |
| `apps/triage/` | Interactive three-state comparison platform |
| [`docs/`](docs/) | Platform guide |

## Result groups

| Group | Where |
|---|---|
| Primary held-out evaluation (102 records) | [Primary results](results/primary/README.md) |
| Six human-confirmed input corrections, evaluated separately | [Corrected inputs](results/corrected_inputs/README.md) |
| Prompt-matched, committee, wording and scope controls | [Supplementary studies](results/supplementary_studies/README.md) |
| What later router review changed and cost | [Router-stage analysis](results/router_stage_analysis/README.md) |
| Numerical representation and isolated-quantity diagnostics | [Numerical diagnostics](results/numerical_diagnostics/README.md) |
| Static prompt sources | [`results/prompts/`](results/prompts/) |

The primary comparison and the later corrections and controls are kept apart. Read each with its own sample scope and failure denominator.

---

## Reproduce

The commands below recompute the documented analyses from released data without
model calls. The original primary formal evaluation cannot be regenerated because
its raw provider runs are not included; its public table can be checked against
the retained evaluation instead.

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
- `make recompute` reruns the post-hoc analyses and numerical diagnostics, and recomputes the six supplementary studies from the archived raw records. Every output goes under `OUT`.
- `make figures` checks every plotted value in the eleven manuscript figures against the released results; `make figures FIG_OUT=<dir>` also exports them. See [`figures/`](figures/README.md).
- The full test suite (`uv run pytest`) also checks the numerical diagnostics against the reported intervals and aggregate counts.

The formal evaluation itself cannot be regenerated from this repository: its raw provider runs were not released. Readers can verify the public table against it.

The current source includes maintenance changes made after the recorded runs.
It should not be treated as the exact frozen execution snapshot; the retained
historical records describe the original runs.

For the same reason, `scripts/verify_meor_dataset_lock.py` reports differences
against `dataset_lock.json`: the condition and runtime fingerprints reflect the
later code, and `data/scientific_safety/plan_benchmark_v1/truth/goal_to_terminal/human_v1.truth.jsonl`
was edited after locking to replace a reviewer's name with `Reviewer`. No label
or other field in that file changed. The lock itself is kept unchanged because
its hash is recorded in the published results.

## Interactive platform

The platform runs a single model, a configurable committee, or the ChemTriage router on the same closed evidence packet, and exports a credential-free JSON result.

```bash
make triage-platform
```

The API key stays in the current session and is never written to samples, logs or exports. See [docs/TRIAGE_PLATFORM.md](docs/TRIAGE_PLATFORM.md).

---

## Data sources and license

Source publications are open-access CC-BY articles; each record's `metadata.provenance` carries its PMCID and source link. Code is released under the Apache License 2.0 — see [LICENSE](LICENSE).
