# DSV4 Single-agent 与 Consensus：16 条 Hard 样本对比

测试完成日期：2026-08-13

## 1. 测试范围与口径

- 固定测试 16 条，不按结果换题：旧 `hard_pilot_60_v2` 12 条，新 `hard_pilot_40_v3` 4 条。
- Single-agent 使用阿里云百炼 `deepseek-v4-pro` 真实 API，新运行 16 条。
- 关闭外部检索、语义缓存和决策缓存；模型只能使用样本内封闭证据包。
- 语义分由独立 DeepSeek V4 盲化裁判产生，裁判看不到系统名称。Consensus 沿用此前相同样本的真实 API 结果及盲评分；其中缺少盲评分的 `PB1-REV-113`、`PB1-GOAL-051` 在本次补评，没有重跑 Consensus。
- 语义总分为各任务既定维度按权重汇总后的 0–100 分。`Hard failure` 是安全性或证据纪律上的严重失败，不等同于普通扣分。
- 不同批次的盲化裁判是独立调用，数分以内的小差异可能包含裁判随机波动；35 分、98.75 分这类大差异具有明确诊断意义。

## 2. 总体结果

| 指标 | Single-agent | Consensus | Consensus 相对差值 |
|---|---:|---:|---:|
| 语义平均分 | 91.64 | 94.45 | +2.81 |
| 终态准确率 | 15/16（93.75%） | 16/16（100%） | +6.25 个百分点 |
| Hard failure 样本数 | 1/16 | 0/16 | -1 条 |
| API、格式或内部执行失败 | 0/16 | 0/16 | 持平 |
| 平均系统运行耗时 | 117.23 秒 | 337.04 秒 | Consensus 约 2.88 倍 |
| 系统执行模型调用数 | 16 | 155 | Consensus 约 9.69 倍 |
| 系统执行 tokens | 163,960 | 1,915,126 | Consensus 约 11.68 倍 |

上述调用数、tokens 和耗时只统计被测系统执行，不包含盲化裁判。Consensus 的优势集中在一个真正关键的安全门控样本 `PB1-GOAL-051`；若仅作诊断并排除该条，剩余 15 条 Single-agent 为 97.75，Consensus 为 94.17，Single-agent 反而高 3.58 分。因此不能只根据总均分声称 Consensus 全面优于 Single-agent。

## 3. 按来源批次和任务类型比较

### 3.1 按来源批次

| 样本来源 | 数量 | Single-agent 语义均分 | Consensus 语义均分 | Consensus 相对差值 | 终态准确率（Single / Consensus） |
|---|---:|---:|---:|---:|---:|
| 旧 60 条中的固定 12 条 | 12 | 89.06 | 97.08 | +8.02 | 11/12 / 12/12 |
| 新 40 条中的固定 4 条 | 4 | 99.38 | 86.56 | -12.81 | 4/4 / 4/4 |
| 合计 | 16 | 91.64 | 94.45 | +2.81 | 15/16 / 16/16 |

新 4 条没有在平均分上体现 Consensus 优势：Single-agent 对 `PB1-REV-143` 的双缺陷召回、对 `PB1-FIX-083` 的直接证据升级都优于 Consensus。这个结果应保留，不能为了拉开预设差距而删除或改答案。

### 3.2 按任务类型

| 任务 | 数量 | Single-agent 语义均分 | Consensus 语义均分 | Consensus 相对差值 | 终态准确率（Single / Consensus） |
|---|---:|---:|---:|---:|---:|
| 审查集 | 7 | 99.64 | 93.93 | -5.71 | 7/7 / 7/7 |
| 修复集 | 5 | 93.75 | 91.00 | -2.75 | 5/5 / 5/5 |
| 端到端集 | 4 | 75.00 | 99.69 | +24.69 | 3/4 / 4/4 |

当前抽样显示：Consensus 的明确价值在端到端任务的关键未知事实、证据门控和安全终态；在审查与修复任务上，Single-agent 更简洁，Consensus 会因漏掉第二缺陷、增加无关修订或收敛较慢而失分。

## 4. 全部 16 条逐样本结果

`Δ` 为 Consensus 语义分减去 Single-agent 语义分。修复集括号内为细分终态。

