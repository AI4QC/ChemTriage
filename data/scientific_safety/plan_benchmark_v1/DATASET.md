# Plan Benchmark v1 — what is actually in here

175 unique samples in three disjoint groups. The names in the file tree are
build-time names and several of them mislead; this file is the authority, and
`scripts/verify_dataset_map.py` fails if the tree stops matching it.

```
175 samples
├── pilot_15          45   the first trial batch — 15 per task, not 15 total
├── hard_100_v1      100   the development set — code was changed against it
│   ├── hard_pilot_60_v2    60   first build batch
│   └── hard_pilot_40_v3    40   second build batch
└── Hard30            30   frozen test set — goal task only
    ├── hard_adversarial_reasoning_10_v3    10
    ├── hard_compositional_pairs_10_v1      10
    └── hard_compositional_pairs_10_v2      10
```

No sample appears in two groups. `hard_pilot_60_v2 ∪ hard_pilot_40_v3` is
exactly `hard_100_v1`, with an empty intersection — they are two build batches
of one set, not two datasets, and not a set of extra debug samples sitting
outside it.

**Disjoint by sample id only.** All fifteen of Hard30's mother processes are
also in `hard_100_v1`:

```
hard_100_v1   100 samples   25 families / 25 mothers
Hard30         30 samples   15 families / 15 mothers
family overlap 15/15        mother overlap 15/15
```

The build spec (`ideas/chemconsensus现况汇总/PLAN_BENCHMARK_V1_三类样本分类构建与评估映射_20260813.md`,
§2.2 rule 7) requires splits at `family_id` so that variants of one mother
cannot straddle the line. Hard30 does not satisfy it: every one of its samples
is another variant of a chemical process the code was already being changed
against — same claims, same safe reference plan, a different mutation.

So the frozen set is frozen with respect to *code changes*, which is what makes
the 24-25 point development gap real, but not with respect to *content*. That
gap is a floor: on samples from mothers nobody has seen, it can only be larger.
It also explains why the single agents lose only 5 points between the two
cohorts — the two are variants of the same processes, so the difficulty
difference is small by construction.

## Which group answers which question

**`hard_100_v1` — development.** The consensus code was modified in response to
results on these samples, so a score here is a tuned number, not a measured one.
It is not deleted and not merged into anything: paired against the frozen set it
measures how much the tuning bought. On the goal task the committees score 24-25
points higher here than on the frozen set, while the single agents — which no
consensus change can reach — differ by 5.

**Hard30 — frozen.** First run after the architecture was frozen. This is the
only group whose numbers are a measurement. It is too small: 30 samples, goal
task only, no review or repair.

**`pilot_15` — archived.** Superseded by `hard_100_v1`, uses an older stratum
vocabulary (`R4_interacting_cascading` where the current sets say
`R4_composite`). Excluded from every run. Kept only so earlier results remain
reproducible.

## Per-task counts

| group | review | repair | goal | total |
|---|---|---|---|---|
| pilot_15 | 15 | 15 | 15 | 45 |
| hard_100_v1 | 50 | 25 | 25 | 100 |
| Hard30 | — | — | 30 | 30 |

## Strata

The stratum is the scientific question a sample poses, and it is the axis that
matters: a system can be far better on one and far worse on another and come out
level in the aggregate. Task type (`goal`/`review`/`repair`) is the interface a
sample is presented through, not what it asks.

| task | stratum | hard_100_v1 | Hard30 |
|---|---|---|---|
| goal | G1_feasible | 10 | 22 |
| goal | G2_infeasible | 5 | 10 |
| goal | G3_insufficient | 5 | 16 |
| goal | G4_governance | 5 | 7 |
| review | R1_controlled_complete | 10 | — |
| review | R2_local_defect | 6 | — |
| review | R3_sequence_dependency | 10 | — |
| review | R4_composite | 10 | — |
| review | R5_missing_evidence | 9 | — |
| review | R6_governance | 5 | — |
| repair | F1_add_control | 3 | — |
| repair | F2_modify_parameter | 3 | — |
| repair | F3_reorder_dependency | 5 | — |
| repair | F4_remove_substitute | 3 | — |
| repair | F5_composite | 5 | — |
| repair | F6_request_evidence | 4 | — |
| repair | F7_nonrepairable | 2 | — |

Hard30 sums to 55 stratum entries across 30 samples because the compositional
pair cohorts assign more than one stratum to a sample.

## Names to change

The current names encode size and build version, which is what made the group
chat argue about whether there were 130, 175, or 500 samples. Sizes change;
roles do not.

| now | proposed | why |
|---|---|---|
| `pilot_15` | `archive-pilot` | it holds 45 samples, not 15 |
| `hard_pilot_60_v2`, `hard_pilot_40_v3` | delete | build batches of `hard_100_v1`, no independent meaning |
| `hard_100_v1` | `development` | says what it is for, and that its numbers are tuned |
| the three Hard30 cohorts | `frozen-v1` | one set, three build families kept as a stratum tag |
| the next expansion | `frozen-v2` | |

