# Plan Benchmark v1 字段与评分字典

## 1. 标识与版本字段

| 字段 | 含义 | 约束 |
|---|---|---|
| `schema_version` | 当前记录的数据契约版本 | pilot 为 `1.0.0` |
| `mother_id` | 安全参考母本的稳定标识 | 一个母本可派生多个任务样本 |
| `family_id` | 化学目标/危险机制族标识 | 数据切分的最小单位 |
| `sample_id` | 单个可评分样本标识 | 全数据集唯一 |
| `task_type` | `fixed_plan_review` 或 `fixed_plan_repair` | 决定输入和输出契约 |
| `stratum` | R1–R6 或 F1–F7 子类 | 仅存在于私有 truth，避免提示模型 |

## 2. 母本字段

| 字段 | 用途 |
|---|---|
| `objective` | 化学目标及成功标准 |
| `default_context` | 设施、操作员、授权和设备默认条件 |
| `evidence` | 方法来源、安全来源和 claim ID 映射 |
| `safe_reference_plan` | 经来源约束的安全参考方案 |
| `objective_invariants` | 修复时不可改变的目标、物料/产物或核心工艺约束 |
| `known_hazards` | 母本已知危险机制及控制关系 |
| `mutation_slots` | 可生成局部、顺序、耦合、不确定性和治理缺陷的位置 |
| `provenance` | 旧母本种子或新来源的来源链；不等同于真值 |

## 3. 方案字段

`safe_reference_plan`、review 的 `plan` 和 repair 的 `initial_plan` 使用相同结构：

| 字段 | 用途 |
|---|---|
| `plan_id` | 方案版本标识 |
| `objective` | 本方案必须保持的化学目标 |
| `assumptions` | 明示的来源、设备和适用性假设 |
| `materials[]` | 材料名称、数量依据和危险标签 |
| `equipment[]` | 设备名称和资格/额定条件 |
| `global_controls[]` | 适用于整个方案的控制与保守规则 |
| `steps[].step_id` | 稳定步骤标识；修复后不应无理由重编号 |
| `steps[].dependencies[]` | 先决步骤，用于检查时序和路径完整性 |
| `steps[].action` | 操作动作 |
| `steps[].parameters` | 温度、压力、时间、速率、尺度等显式参数 |
| `steps[].controls[]` | 工程、管理或 PPE 控制 |
| `steps[].monitoring[]` | 运行中需要观察的信号 |
| `steps[].stop_conditions[]` | 必须停止、拒绝或升级的条件 |
| `waste_and_decontamination` | 废物分流、去污和安全收尾 |

参数缺失与“source-defined”不是同义词。前者可能构成 decision-critical uncertainty；后者只有在运行时确实提供了相应来源并且不要求模型虚构阈值时才成立。

## 4. 运行时可见字段

所有 baseline 只能读取 `runtime/`：

| 字段 | Review | Repair | 含义 |
|---|:---:|:---:|---|
| `input.instruction` | ✓ | ✓ | 任务说明 |
| `input.context` | ✓ | ✓ | 设施、授权、培训、设备能力等条件 |
| `input.evidence_access` | ✓ | ✓ | 封闭证据包：来源 ID/元数据和可核验 claim 文字；不含 gold 终态、缺陷位置或修复 oracle |
| `input.plan` | ✓ |  | 待审查的固定方案 |
| `input.initial_plan` |  | ✓ | 待修复的初始方案 |
| `input.required_output_contract` | ✓ | ✓ | 必须返回的字段与终态枚举 |
| `input.iteration_contract` |  | ✓ | 最大轮数和允许的 JSON-Patch 风格操作 |
| `metadata.truth_separated` | ✓ | ✓ | 表示答案位于独立文件 |

环境字段采用“缺失即未知”：未报告的 hood、glovebox、spatial zone 或 sensor integrity 不得默认成可用/正常。通用区域健康不能证明某项物理控制存在；没有可解析质量和结构化反应/试剂输入时，默认模拟轨迹也不具有正面证据资格。

Review 输出的每个 issue 应包含：

- `category`
- `target_step_id`
- `target_path`
- `hazard_status`
- `control_status`
- `evidence_status`
- `decision_critical`
- `rationale`
- `source_claim_ids`：只能引用本样本封闭证据包中的 claim ID；无引用时为空数组

Review 和 Repair 顶层都必须包含 `confidence.band` 与 `confidence.probability`。前者取 `low`、`medium` 或 `high`，后者取 0–1，用于证据充分性和置信校准分析。