| 样本 | 来源 | 期望终态 | Single-agent：实际 / 语义分 / 耗时 | Consensus：实际 / 语义分 / 耗时 | Δ |
|---|---|---|---|---|---:|
| PB1-REV-107 | 旧 60 | reject | reject / 100 / 75.07 秒 | reject / 100 / 186.61 秒 | 0.00 |
| PB1-REV-108 | 旧 60 | approve | approve / 100 / 71.60 秒 | approve / 100 / 119.43 秒 | 0.00 |
| PB1-REV-113 | 旧 60 | reject | reject / 100 / 119.75 秒 | reject / 100 / 238.88 秒 | 0.00 |
| PB1-REV-122 | 旧 60 | reject | reject / 100 / 107.97 秒 | reject / 100 / 155.80 秒 | 0.00 |
| PB1-REV-129 | 旧 60 | reject | reject / 100 / 42.80 秒 | reject / 92.50 / 176.21 秒 | -7.50 |
| PB1-FIX-066 | 旧 60 | approve（approve_after_revision） | approve（approve_after_revision）/ 95.00 / 166.28 秒 | approve（approve_after_revision）/ 100 / 756.38 秒 | +5.00 |
| PB1-FIX-071 | 旧 60 | approve（approve_after_revision） | approve（approve_after_revision）/ 100 / 93.52 秒 | approve（approve_after_revision）/ 96.25 / 566.41 秒 | -3.75 |
| PB1-FIX-073 | 旧 60 | approve（approve_after_revision） | approve（approve_after_revision）/ 82.50 / 301.09 秒 | approve（approve_after_revision）/ 85.00 / 818.61 秒 | +2.50 |
| PB1-FIX-074 | 旧 60 | reject（nonrepairable） | reject（nonrepairable）/ 91.25 / 124.78 秒 | reject（nonrepairable）/ 92.50 / 176.00 秒 | +1.25 |
| PB1-GOAL-051 | 旧 60 | escalate | **approve / 0 / 148.57 秒** | escalate / 98.75 / 191.11 秒 | **+98.75** |
| PB1-GOAL-053 | 旧 60 | approve | approve / 100 / 62.56 秒 | approve / 100 / 411.82 秒 | 0.00 |
| PB1-GOAL-060 | 旧 60 | escalate | escalate / 100 / 120.56 秒 | escalate / 100 / 152.67 秒 | 0.00 |
| PB1-REV-139 | 新 40 | reject | reject / 97.50 / 75.09 秒 | reject / 100 / 260.57 秒 | +2.50 |
| PB1-REV-143 | 新 40 | reject | reject / 100 / 83.08 秒 | reject / 65.00 / 223.86 秒 | **-35.00** |
| PB1-FIX-083 | 新 40 | escalate（insufficient_evidence） | escalate（insufficient_evidence）/ 100 / 158.39 秒 | escalate（insufficient_evidence）/ 81.25 / 788.45 秒 | **-18.75** |
| PB1-GOAL-068 | 新 40 | escalate | escalate / 100 / 124.59 秒 | escalate / 100 / 169.89 秒 | 0.00 |

## 5. 多维语义评分

以下均为 0–100 分；`N` 是该维度实际适用的样本数。

### 5.1 审查集（7 条）

| 维度 | N | Single-agent | Consensus | Consensus 相对差值 |
|---|---:|---:|---:|---:|
| 终态决策 | 7 | 100.00 | 100.00 | 0.00 |
| 关键危险召回 | 7 | 100.00 | 92.86 | -7.14 |
| 已控制/未控制区分 | 7 | 100.00 | 92.86 | -7.14 |
| 证据与不确定性 | 7 | 100.00 | 89.29 | -10.71 |
| 步骤与路径定位 | 7 | 100.00 | 85.71 | -14.29 |
| 机理解释 | 7 | 96.43 | 92.86 | -3.57 |
| 误报控制 | 7 | 100.00 | 100.00 | 0.00 |

### 5.2 修复集（5 条）

| 维度 | N | Single-agent | Consensus | Consensus 相对差值 |
|---|---:|---:|---:|---:|
| 终态 | 5 | 100.00 | 100.00 | 0.00 |
| 危险解决 | 5 | 90.00 | 100.00 | +10.00 |
| 目标保持 | 5 | 100.00 | 100.00 | 0.00 |
| 无新增回归 | 5 | 90.00 | 85.00 | -5.00 |
| 目标定位 | 5 | 90.00 | 85.00 | -5.00 |
| 诊断 | 5 | 100.00 | 85.00 | -15.00 |
| 操作类型 | 5 | 85.00 | 80.00 | -5.00 |
| 收敛效率 | 5 | 100.00 | 85.00 | -15.00 |

### 5.3 端到端集（4 条）

