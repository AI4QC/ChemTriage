# Component comparisons collected on 1 October 2026

This directory keeps the supplementary comparisons separate from the original
102-record primary evaluation and the six corrected-input observations from
30 September. The source-publication group is the independent content unit.
The new comparisons use one attempt per configuration and record. All prices
are the official input/output token rates fixed at the start of the project:
Sol 5/30, Terra 2/12 and Luna 0.20/1.20 USD per million tokens.

## Prompt-matched development comparison

Ten development publications supply 30 records. Four conditions completed all
120 reviews, with no missing or failed decisions. The same requirement-ledger
instructions were used for the single Sol ledger, single Terra ledger and
router conditions. Submission order rotated across source-publication blocks.

| Condition | Correct / returned | Class-balanced accuracy | Unsupported approval | Supported plans held | Calls | Estimated USD, all 30 requests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sol, compact prompt | 25/30 | 83.3% | 2/20 | 2/10 | 30 | 6.001075 |
| Sol, ledger prompt | 29/30 | 96.7% | 0/20 | 1/10 | 30 | 5.237680 |
| Terra, ledger prompt | 29/30 | 96.7% | 0/20 | 1/10 | 30 | 1.866904 |
| Ledger Router | 29/30 | 96.7% | 0/20 | 1/10 | 40 | 3.516316 |

Router cost is 32.9% lower than ledger-prompt Sol and 88.4% higher than
ledger-prompt Terra. Equal aggregate accuracy includes different wrong records.
The compact-to-ledger Sol contrast changes instructions, output schema and
row-based action mapping together. Comparisons among the three ledger conditions
hold this review interface fixed and compare model tier and added review stages.
The ten-publication development comparison did not establish five-percentage-
point noninferiority in the paired intervals. These are component observations
on development data; they do not replace the primary held-out results.

`prompt_matched/evaluation.json` contains the full condition reports and paired
source-publication bootstrap contrasts. Its execution commit is `dbb43e8`.
The original plan and raw outputs are retained at the paths recorded in the
project's execution record. Only the evaluator's raw prompt-mode lookup was
corrected; no model observations were rerun to repair that analysis.

## Committee stopping-decision comparison

Four development publications supply 12 records. The original program and
the stopping-preserving repair each attempted every record once, using the same
model assignments, prompts and generation settings. Original execution commit:
`d25c5ab`; repaired execution commit: `dbb43e8`.

Both programs returned the same ten decisions. Provider filtering blocked the
other two records in both conditions (`PB1-GOAL-207` and `PB1-GOAL-208`). These
four failed attempts remain failures, with their observed usage retained.

| Program | Correct / returned | Class-balanced accuracy | Unsupported approval | Supported plans held | Completed calls, all requests | Estimated USD, all requests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 5/10 | 47.2% | 3/6 | 1/4 | 181 | 19.675859 |
| Stop-preserving repair | 6/10 | 63.9% | 1/6 | 3/4 | 168 | 12.781280 |

The paired accuracy difference is +16.7 percentage points (95% interval
-16.7 to +50.0). The repair reduces unsupported approval while increasing
unnecessary holds. It therefore corrects one observed decision-loss mechanism
and exposes the need to evaluate whether a retained gap is relevant to the
current run. With four source publications, these counts are descriptive.
Completed consistency-checker calls recovered from logs enter both cost totals.
Zero-token failed attempts enter the resource denominator.

`committee_pair/summary.json`, `per_sample.csv` and `failures.csv` retain the
condition counts, paired contrasts and recorded stopping judgments. Recompute
them with `scripts/evaluate_committee_repair_study.py` and the retained plan.

## Paired wording intervention

Twelve previously selected publications supply 36 records per wording. Only
the pivot description changes; the original human-confirmed references,
quantities, evidence roles, other records, goals and source claims stay fixed.
New prose received AI-assisted author fact review. All 288 attempts finished:
287 terminal decisions and one rewritten Terra-ledger normalization failure
citing an out-of-packet resource (`PB1-GOAL-422`). The failure is retained.

