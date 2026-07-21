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

# Single-agent与调后Consensus最新pliot详细记录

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
