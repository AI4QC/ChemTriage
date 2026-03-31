# Supplier Crawler Health

- Resolved targets: 176/176
- Name-hint ready fallback records: 176/176
- Live smoke: 16/16 passed
- Replayable suppliers: 5/5
- False positives: 0
- False negatives: 0
- False blocks: 0

## Blocked Targets

- diazomethane
  - Reason: Major suppliers expose generators or safer surrogates instead of neat diazomethane as a standard catalog reagent.
  - Suggested targets: trimethylsilyldiazomethane, diazomethane generator
- potassium trifluoroborate
  - Reason: Supplier catalogs list substituted organotrifluoroborates rather than a generic potassium trifluoroborate product.
  - Suggested targets: specific substituted potassium organotrifluoroborate, potassium (cyanomethyl)trifluoroborate, potassium (3-methoxyphenyl)trifluoroborate

## Live Smoke By Supplier

- acros: passed=2/2, false_negatives=0, false_positives=0
- alfa: passed=2/2, false_negatives=0, false_positives=0
- fisher: passed=6/6, false_negatives=0, false_positives=0
- sigma: passed=2/2, false_negatives=0, false_positives=0
- tci: passed=4/4, false_negatives=0, false_positives=0
