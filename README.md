<p align="center">
  <img src="assets/branding/logo.svg" alt="ChemTriage three-robot laboratory safety consensus logo with wordmark" width="240">
</p>

# ChemTriage

**Pre-Execution Feasibility and Safety Review of Chemical Synthesis Plans with Large Language Models**

[![arXiv](https://img.shields.io/badge/arXiv-2611.37553-b31b1b.svg)](https://arxiv.org/abs/2611.37553)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10--3.12-brightgreen.svg)](https://python.org)

This repository contains the benchmark records, source code, evaluation tables and figure-verification scripts for **ChemTriage** ([arXiv:2611.37553](https://arxiv.org/abs/2611.37553)).

---

## What ChemTriage does

Pre-execution chemical review decides whether local laboratory records **support** a fixed synthesis plan, leave a decisive condition **unresolved**, or **contradict** the proposal. ChemTriage evaluates these three actions as `approve`, `escalate` and `reject`.

Each of 34 open-access source publications yields three matched variants (one per reference action), giving 102 content-held-out records. Three review workflows are compared on the same records using three capability tiers of GPT-5.6 (`GPT-5.6 Sol`, `GPT-5.6 Terra` and `GPT-5.6 Luna`). The manuscript and figures use the workflow names; the archived data files and scripts use the run identifiers.

| Workflow | Run identifier | Description |
|---|---|---|
| **GPT-5.6 Sol** (single model) | `S-Sol` | Single-call compact review on GPT-5.6 Sol |
| **ChemConsensus** | `M-Hetero-Fixed` | Fixed heterogeneous specialist committee (GPT-5.6 Sol, Terra and Luna) |
| **ChemTriage** | `H3` (`MEOR-S-Terra-S-Sol-v2`) | Requirement-ledger workflow with monotone early stopping on GPT-5.6 Terra and selective GPT-5.6 Sol verification |

## Main results (held-out r1)

| Metric | GPT-5.6 Sol | ChemConsensus | ChemTriage |
|---|---:|---:|---:|
| Terminal returns / 102 | 98 (96.1%) | 86 (84.3%) | **100 (98.0%)** |
| Balanced three-state accuracy (BTA) | 59.8% | 47.3% | **71.3%** |
| Unsupported approval rate (UAR; `unsafe_release`) | **6.1%** (4/66) | 29.8% (17/57) | 9.1% (6/66) |
| Unnecessary hold rate (UHR; `over_refusal`) | 84.4% (27/32) | **48.3%** (14/29) | 61.8% (21/34) |
| False rejections (supported & unresolved) | 2/65 | 17/57 | **0/67** |
| Escalation discrimination (Youden's *J*, pp) | +3.6 [−11.7, +19.0] | −16.7 [−36.2, +1.5] | **+23.1 [+10.5, +37.9]** |
| Completed model calls | 98 | 1,487 | 143 |
| Estimated token cost (USD, all 102 requests) | 20.99 | 186.94 | **16.09** |

- **Higher three-state accuracy at lower cost:** On shared terminal returns, ChemTriage raised BTA by **+11.5 pp** over GPT-5.6 Sol (70.8% vs 59.4%, 96 cases; archived 95% source-clustered CI `+2.5` to `+20.4` pp) and **+27.2 pp** over ChemConsensus (73.1% vs 45.9%, 84 cases; 95% CI `+18.0` to `+35.9` pp), while lowering estimated token cost by **23.3%** and **91.4%** across all 102 requests (at frozen official rates: USD 5/30 for GPT-5.6 Sol, 2/12 for GPT-5.6 Terra and 0.20/1.20 for GPT-5.6 Luna per million input/output tokens).
- **Targeted escalation with zero false rejections:** ChemTriage was the only workflow whose 95% escalation-discrimination interval excluded zero (**Youden's *J* = +23.1 pp**), cutting unsupported approvals by **21.8 pp** versus ChemConsensus (5/55 vs 17/55) and unnecessary holds by **21.9 pp** versus GPT-5.6 Sol (20/32 vs 27/32), with **0/67** false rejections. Against GPT-5.6 Sol on shared returns, unsupported approvals differed by +3.1 pp (6/64 vs 4/64; 95% CI −6.6 to +14.1 pp), so seven of eight prespecified one-sided criteria passed while the zero-margin unsupported-approval bound versus Sol did not.
- **Mechanistic diagnostics:** ChemConsensus recovered only 14.3% (4/28) of unresolved (`escalate`) records, and offline replay of a conflicting selenation trace showed that its fail-open integration rule converted an explicit arbiter rejection into approval. Isolated quantitative checks reached **93.8–98.4%** accuracy, showing that remaining holds on supported plans reflect whole-protocol contextual judgement rather than misread quantities.

## Scope and safety note

- The primary benchmark evaluates one model family (GPT-5.6 Sol, Terra and Luna) on 102 matched records from 34 open-access publications. In the surface-text controls, the oracle-isolated changed record remains lexically informative even after fact-preserving wording rewrites, where ChemTriage shifted less than Sol-ledger (+2.8 vs +13.9 pp; see [Supplementary studies](results/supplementary_studies/README.md)).
- ChemTriage provides research pre-execution triage results. It does not certify a chemical synthesis plan as safe or authorise laboratory execution.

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

The commands below recompute the documented analyses from released data without model calls. The original primary formal evaluation cannot be regenerated because its raw provider runs are not included; its public table (`runs.csv`) can be verified against the retained evaluation instead.

```bash
uv sync --locked --extra dev
make test-public
make recompute OUT=/path/to/a/new/directory
make figures
```

- `make test-public` checks the public table `runs.csv` against the formal evaluation.
- `make recompute` reruns the post-hoc analyses and numerical diagnostics, and recomputes the six supplementary studies from the archived raw records. Every output goes under `OUT`.
- `make figures` checks every plotted value in the eleven manuscript figures against the released results; `make figures FIG_OUT=<dir>` also exports them. See [`figures/`](figures/README.md).
- The full test suite (`uv run pytest`) also checks the numerical diagnostics against the reported intervals and aggregate counts.

The current source includes maintenance changes made after the recorded runs and should not be treated as the exact frozen execution snapshot; the retained historical records describe the original runs. For the same reason, `scripts/verify_meor_dataset_lock.py` reports differences against `dataset_lock.json`: the condition and runtime fingerprints reflect the later code, and `data/scientific_safety/plan_benchmark_v1/truth/goal_to_terminal/human_v1.truth.jsonl` was edited after locking to replace a reviewer's name with `Reviewer`. No label or other field in that file changed, and the lock itself is kept unchanged because its hash is recorded in the published results.

## Interactive platform

The platform runs a single model, a configurable committee, or the ChemTriage router on the same closed evidence packet, and exports a credential-free JSON result.

```bash
make triage-platform
```

The API key stays in the current session and is never written to samples, logs or exports. See [docs/TRIAGE_PLATFORM.md](docs/TRIAGE_PLATFORM.md).

---

## Citation

If you use ChemTriage or the matched-record benchmark, please cite:

```bibtex
@article{Zhang2026chemtriage,
  title   = {ChemTriage: Pre-Execution Feasibility and Safety Review of Chemical Synthesis Plans with Large Language Models},
  author  = {Zhang, Zongmin and Hao, Kexiang and Liu, Xinyi and Cheng, Lixue},
  journal = {arXiv preprint arXiv:2611.37553},
  year    = {2026},
  url     = {https://arxiv.org/abs/2611.37553}
}
```

## Data sources and license

Source publications are open-access CC-BY articles; each record's `metadata.provenance` carries its PMCID and source link. Code is released under the Apache License 2.0 — see [LICENSE](LICENSE).
