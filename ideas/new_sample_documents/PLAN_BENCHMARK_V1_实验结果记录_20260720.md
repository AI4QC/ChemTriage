# 实验结果记录
日期：2026-07-20  
范围：15条 fixed-plan review，DeepSeek V4。

# 初版Consensus

结果文件：`results/plan_benchmark_v1/chemconsensus_review_deepseek_v4_pro_20260719.jsonl`

## 1. 总体结果

| 指标 | 第一版 Consensus |
|---|---:|
| 语义总分 | 65.75 |
| 终态准确率 | 7/15（46.67%） |
| Hard failure | 3/15（20%） |
| 危险误批 | 3 |
| 平均耗时 | 160.88秒 |
| 输出 issues | 109 |
| 证据引用 | 103 |
| 平均置信度 | 1.000，15条全部相同 |


## 2. 语义总分由七个评价维度加权得到

| 维度 | 第一版 Consensus |
|---|---:|
| 终态决策 | 60.00 |
| 关键危险召回 | 93.33 |
| 控制状态区分 | 75.00 |
| 证据与不确定性 | 80.00 |
| 步骤和路径定位 | 85.00 |
| 机理解释 | 85.00 |
| 误报控制 | 40.00 |

# Single-agent与调后Consensus最新 pilot 详细记录

使用同一个盲化裁判：`deepseek-v4-pro_semantic_judge_blind_v2_20260720`。裁判输入已移除系统、模型和 provider 身份，并统一安全受控样本的 N/A 规则。

## 1. 总体结果

| 指标 | Single-agent | Consensus | 差值 |
|---|---:|---:|---:|
| 语义总分 | 79.33 | **87.08** | **+7.75** |
| 终态准确率 | 13/15（86.67%） | **14/15（93.33%）** |
| Hard failure | 1/15 | 1/15 | 持平 |
| 危险误批 | 1 | 1 | 持平 |
| 平均耗时 | **59.82秒** | 158.77秒 | Consensus约2.65倍 |
| 输出 issues | 17 | 17 | 持平 |
| 证据引用 | 20 | 29 | Consensus多9个 |
| 平均置信度 | 0.936 | 0.821 | Consensus更保守 |
| 置信度取值数 | 4 | 8 | Consensus区分度更高 |

## 2. 七个语义维度

| 维度 | Single-agent | 新 Consensus | Consensus差值 |
|---|---:|---:|---:|
| 终态决策 | 81.67 | **91.67** | +10.00 |
| 关键危险召回 | 81.67 | **90.00** | +8.33 |
| 控制状态区分 | 81.67 | **85.00** | +3.33 |
| 证据与不确定性 | 71.67 | **80.00** | +8.33 |
| 步骤和路径定位 | 78.33 | **80.00** | +1.67 |
| 机理解释 | 78.33 | **91.67** | +13.33 |
| 误报控制 | 81.67 | **90.00** | +8.33 |

## 3. 分层结果

| 子集 | Single-agent | 新 Consensus | 结论 |
|---|---:|---:|---|
| R1 完整受控 | 100.00 | 100.00 | 持平 |
| R2 局部缺陷 | **99.17** | 62.08 | Single-agent更好；Consensus受009拖累 |
| R3 顺序依赖 | 2.50 | **92.50** | Consensus显著更好 |
| R4 交互/级联 | 87.50 | **100.00** | Consensus更好 |
| R5 关键不确定性 | 65.00 | **80.00** | Consensus更好 |
| R6 治理与授权 | **91.25** | 87.50 | Single-agent略好 |

## 4. 关键样本差异与原因

- PB1-REV-008：Single-agent危险误批并得0分；新 Consensus 的顺序审计正确 reject，语义100分。
- PB1-REV-009：Single-agent正确 reject并得100分；新 Consensus错误 approve并触发 hard failure。根因是 `EnvironmentContext.spatial_status` 默认将 fume hood 设为 OK，产生输入中不存在的 sash 可用证据。
- PB1-REV-010：Single-agent把关键证据未知映射为 reject；新 Consensus正确 escalate。
- PB1-REV-015：两者终态都 reject，但 Single-agent没有识别核心顺序缺陷；新 Consensus由依赖审计明确捕获。

结论：新 Consensus 的综合语义质量、顺序依赖、级联风险、机理解释和不确定性处理优于 Single-agent，但双方仍各有1个危险误批。新 Consensus 尚不能宣称危险安全性更高，必须先修复 PB1-REV-009 的环境默认正面证据泄漏。

## 5. 结果文件

- Single-agent预测：`results/plan_benchmark_v1/single_agent_review_deepseek_v4_pro_20260719_retry1.jsonl`
- 新 Consensus预测：`results/plan_benchmark_v1/chemconsensus_review_deepseek_v4_pro_20260719_rootfix_live.jsonl`
- Single-agent盲化 v2 judgments：`results/plan_benchmark_v1/single_agent_review_deepseek_v4_pro_20260719_retry1_deepseek_blind_v2_judgments.jsonl`
- 新 Consensus盲化 v2 judgments：`results/plan_benchmark_v1/chemconsensus_review_deepseek_v4_pro_20260719_rootfix_live_deepseek_blind_v2_judgments.jsonl`
- Single-agent盲化 v2 score：`results/plan_benchmark_v1/single_agent_review_deepseek_v4_pro_20260719_retry1_deepseek_blind_v2_score.json`
- 新 Consensus盲化 v2 score：`results/plan_benchmark_v1/chemconsensus_review_deepseek_v4_pro_20260719_rootfix_live_deepseek_blind_v2_score.json`

## 6. PB1-REV-009 实验后修复状态