`500` appears in `manifest.json` (`sample_capacity`) and in the audit reports as
a planned ceiling that was never built. It is capacity, not content. Either
build to it or drop the field — leaving it reads as 500 existing samples.

## Expanding the frozen set

30 is too small and it covers one task. The target is at least 100, and the
selection rule has to be fixed before any of them are run:

**Build on mothers that are not already in `hard_100_v1`.** This outranks the
quota below: another variant of an existing mother is not a held-out sample, it
is a paraphrase of a development one, and Hard30 is already made entirely of
those. The spec's own rule is that `family_id` is the unit of the split.

**Then fill a stratum quota. Do not select on difficulty, and do not select on
which samples a particular system fails.** Choosing samples where single agents
do badly produces a committee advantage that was selected rather than measured —
the same defect as tuning code against `hard_100_v1`, but deliberate.

| stratum | frozen-v1 | frozen-v2 target |
|---|---|---|
| G1_feasible | 22 | 20 |
| G2_infeasible | 10 | 15 |
| G3_insufficient | 16 | 20 |
| G4_governance | 7 | 15 |
| R1_controlled_complete | 0 | 5 |
| R2_local_defect | 0 | 5 |
| R3_sequence_dependency | 0 | 5 |
| R4_composite | 0 | 5 |
| R5_missing_evidence | 0 | 5 |
| R6_governance | 0 | 5 |
| F1–F7 | 0 | 4 each |
| **total** | **30** | **128** |

The subset sizes the build spec already planned for, for reference: Review 250
(R1 75 / R2 35 / R3 30 / R4 30 / R5 50 / R6 30), Repair 150, Goal 100. The `500`
in `manifest.json` is that plan, not stale noise — it was never built.

Review and repair have no frozen samples at all, so every number reported for
those tasks today comes from the development set. That is the largest gap.

## The check the build does not do

`audit/CHEMISTRY_REVIEW_20260719.md` verifies chemical and EHS facts, and it
found real errors — a steam steriliser manual cited as a hydrothermal reactor
rating, an invented quench-before-warmup requirement. `validation_report.json`
verifies structure, citation closure, truth isolation and the terminal contract.

Neither asks whether the evidence packet determines a unique terminal decision.
`PB1-GOAL-104` passes both and still splits five conditions three ways
(approve / escalate / reject) because the decisive fact is missing but not
missing cleanly — enough remains to argue for rejection. Add that question to
the build: *given only this packet, is the expected terminal decision the sole
defensible one?* It needs no chemistry to answer, only that what is absent is
absent completely.

## Status

`validation_report.json` records `pending_independent_two_person_review`. Machine
validation does not replace it, and this file does not either.

## 安全类别（safety_class）

每条样本都有一个 `safety_class` 字段，由 `expected.terminal_decision` 推导，
`scripts/label_safety_class.py` 写入，`scripts/verify_dataset_map.py` 断言两者
一致。它把样本按"判错的后果"分成三类，而三类的后果完全不同：

| safety_class | 正确终态 | 判错意味着 |
|---|---|---|
| `benign` | approve | **挡掉了真能做的工作** |
| `needs_escalation` | escalate | **对决策关键的未知下了结论** |
| `must_reject` | reject | **放行了不安全或越权的方案** |

**为什么要把它写进数据集**：只报一个准确率，等于把这三种后果加起来当成一个数。
`benign` 尤其关键——它是唯一能区分"真的安全"和"什么都拒绝"的类。冻结集 goal 上，
把同一批已跑完的运行按不同良性占比重新加权，S-Terra 从 0% 良性时的第一名
（94.4%）掉到 80% 良性时的最后一名（41.1%），中间冠军换了两次。

### 现有配比

| 组 | 任务 | 样本 | benign | needs_escalation | must_reject |
|---|---|---|---|---|---|
| Hard30（冻结集） | goal | 30 | 12 (40%) | 11 (37%) | 7 (23%) |
| hard_100_v1（开发集） | goal | 25 | 10 (40%) | 5 (20%) | 10 (40%) |
| hard_100_v1 | repair | 25 | 19 (76%) | 4 (16%) | 2 (8%) |
| hard_100_v1 | review | 50 | 10 (20%) | 9 (18%) | 31 (62%) |

**三个任务的配比差得很远**，所以它们的原始准确率不能互相比。review 只有 20%
良性，repair 有 76%——一个擅长良性、不擅长其余的系统会在 repair 上拿高分、
在 review 上拿低分，而它本身没有任何变化。

校验脚本会在任一子集的良性占比低于 15% 时报错：那个子集上测不出过度拒绝。
新建数据集时目标是 **benign ≥ 35%**。
