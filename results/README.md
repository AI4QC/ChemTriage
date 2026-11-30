# Results

ChemTriage results are organised in five groups:

- [Primary experiment](primary/): 102 records from 34 publications, one
  attempt per system. `runs.csv` keeps every result and failure; the
  [formal evaluation](primary/formal_evaluation/heldout_r1_amended_evaluation.json)
  holds the statistics.
- [Evaluation after human-confirmed input corrections](corrected_inputs/):
  a separate evaluation of the six corrected records and its comparison with
  the original observations. The original primary table is not replaced.
- [Supplementary experiments](supplementary_studies/): prompt-matched,
  committee stopping-decision, paired-wording, requirement-scope and
  source-quantity analyses. The directory README gives every denominator and
  the recompute command.
- [What later review changed and cost](router_stage_analysis/): the
  record-by-record change from first review to final action within the same
  run, reported separately for the four collection waves, with no new model
  calls.
- [Numerical diagnostics](numerical_diagnostics/): per-review whole-plan
  decisions and isolated quantity-state judgments, with a count-recomputation
  script and explicit limitations.

The main entry point is the [repository README](../README.md).

The [raw archive](raw/) contains the supplementary experiment records used by
the recomputation scripts. Home-directory prefixes in the archive were replaced
with `/workspace/`; model outputs and other recorded content are retained.
Historical paths in other records may no longer resolve. Some raw primary runs
were not released and cannot be regenerated from this repository.

## License

Sample provenance and licenses are recorded in the dataset
(`data/scientific_safety/plan_benchmark_v1/`). The source publications are all
CC-BY, and each sample's `metadata.provenance` carries its PMCID and source
link.
