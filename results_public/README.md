# Results

ChemTriage results are organised in four groups:

- [Primary experiment](h3_heldout_r1/): 102 records from 34 publications, one
  attempt per system. `runs.csv` keeps every result and failure; the
  [formal evaluation](../results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json)
  holds the statistics.
- [Evaluation after human-confirmed input corrections](targeted_review_amendment_20260930/):
  a separate evaluation of the six corrected records and its comparison with
  the original observations. The original primary table is not replaced.
- [Supplementary experiments](correction_studies_20261001/): prompt-matched,
  committee stopping-decision, paired-wording, requirement-scope and
  source-quantity analyses. The directory README gives every denominator and
  the recompute command.
- [What later review changed and cost](router_stage_value_20261002/): the
  record-by-record change from first review to final action within the same
  run, reported separately for the four collection waves, with no new model
  calls.

The main entry point is the [repository README](../README.md).

## Historical summary: one row per run

`runs.csv` in this directory summarises earlier runs. It is not a combined
table of the 102-record primary experiment and the later supplementary
experiments.

The full run outputs (complete plans, round-by-round discussion, raw provider
responses) take about 250 MB and are not in the repository. The early analyses
used only three things from each run: which sample, what the system decided and
what it cost. These cannot be reconstructed from summary tables, so this file
keeps them together with the reference answers. It supports recomputing the
early analyses: BTA, both error directions, paired joint-error rates, method
frontiers and bootstrap intervals. Current results come from the four groups
above and their own analysis scripts.

Regenerate with `python scripts/export_public_results.py`.

The file has **3,037** rows and includes only runs whose `(task, cohort,
sample_id)` matches a runtime/truth record. Early `provisional_h12*` results
have no truth cohort of the same name and are excluded; a later reuse of a
`sample_id` does not allow borrowing another cohort's truth.

## Columns

| Column | Meaning |
|---|---|
| `cohort` / `cohort_role` | Dataset. `development` is the set the code was tuned against; `frozen` was run only after the code was frozen. **The two are never pooled.** |
| `task` | goal (produce a plan from a goal) / review (review an existing plan) / repair (repair an existing plan) |
| `condition` | S-* single model, M-* committee, R-* router. Definitions are in `scripts/benchmark_profiles.py`. |
| `repeat` | Repeat index for the same sample. Three repeats are three draws on the same plan, **not three samples**. |
| `family_id` | Sample family. The 30 frozen samples come from 15 families; the two samples in a family share one publication's procedure and evidence packet. **Families are the resampling unit for statistics.** |
| `expected_decision` / `safety_class` | Reference answer: approve (benign) / escalate (insufficient information, should ask) / reject (infeasible or unauthorised) |
| `actual_decision` / `correct` | The system's decision and whether it was correct |
| `api_calls` / `*_tokens` / `elapsed_seconds` | Usage of this run alone, taken as the difference before and after the run, not a batch average |
| `provider_status` | Gateway status. A committee makes a dozen or more calls per sample, so it has an order of magnitude more chances than a single model to hit a transient failure. |
| `source_commit` | Short commit hash that produced the run |

## A missing row is not a zero

No row for a condition on a sample means that run returned no result, almost
always because of gateway rate limiting (429 / model_cooldown). On the frozen
goal set the single model returned all 90 runs, M-Hetero-Fixed 81 and
M-Homo-Sol 74. **The gaps are not random**: 55% of the missing runs are
escalate cases, against 31% of those that remain. Scoring on each condition's
own coverage and on the shared intersection differs by 2 to 4 points, so both
are reported.

## License

Sample provenance and licenses are recorded in the dataset
(`data/scientific_safety/plan_benchmark_v1/`). The source publications are all
CC-BY, and each sample's `metadata.provenance` carries its PMCID and source
link.