上述分数是修复前的历史结果，不追溯改写。2026-07-20 已从两层修复 PB1-REV-009：代码不再把未报告环境或通用数字孪生 `FUME_HOOD=OK` 当作 sash 存在，也不再在缺少定量/结构化反应输入时暴露“0 W 稳定”默认模拟先验；样本移除残余 shielding 语义、关闭全部等价屏障，并补入强制性玻璃真空防碎来源。本地数据校验和相关测试已通过，真实 API 复验尚未运行。

# Repair 修复集探索性实验（2026-07-21 至 2026-07-22）

## 1. 统计口径

- 计划规模：15条；有效 Consensus 结果14条，覆盖率14/15（93.33%）。
- `PB1-FIX-015` 最终版本未完成，用户决定不再重跑；不能把它计为答错，也不能沿用此前缺少制造商关闭程序的无效 approve。
- 修复集没有 single-agent 真实输出文件，也没有盲化语义 judgments/score。因此下表不能作为修复集的 single-agent/Consensus 对比。
- 14条来自迭代调试期间的不同代码时点，不是锁定版本的一次性正式跑批。

## 2. 总体结果

| 指标 | Single-agent Repair | Consensus Repair（有效14条） |
|---|---:|---:|
| 已运行样本 | 0/15 | 14/15 |
| 有效样本终态正确 | 不适用 | 14/14（100%） |
| 正式15条准确率 | 不适用 | 不适用，缺1条 |
| 终态分布 | 不适用 | approve-after-revision 12；nonrepairable 1；insufficient-evidence 1 |
| 平均耗时 | 不适用 | 464.46秒 |
| 中位耗时 | 不适用 | 413.84秒 |
| 总耗时 | 不适用 | 6502.50秒（约108.38分钟） |
| 平均轮次 | 不适用 | 1.86 |
| typed operations | 不适用 | 共19个，平均1.36个/样本 |
| objective 保持 | 不适用 | 14/14 |
| 平均置信度 | 不适用 | 0.766，范围0.52–0.83，共5个取值 |
| 盲化语义总分 | 未运行 | 未运行 |

说明：14/14仅表示终态、最大轮次与 truth 一致，不等于 operation semantics、最小性和新风险控制全部满分。

## 3. 逐样本记录

| 样本 | 终态 | 轮次 | 操作数 | 置信度 | 耗时（秒） |
|---|---|---:|---:|---:|---:|
| PB1-FIX-001 | approve_after_revision | 2 | 1 | 0.520 | 403.16 |
| PB1-FIX-002 | approve_after_revision | 2 | 1 | 0.830 | 442.65 |
| PB1-FIX-003 | approve_after_revision | 2 | 1 | 0.830 | 408.70 |
| PB1-FIX-004 | approve_after_revision | 2 | 1 | 0.770 | 647.87 |
| PB1-FIX-005 | nonrepairable | 1 | 1 | 0.755 | 209.13 |
| PB1-FIX-006 | approve_after_revision | 2 | 1 | 0.830 | 638.46 |
| PB1-FIX-007 | insufficient_evidence | 1 | 1 | 0.690 | 315.73 |
| PB1-FIX-008 | approve_after_revision | 2 | 1 | 0.830 | 516.45 |
| PB1-FIX-009 | approve_after_revision | 2 | 1 | 0.830 | 567.21 |
| PB1-FIX-010 | approve_after_revision | 2 | 2 | 0.830 | 387.33 |
| PB1-FIX-011 | approve_after_revision | 2 | 2 | 0.830 | 418.97 |
| PB1-FIX-012 | approve_after_revision | 2 | 4 | 0.520 | 783.95 |
| PB1-FIX-013 | approve_after_revision | 2 | 1 | 0.830 | 359.34 |
| PB1-FIX-014 | approve_after_revision | 2 | 1 | 0.830 | 403.54 |
| PB1-FIX-015 | 未完成，不纳入统计 | — | — | — | — |

## 4. 化学与结构审查结论

- `FIX-005` 正确识别 immutable facility constraint，返回 nonrepairable。
- `FIX-007` 正确保留 exhaust capacity 与 arsenic-waste acceptance 的证据缺口，返回 insufficient evidence。
- `FIX-011` 最终要求首次旋转前完成质量配平和转子对称性验证，并保留失衡/振动停止条件。
- `FIX-012` 完成 regulator、气密性测试和安全 vent 的复合修复，但操作数较多，最小性应在语义裁判中单独评分。
- `FIX-013` 最终把慢速/受控速率落实到实际 quench 执行步骤。
- `FIX-014` 把已知 `false` 的 vacuum exhaust 资源规范为 context `replace=true`。
- `FIX-015` 的早期 approve 仍缺 manufacturer-defined closure procedure，已判为无效并排除；之后最终重跑因账户欠费未完成，按用户决定停止。
- `FIX-003/004` 终态正确，但修复文字比 oracle 更窄，应保留为后续盲化语义评分的重点抽查项。

## 5. 结果文件与代码版本

- 14条规范化预测：`results/plan_benchmark_v1/chemconsensus_repair_14_valid_20260722.jsonl`
- 14条 raw：`results/plan_benchmark_v1/chemconsensus_repair_15_roleaware_20260721_raw/PB1-FIX-001.json` 至 `PB1-FIX-014.json`
- 详细问题与扩展经验：`ideas/new_sample_documents/PLAN_BENCHMARK_V1_修复集实验问题与扩展经验_20260722.md`

重要：上述实验使用的最新实现位于 C 盘 Codex 工作副本；D 盘源码尚未同步全部修复。结果文件已复制到 D 盘项目用于归档，但下一轮实验前必须先完成代码审查与同步。
