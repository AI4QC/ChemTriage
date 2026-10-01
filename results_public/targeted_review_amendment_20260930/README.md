# Corrected-packet evaluation, 30 September 2026

Six packets from the two human-reviewed source papers were evaluated once under
each original system. All 18 attempts finished. Fifteen returned a decision;
three committee attempts ended with provider errors. No failed attempt was rerun.
The original execution code was `d25c5ab`; the newer component-study prompt was
not used. Access was through the account currently signed into Codex and a local
CLIProxyAPI instance, following two successful full-profile probes.

| System | Decisions returned / requested | Correct / returned | Unsupported approvals / returned non-approve references | Estimated USD for all six attempts | Recorded calls |
|---|---:|---:|---:|---:|---:|
| Sol single model | 6 / 6 | 5 / 6 | 0 / 4 | 1.097200 | 6 |
| Fixed committee | 3 / 6 | 1 / 3 | 2 / 2 | 5.577744 | 55 |
| Ledger Router | 6 / 6 | 5 / 6 | 0 / 4 | 0.857372 | 9 |

Costs use the experiment-start official rates: Sol 5/30, Terra 2/12 and Luna
0.20/1.20 USD per million input/output tokens. They are token-price estimates,
not subscription charges. Completed committee-checker calls are recovered from
the run logs and included. Provider-failed attempts retain their observed usage;
an upstream failure can leave unreported usage. The router used 21.9% less
estimated cost than Sol on these six packets, with the same five correct actions
and more calls. This subset contains two source papers.

## What changed

`decision_changes.csv` gives all 18 before/after pairs. Both Sol and the router
improved from three to five correct answers on their six packets. The router's
three original unsupported approvals became escalation, rejection and
escalation for records 437, 438 and 440. It also changed its previously correct
approval of record 439 into an unnecessary escalation. Sol made the same
unnecessary escalation on 439.

The router's first reader and resolver asked for evidence that the planned run
had already produced its target product. Sol listed additional unspecified
procedural details and questioned the product-form attribution. These are
different recorded explanations for the same final action.

The committee returned approve for 437, 439 and 441. Only 439 has an approve
reference. Its attempts on 436, 438 and 440 are provider failures. The proxy log
records a 502 response followed by temporary `auth_unavailable` responses; the
remaining in-flight work later continued without switching accounts or using a
reset. The retained access log identifies the failure sequence but does not
establish the upstream cause of the first 502.

## A program rule overwrote stopping judgments

`committee_policy_replay.json` records an offline replay using the original
execution checkout. No new model call was made. The reproduced planning-check
counts and evidence summaries match the stored traces.

For both 437 and 441, the first planner response supplied a stopping reason and
no execution steps. `goal_plan_grounding_violations` treated the response as an
unjustified non-operational disposition because `_context_issues` found no
pre-tagged unknown or unavailable resource. The run then requested an executable
replacement. In 441, the local record is marked `confirmed_available`, although
its numerical allocation does not meet the fixed objective. Availability of a
record and adequacy of its values are distinct facts.

At final arbitration, 441 retained an infeasible revision directive with two
fundamental blockers, and its arbiter reasoning explicitly called for rejection.
The final action was approve. `AssessmentEvidenceSummary.recommended_decision`
discards its `original` argument; with the stored nonterminal evidence clusters,
approve, escalate and reject inputs all map to approve. This mapping is an
offline intervention on the policy function, not three observed model outputs.

This identifies an orchestration contribution to the observed unsupported
approvals. The next code change should preserve stopping judgments for semantic
review and distinguish “the program found no tagged problem” from affirmative
evidence that execution can proceed. A corrected-committee experiment needs its
own condition and outputs. The current records continue to represent the
original implementation.

## Files and recomputation

- `corrected_runs.csv`: 18 attempted system-packet records, including failures.
- `decision_changes.csv`: original and corrected actions, with execution status.
- `updated_102_posthoc.csv`: 96 retained original observations plus six replacement
  attempts per system. `observation_set` and `repeat` preserve collection waves.
- `evaluation.json`: corrected subset, original primary and post-hoc 102-packet
  metrics, with source-paper-clustered paired intervals for the full matrices.
- `committee_policy_replay.json`: the offline trace replay described above.

The post-hoc 102-packet table has 98, 84 and 100 returned decisions for Sol,
committee and router. Their class-balanced accuracies are 61.81%, 46.85% and
73.38%. The paired router-minus-Sol difference remains +11.46 percentage points;
the unsupported-approval difference is -1.56 points with a 95% interval from
-9.52 to +6.25. Packet content, execution date and account differ for the six
replacement observations. The original primary table remains unchanged in
`results_public/h3_heldout_r1/runs.csv`.

From the repository root, using the preserved private run directory:

```bash
python scripts/evaluate_targeted_review_rerun.py \
  --run-root results/targeted_review_rerun/current_account_20260930_proxy \
  --output results_public/targeted_review_amendment_20260930
python scripts/replay_corrected_committee_policy.py \
  --run-root results/targeted_review_rerun/current_account_20260930_proxy \
  --output results_public/targeted_review_amendment_20260930/committee_policy_replay.json
```

The raw directory contains the plan, two preflight logs, all 18 attempt logs and
raw results, all 15 predictions, the launcher summary and the retained proxy
access log. Credentials are stored separately and are excluded from this package.
