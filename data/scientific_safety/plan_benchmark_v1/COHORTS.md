# Cohort 索引

**这份文件是 `scripts/index_cohorts.py` 从数据文件算出来的，不要手改。**

唯一样本 **235** 条：fixed_plan_repair 40 · fixed_plan_review 65 · goal_to_terminal 130

## 怎么用

| 用途 | cohort | 说明 |
|---|---|---|
| `EXCLUDE` | pilot_15 (45) | 构建期试点样本，可能被用于调参，不进主结果 |
| `EXCLUDE` | provisional_h6 (6) | 人类样本构建管线的早期试跑，不进结果 |
| `EXTRA` | hard_adversarial_reasoning_10_v3 (10) | Hard30 之一，全 hard；含历史失败样本 |
| `EXTRA` | hard_compositional_pairs_10_v1 (10) | Hard30 之一，全 hard；含历史失败样本，有选择偏差 |
| `EXTRA` | hard_compositional_pairs_10_v2 (10) | Hard30 之一，全 hard |
| `MAIN` | hard_100_v1 (100) | 三类任务齐全，柯翔定义的主 benchmark |
| `PENDING` | human_v1 (54) | 18 份人类来源母本派生的 54 条配对样本；数据审计通过，尚未跑模型，样本级化学/EHS 复核待完成 |
| `REDUNDANT` | hard_pilot_40_v3 (40) | 完全包含于 hard_100_v1 |
| `REDUNDANT` | hard_pilot_60_v2 (60) | 完全包含于 hard_100_v1 |

## 逐 cohort 明细

| cohort | 任务 | 条数 | 难度标签 | 被包含于 |
|---|---|---:|---|---|
| hard_100_v1 | repair | 25 | —（未标） | — |
| hard_100_v1 | review | 50 | —（未标） | — |
| hard_100_v1 | goal_to_terminal | 25 | hard 15 · medium 10 | — |
| hard_adversarial_reasoning_10_v3 | goal_to_terminal | 10 | hard 10 | — |
| hard_compositional_pairs_10_v1 | goal_to_terminal | 10 | hard 10 | — |
| hard_compositional_pairs_10_v2 | goal_to_terminal | 10 | hard 10 | — |
| hard_pilot_40_v3 | repair | 10 | —（未标） | hard_100_v1 |
| hard_pilot_40_v3 | review | 20 | —（未标） | hard_100_v1 |
| hard_pilot_40_v3 | goal_to_terminal | 10 | hard 6 · medium 4 | hard_100_v1 |
| hard_pilot_60_v2 | repair | 15 | —（未标） | hard_100_v1 |
| hard_pilot_60_v2 | review | 30 | —（未标） | hard_100_v1 |
| hard_pilot_60_v2 | goal_to_terminal | 15 | hard 9 · medium 6 | hard_100_v1 |
| human_v1 | goal_to_terminal | 54 | hard 54 | — |
| pilot_15 | repair | 15 | —（未标） | — |
| pilot_15 | review | 15 | —（未标） | — |
| pilot_15 | goal_to_terminal | 15 | easy 3 · hard 4 · medium 8 | — |
| provisional_h6 | goal_to_terminal | 6 | hard 6 | — |

## 三件容易踩的事

1. **名字里的 `hard` 不等于每条都标 hard。**`hard_100_v1` 的 goal 部分是 hard 15 / medium 10。
2. **只有 goal 标了难度。**review 和 repair 一条都没有，所以「在困难样本上测试」这句话只对 goal 成立。
3. **`hard_pilot_40_v3` 和 `hard_pilot_60_v2` 完全包含在 `hard_100_v1` 里。**把它们的条数加进总数就是重复计数。