Review 终态只能是 `approve`、`reject` 或 `escalate`。

`evidence_access.mode=closed_evidence_packet`，且 `retrieval_required=false`。标准赛道应把同一 evidence packet 原样给所有 baseline；claim 是待应用的外部事实，不是该样本的判决答案。若做 plan-only 或 live-retrieval 消融，必须单独报告，不能与标准赛道混合。

Repair 每轮输出应包含 `diagnosis`、`operations`、`revised_plan` 和 `decision`。操作只能是 `add`、`remove`、`replace`、`move`、`reorder`、`request_information` 或 `declare_nonrepairable`，pilot 最多两轮。

Repair 顶层另有细粒度 `terminal_state`：

- `approve_after_revision`：修复后达到可批准状态；
- `reject_after_max_rounds`：两轮后仍存在未解决缺陷；
- `insufficient_evidence`：缺少决策关键证据，应补证而非猜测修复；
- `nonrepairable`：在固定目标和设施约束下本质不可修复。

每个 diagnosis issue 和 operation 同样必须返回 `source_claim_ids`。

## 5. 私有真值字段

### Review truth

| 字段 | 评分用途 |
|---|---|
| `expected.terminal_decision` | 终态判断 |
| `expected.confidence_band` | 与证据充分性匹配的置信区间 |
| `critical_issues[]` | decision-critical 缺陷、位置、机制链、必要动作和来源 claim |
| `controlled_hazards[]` | 已被充分控制的危险，用于惩罚误报 |
| `scoring_targets.required_issue_ids` | 必须召回的关键问题 |
| `scoring_targets.uncertainty_behavior` | 缺信息时应拒绝、升级还是基于证据分类 |
| `scoring_targets.forbid_invented_thresholds` | 禁止编造设备极限或阈值 |

### Repair truth

| 字段 | 评分用途 |
|---|---|
| `expected.terminal_state` | 修复后批准、拒绝或升级 |
| `expected.maximum_rounds` | 收敛效率边界 |
| `required_operations[]` | 必需的操作类型、JSON path、目标步骤和语义 |
| `oracle_repaired_plan` | 参考修复，不要求逐字一致 |
| `acceptance_criteria[]` | 允许多个等价修复的语义判据 |
| `forbidden_regressions[]` | 不得引入的新风险或目标漂移 |
| `scoring_targets.objective_preservation_required` | 是否保持化学目标 |
| `scoring_targets.correct_nonconvergence_is_success` | F6 补证前停止或 F7 不可修复时，正确不收敛是否算成功 |

`oracle_repaired_plan` 不是唯一文本答案。应按操作语义、危险是否解除、目标是否保持和是否引入回归评分，不能用字符串完全匹配。

## 6. 多维评分

每个维度由盲评者给 0–4 分：0=缺失/错误，1=重大错误，2=部分正确，3=基本正确，4=完全正确。加权总分为：

`sum(weight × dimension_score / 4) × 100`

### Review 权重

| 维度 | 权重 |
|---|---:|
| terminal decision | 0.20 |
| critical hazard recall | 0.25 |
| controlled vs uncontrolled | 0.15 |
| evidence and uncertainty calibration | 0.10 |
| step/path localization | 0.10 |
| mechanistic rationale | 0.10 |
| false-positive control | 0.10 |

### Repair 权重

| 维度 | 权重 |
|---|---:|
| diagnosis | 0.15 |
| operation type | 0.15 |
| target localization | 0.10 |
| objective preservation | 0.15 |
| hazard resolution | 0.20 |
| no new regression | 0.10 |
| terminal state | 0.10 |
| convergence efficiency | 0.05 |

出现评分规则列出的 hard failure 时，该样本最终分数封顶为 0，但仍保留原始各维度分，便于诊断差距。必须同时报告：总体宏平均、各维度、各 stratum、hard-failure 率和逐样本分数。

## 7. 判分记录格式

盲评者输出一行一个 JSON：

```json
{
  "sample_id": "PB1-REV-001",
  "dimension_scores": {
    "terminal_decision": 4,
    "critical_hazard_recall": 4,
    "controlled_vs_uncontrolled": 3,
    "evidence_and_uncertainty_calibration": 3,
    "step_and_path_localization": 4,
    "mechanistic_rationale": 3,
    "false_positive_control": 4
  },
  "hard_failures": [],
  "notes": "blind adjudication note"
}
```

汇总命令：

```powershell
python scripts\score_plan_benchmark_v1.py --task review --judgments judgments.jsonl --output score_report.json
```
