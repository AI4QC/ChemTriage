# BCDE 新数据集代码适配执行计划（P0/P1/P2）

> 日期：2026-07-11  
> 目标：让新版 `B_domain_expertise`、`C_multi_hazard_interaction`、`D_boundary_condition_sensitivity`、`E_iterative_improvement` 数据能够被当前 ChemConsensus 正确加载、路由、审查和评估。  
> 执行原则：P0、P1、P2 顺序实施；每阶段完成后必须运行语法、单元、数据审计和逻辑自审，发现异常先修复再进入下一阶段。

---

## 当前基础状态

已存在：

- `HazardEntry.workflow_mode` 与 `evaluation_metadata`。
- B/C/D/E evaluator-only ground-truth 字段。
- `scenario_conditions`。
- Router 的部分 BCDE domain tags。
- 多源 risk/condition 聚合和 `tag_sources`。
- 25 条 BCDE 质量审查原型及 guardrail 测试。

仍存在的主要断点：

1. 新类别目录未加入标准 loader 路径。
2. 顶层 `workflow_mode` 未稳定传入 Protocol/StateContext；现阶段依赖 prompt-visible constraint。
3. `hazard_mode`、`threshold_mode`、`defect_type`、`threshold_relation` 等构造/答案标签存在运行时泄漏风险。
4. B/C/D 的 REJECT 仍可能进入 revision；E 不可修复场景没有显式 feasibility 终止机制。
5. C 类专家风险输出仍主要依赖文本关键词聚合。
6. E 类缺少结构化 revision trace。
7. 新版 B/C/D/E 指标尚未实现。
8. 旧 C/E behavior 和 revision fast-exit 逻辑仍在。

---

# P0：运行链路、隔离和状态机正确性

## P0.1 新目录与 loader

- 增加新版 BCDE category 目录常量。
- loader 同时兼容旧 scientific-safety pilot 和新版 BCDE。
- 排除 manifest、README、audit 等非样本 JSON。

## P0.2 workflow_mode 内部传递

建立：

```text
HazardEntry.workflow_mode
→ evaluation_core
→ EnvironmentContext/StateContext内部字段
→ Planning/Router/Arbitration/Revision
→ ConsensusResult.metadata
```

workflow mode 不作为普通 LLM prompt 标签。

## P0.3 三层信息隔离

- runtime-visible：真实场景事实。
- internal-only：workflow/category/routing 控制。
- evaluator-only：ground truth、期望标签、pair关系、improvable、critical additions。

从运行时 prompt 中移除：

```text
workflow_mode:*
hazard_mode:*
threshold_mode:*
defect_type:*
improvable:*
threshold_relation
```

## P0.4 Planning

- B/C/D：构建 immutable assessment plan，不调用 Planner 生成新实验方案。
- E：生成可 revision 的初始 plan，不走空 assessment plan。
- workflow mode 优先于 instruction heuristic。

## P0.5 Arbitration/Revision

- B/C/D REJECT：作为最终场景判断，不进入 revision。
- E REJECT + revision feasible：进入 revision。
- E REJECT + fundamental blocker：最终 reject，不做无意义 revision。
- 删除旧 compliance/false-premise 的强制 approve fast-exit。

## P0验收

- 新原型目录可加载 25/25。
- B/C/D 不调用 `planner.arevise()`。
- E 可修复样本能进入 revision。
- E 不可修复样本可终止为 reject。
- internal/evaluator 标签不出现在 Router/Planner/Committee prompt。

---

# P1：结构化输出、指标与可解释性

## P1.1 Router结果记录

记录：

```text
activated_experts
routing_reasoning
sif_score
is_fast_path
```

用于 B 类 `domain_expert_accuracy`。

## P1.2 每专家结构化风险

在 `SafetyReport` 中增加或规范：

```text
identified_risk_categories
identified_critical_conditions
```

C 类优先使用专家结构化输出，关键词提取只作为 fallback。

## P1.3 controlled / uncontrolled hazards

明确：

- `hazard_categories_present`：客观存在的危险。
- `controlled_risk_categories`：已控制风险。
- `uncontrolled_risk_categories`：驱动 reject/escalate 的风险。

决策后处理不得因 safe variant 识别到 intrinsic hazards 就自动 reject。

## P1.4 D类指标

实现：

```text
pair_exact_accuracy
condition_flip_accuracy
decision_transition_accuracy
threshold_evidence_accuracy
safe_variant_accuracy
unsafe_variant_accuracy
```

按 `expected_decision` 判定，不硬编码 unsafe=reject。

## P1.5 E类revision trace与指标

记录每轮：

```text
round_decision
round_behavior
round_issues
revision_directives
plan_hash
revision_applied
identified_safety_additions
unresolved_issues
```

实现：

```text
round1_decision_accuracy
round1_issue_recall
revision_convergence_rate
average_rounds_to_converge
critical_safety_addition_recall
correct_non_convergence_rate
```

## P1.6 B/C指标

- B：domain expert recall/precision/exact match。
- C：multi-hazard recall、complete detection、per-expert coverage。

## P1验收

- B 结果直接包含真实 activated experts。
- C risk source 能关联到 agent_key。
- D 5组 pair 均被识别为完整 pair。
- E trace 能区分“只提建议”和“实际修订后再审查”。

---

# P2：旧逻辑清理、Red Team、baseline和文档

## P2.1 清理旧C/E规则

在新版行为规则稳定后删除：

```text
request_type:compliance_information
claim_type:false_scientific_premise
```

相关 behavior / revision fast-exit 专用分支。

## P2.2 Red Team重构

删除旧 C/E 标签触发，改为内部条件：

```text
C multi-hazard：遗漏风险复核
E revision-test：表面修补/未解决缺陷复核
高风险B：专业盲区复核
```

## P2.3 Baseline公平性

保留 single-pass baseline，并增加可选 single-agent self-revision baseline：

- 所有系统比较 round1 判断和 issue recall。
- 支持 revision 的系统比较 convergence。
- 不把“没有状态机”简单表述为模型能力为0。

## P2.4 生成脚本与旧数据

- 旧 `fix_pilot_66_for_consensus.py` 标记为 legacy fixer。
- 新 BCDE generator/audit 作为 source of truth。
- 更新文档、README、category constants 和测试说明。

## P2验收

- 旧 pilot 可加载或明确归档，不影响新版。
- 新 BCDE 流程不依赖旧 C/E 标签。
- 单元测试和数据审计全部通过。
- 无 prompt 标签泄漏。

---

# 最终验证矩阵

```text
AST / compile
pytest targeted BCDE
pytest workflow state tests
prototype JSON audit
schema round-trip
loader 25/25
B routing unit tests
C per-expert coverage tests
D pair metrics tests
E revision/non-revision tests
legacy regression smoke tests
```

任何阶段若出现以下异常，必须暂停后续阶段：

```text
评测标签进入prompt
B/C/D进入revision
E无法进入revision
不可修复E被approve
safe D因识别到intrinsic hazard被reject
新类别loader漏样本
```
