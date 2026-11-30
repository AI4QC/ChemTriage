# What later router review changed and cost

This analysis reads existing records and compares the retained first-review
action with the final action within the same router run. No model was called
again, and no input or reference answer was changed. The four collection waves
are reported separately. The two wording versions reuse the same twelve
publications and are not pooled as independent source samples.

## Records with both a first-review and a final action

| Wave | Paired records | First review correct | Final correct | Corrected | Made wrong |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original primary experiment | 99 | 70 | 71 | 5 | 4 |
| Development control | 30 | 30 | 29 | 0 | 1 |
| Wording control: original | 36 | 24 | 24 | 0 | 0 |
| Wording control: rewritten | 36 | 24 | 25 | 2 | 1 |

The primary experiment still has 102 requests and 100 final actions. One final
action has no pairable first review, and two requests have no final action. The
three records without a first review are kept separately. The paired BTA of
71.1% to 72.2% uses a different denominator from the complete router's 71.3%
over 100 final actions. The overall metrics in the original primary table are
not replaced.

The development control's 30/30 is the router's internal first review. The
independently sampled Terra-ledger baseline remains 29/30; the two cannot be
merged into one run or substituted for each other.

## Paired records that actually received later review

| Wave | Paired reviewed records | Corrected | Action unchanged | Made wrong | Extra calls, all requests | Extra estimated cost (USD) | Share of wave cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original primary experiment | 37 | 5 | 28 | 4 | stage split not retained | stage split not retained | stage split not retained |
| Development control | 10 | 0 | 9 | 1 | 10 | 1.652820 | 47.0% |
| Original wording | 9 | 0 | 9 | 0 | 9 | 2.137460 | 41.2% |
| Rewritten wording | 9 | 2 | 6 | 1 | 10 | 2.371225 | 43.6% |

"Action unchanged" covers both records that were already correct and records
that stayed wrong. Of the nine reviewed original-wording records, three stayed
correct and six stayed wrong. Extra calls include the Sol review and any
requirement-scope resolution that was actually called. Cost uses the original
official input/output token prices over all requests; it is not a subscription
bill. The primary public request table has no per-stage token counts, so stage
costs are left blank rather than inferred from call counts.

## Excluding the source with a quantity problem

Both corrections in the rewritten wave are in H515: record 454 changed from
escalate to approve and 455 from approve to escalate. Applying the H515
whole-source exclusion rule from the 1 October source-quantity sensitivity
analysis, with all original labels kept, the rewritten wave has 33 records
left: 23 correct at first review and 22 at the final action. Among its seven
paired reviewed records there are no corrections and one made wrong. The
original wording also has 33 records left, with 21 correct at both first review
and final action. Full and exclusion results are stored side by side; the
latter does not replace the former.

So the action-correction benefit in this wave is concentrated in one source.
This does not invalidate that publication's human reference answers, and it
does not tell us what later review does on other publications. The paired
first-review/final analysis describes the marginal change in actions; it does
not measure evidence verification or other benefits that leave the action
unchanged.

## Files and recomputation

- `per_record.csv`: staged actions, error changes, retained calls and costs,
  and the original archive member location for all 204 router requests.
- `summary.json`: per-wave denominators, paired action changes, cost split and
  the whole-source exclusion result.

From the repository root:

```bash
python scripts/analyze_router_stage_value.py
```

This reads only the released CSV, the reference answers and the retained raw
archive, then writes this directory's derived reports. The manuscript shows these
transitions in Figure 7; `make figures` checks that figure against
`summary.json`. This is a post-hoc descriptive
analysis: paired action changes within one technical run cannot replace
repeated runs or confirmation on new sources.