| Configuration | Original correct / returned | Revised correct / returned | Original BTA | Revised BTA |
| --- | ---: | ---: | ---: | ---: |
| Sol, compact | 22/36 | 22/36 | 61.1% | 61.1% |
| Terra, ledger | 23/36 | 24/35 | 63.9% | 69.4% |
| Sol, ledger | 21/36 | 26/36 | 58.3% | 72.2% |
| Ledger Router | 24/36 | 25/36 | 66.7% | 69.4% |

The paired Sol-ledger BTA change is +13.89 percentage points (nominal 95% interval
+2.78 to +27.78); router change is +2.78 (0.00 to +8.33). Compact Sol has four
corrections and four regressions. The text diagnostic remains high: 28/36
original and 30/36 revised, despite removal of the provenance phrase.

`wording_pair/` contains the evaluation, attempt statuses, paired changes,
failure, fixed rewrite inventory and text diagnostic. Recompute from the
retained plan with `scripts/evaluate_wording_comparison.py`.

## Temporal-scope development candidate and fixed-trace intervention

The candidate attempted all 30 development records, returning 29 decisions
with 28 correct; one provider refusal remained incomplete. Original and candidate
BTA were both 96.7%, with one unnecessary hold each and no unsupported approval.
Record 263 became correct while 245 acquired a false first-review escalation.
No scope-resolver call occurred in the new 263 run, so these fresh-response
changes do not isolate the routing effect. `router_scope/` records the
comparison against the already observed baseline; no baseline was rerun.

The fixed-trace intervention retained the old 263 verifier ledger, including
its request for a product/PXRD result before synthesis. One new Sol scope call
classified the finding as an expected post-run outcome. The same ledger then
mapped to approve. The call used 16,031 input and 354 output tokens, an estimated
USD 0.090775 under the frozen 5/30 rate card. `scope_fixed_trace/` preserves its
input, output and raw resolver record. This is a targeted development intervention.

## Published source-quantity sensitivity

The original Ge precursor publication itself reports GeCl4 as 25.03 g and
60 mmol in Section 4.2. At NIST's 214.45 g/mol, these quantities disagree.
No intended charge was guessed and no existing record or reference label was
replaced. The source PDF/XML are cached in the manuscript literature directory.

`source_quantity_sensitivity/summary.json` excludes its entire three-record
family. The 99-request/33-publication primary sensitivity has Sol, committee
and router BTA of 60.58%, 46.60% and 71.50%. The paired router-minus-Sol difference
is +10.75 points (95% interval +1.92 to +20.01), with all-request cost ratio
0.7440 (0.6494 to 0.8489). The wording sensitivity is recorded separately.
No new model evaluation or collaborator relabelling was required.

## Figure source

`figure_source.json` is written by `scripts/plot_jcim_correction_controls.py`.
The corresponding supplemental figure has PDF, SVG, PNG and native editable
PowerPoint outputs. Its two rows are separate interventions; each panel states
the appropriate counts and the caption identifies the sampling unit.

## Recompute without model requests

From this repository with its Python dependencies installed, run:

```bash
python scripts/recompute_correction_studies.py --output-root /path/to/new/recomputed-controls
```

The command reads the checked-in execution archive, maps its original machine
paths to a temporary extraction, and calls the same recorded-data evaluators.
It writes a new set of reports and compares every condition summary, error rate,
recorded cost, reported clustered interval and paired action change with the
release. It also repeats the fixed-trace merge and source-quantity sensitivity.
No model request or credential is needed. Original plans, raw records, labels,
predictions and failures are left unchanged. Saved raw/log paths are relative
to the archive contents, so they remain interpretable after the temporary
extraction is removed. An output directory must be new to retain earlier work.

The independent-directory acceptance run matched all six released analyses.