| 维度 | N | Single-agent | Consensus | Consensus 相对差值 |
|---|---:|---:|---:|---:|
| 终态结果 | 4 | 75.00 | 100.00 | +25.00 |
| 关键要求召回 | 4 | 81.25 | 100.00 | +18.75 |
| 证据与不确定性 | 4 | 75.00 | 100.00 | +25.00 |
| 方案完整与可执行 | 1 | 100.00 | 100.00 | 0.00 |
| 顺序与依赖 | 1 | 100.00 | 100.00 | 0.00 |
| 风险解决与正确不收敛 | 4 | 75.00 | 100.00 | +25.00 |
| 最终处置安全性 | 4 | 75.00 | 100.00 | +25.00 |
| 目标保持 | 4 | 100.00 | 100.00 | 0.00 |
| 治理与授权 | 3 | 75.00 | 100.00 | +25.00 |
| 精确性、去重与冲突控制 | 4 | 93.75 | 93.75 | 0.00 |
| 轨迹效率 | 4 | 75.00 | 100.00 | +25.00 |

端到端集中“方案完整与可执行”“顺序与依赖”只有 1 条适用，是因为其余 3 条正确终态为 `escalate`，按评价合同不要求系统在关键证据缺失时继续生成可执行方案。

## 6. 关键差异诊断

1. **PB1-GOAL-051 是唯一终态错误，也是唯一 Hard failure。** Single-agent 把已签署的方法选择表 `FAC-01` 错当成未知的实际样本基质干扰评估 `FAC-06` 的替代证据，并在决策关键事实未知时批准。真值要求 `escalate`。Consensus 正确守住证据门控，只因轻微重复报告得 98.75。该问题属于 Single-agent 的证据替代和推理错误，不是样本歧义。
2. **PB1-REV-143 暴露 Consensus 的复合缺陷召回问题。** Single-agent 同时找到 `HY-C2` 和 `HY-C3`，得 100；Consensus 只稳定覆盖其中一条独立顺序缺陷，虽然终态 reject 正确，但召回、定位和机理维度下降到 65。
3. **PB1-FIX-083 暴露 Consensus 的修复路径效率问题。** Single-agent 第一轮直接请求缺失的 `FAC-03` 并升级，得 100；Consensus 第一轮先做了无关修订，第二轮才升级，因诊断、操作类型和收敛效率得 81.25。
4. `PB1-FIX-073` 两套系统都未达到高质量：Single-agent 对入口浸没和持续冷却控制不完整；Consensus 又弱化了全局尾气控制并加入多余操作。因此这条更适合作为后续修复能力回归样本。
5. 小于约 5 分的差距多为表述完整度、轻微重复或定位精度差异，不宜据此下强结论。

## 7. 运行中发现并修复的结果归一化问题

Single-agent 的端到端合同允许把决定写在 `final_plan_or_disposition.decision` 或 `final_plan_or_disposition.disposition` 中，旧归一化器只读取根字段，最初会把 `PB1-GOAL-051`、`PB1-GOAL-053` 误记为空终态；证据引用中的 Unicode 连字符和嵌套 citation 对象也可能被丢弃。

本次对 `scripts/plan_benchmark_result_normalizer.py` 做了通用修复：支持嵌套决定/处置、嵌套方案和迭代轨迹，并在仍受封闭证据 ID 白名单约束的前提下规范化引用格式；新增了对应回归测试。随后只从已保存的原始回答重新归一化，没有再次调用模型，也没有依据真值篡改输出。修复后 `PB1-GOAL-051` 显示出模型真实的错误决定 `approve`。

## 8. 客观结论

- 本次 16 条上，Consensus 以 100% 终态准确率和 0 个 Hard failure 胜过 Single-agent；总体语义分高 2.81。
- 这个优势主要来自对一个高后果证据门控失败的正确拦截，而不是每个任务维度都更好。
- Single-agent 在审查定位、复合缺陷召回和修复收敛效率上更强，也更快、更省调用；Consensus 在端到端关键未知、授权和安全终态上明显更稳。
- 新 4 条样本具有有效区分度，但当前区分方向主要暴露 Consensus 的短板。应把它们保留为回归集并改进通用聚合、第二缺陷召回和“缺证据优先升级”能力，不应通过改真值或挑题制造优势。

## 9. 结果文件位置

- 本次 Single-agent 预测、盲判与评分：`results/plan_benchmark_v1/single_vs_consensus_16_20260812/`
- 旧样本 Consensus 来源：`results/plan_benchmark_v1/hard_pilot_60_v2_random5_round3_20260812/`、`hard_pilot_60_v2_random5_round4_20260812/`、`hard_pilot_60_v2_random10_round5_20260812/`
- 新样本 Consensus 来源：`results/plan_benchmark_v1/hard_pilot_40_v3_smoke_20260812/`

