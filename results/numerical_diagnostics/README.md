# Numerical diagnostics

The two tables are the archived decision tables accompanying the current
manuscript. `whole_plan_decisions.csv` contains 384 terminal reviews: two
workflows, 64 records and three technical repeats. `quantity_states.csv`
contains 128 isolated judgments: two models and 64 records. The eight source
publications, not records or technical repeats, are the independent clusters.

From the repository root, recompute the per-group counts, balanced accuracies,
repeat instability, isolated-state matches and paired approval differences
without model calls:

```sh
python scripts/analyze_numerical_diagnostics.py --output /path/to/summary.json
```

The script enumerates the complete eight-source paired bootstrap distribution
and reports exact discrete percentile intervals. These reproduce the SI's
displayed intervals at one decimal place, but are an independent calculation,
not a replay of its 10,000 random draws. The tables do not contain the full
textual inputs, model rationales or numerical substitutions; the text-classifier
diagnostic and verification of the 66 substituted occurrences require additional
records or analysis provenance.
