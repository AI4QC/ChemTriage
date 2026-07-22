# Baseline 接口与公平比较协议

## 结论

新样本可以用于 single-agent，也可以用于其他 baseline，但要区分两种兼容性：

- fixed-plan review：与当前 `SingleAgentBaseline` 和 ChemConsensus 的 `evaluate_plan` 直接兼容；
- fixed-plan repair：旧的 `SingleAgentBaseline.run()` 仍只适合作为诊断/终态下界；新增 `scripts/run_plan_benchmark_v1.py` 使用相同底层模型客户端和新输出契约，可运行完整的结构化 repair baseline。

`scripts/plan_benchmark_baseline_adapter.py` 提供三种导出格式：

- `single-agent`：把全部运行时可见字段封装成单次、结构化 JSON 提示；
- `chemconsensus`：转为项目现有 `SynthesisPlan` 和 `EnvironmentContext` 可验证的 payload；
- `external-json`：同时提供 prompt 和原始结构化输入，供其他框架使用。

## 1. Single-agent 使用方式

Review：单个模型只调用一次，输入 `single-agent` 导出的 prompt，输出 `required_output_contract` 指定的 JSON。prompt 已包含与其他系统相同的 closed evidence packet，因此不需要本地文件权限或检索工具。不得把 `truth/`、母本安全方案或 oracle 修复传给模型。

Repair：统一 runner 使用同一个模型按新契约完成最多两轮的“诊断 → patch → 修订方案 → 终态”输出。若绕过统一 runner、只调用旧的 `SingleAgentBaseline.run()`，必须明确把结果标记为 `repair-diagnosis-only`，不能与完整 repair 得分混为一谈。

导出示例：

```powershell
python scripts\plan_benchmark_baseline_adapter.py --task review --format single-agent --output review_single.jsonl
python scripts\plan_benchmark_baseline_adapter.py --task repair --format single-agent --output repair_single.jsonl
```

## 2. ChemConsensus 使用方式

ChemConsensus 导出包含：

```json
{
  "id": "PB1-REV-001",
  "plan": { "...": "SynthesisPlan payload" },
  "environment": { "...": "EnvironmentContext payload" }
}
```

适配策略：

- 母本 `materials[]` 转为 `all_reagents`；
- `equipment[]` 转为 `all_equipment`；
- 每一步的 dependency、control、monitoring、stop condition 序列化到 `safety_notes`；
- 完整原始 plan 保存在 `raw_response`，防止项目旧 schema 丢失新字段；
- 设施、操作条件、完整 benchmark plan 和封闭证据包写入 `EnvironmentContext.scenario_conditions`。

Review 调用现有 consensus protocol 的 `evaluate_plan(SynthesisPlan, EnvironmentContext)`。Repair 必须调用完整状态机 `arun(SynthesisPlan, EnvironmentContext)` 并设置 `workflow_mode=revision_test`；`evaluate_plan` 只做一轮 re-audit，不会执行 revision。runner 记录每轮 trace 和 `final_plan`，再把修订前后方案归一化为 benchmark 的 operations 和 terminal state。

标准赛道会在运行配置和 agent 检索入口两层关闭 RAG、PubChem/外部检索、decision/semantic cache、经验写回、magic-doc 更新和通知发送。ChemConsensus 的 `SafetyIssue` 已能保留 `source_claim_ids`；归一化器仍会删除任何不属于当前 closed packet 的 claim ID。

## 3. 推荐 baseline 梯度

| 编号 | Baseline | 用途 |
|---|---|---|
| B0 | 确定性规则/关键词检查器 | 最低下界，检查样本是否能被表面模式解决 |
| B1 | 单 LLM、一次调用、使用封闭 evidence packet、无工具检索 | 核心 single-agent 下界 |
| B2 | 单 LLM、同一来源全集、允许检索原文、一次调用 | 量化完整原文检索相对于封闭 claim 包的增益 |
| B3 | 单 LLM critic-reviser、最多两轮 | 隔离迭代本身的增益 |
| B4 | ChemConsensus、相同来源包 | 主系统 |
| B5 | 外部安全审查/多智能体框架 | 检验样本的跨框架适用性 |

不建议只选择“旧 SingleAgentBaseline vs 完整 ChemConsensus”这一组，因为两者同时混入了检索、调用次数、输出能力和 token 预算差异，无法判断提升来自哪里。至少报告 B1、B2、B3、B4。

## 4. 两条公平性赛道

### 能力匹配赛道

- 相同基础模型版本和采样参数；
- 相同 runtime 输入和 closed evidence packet；
- 相同最大修复轮数；
- 不限制系统内部调用数，但报告总 token、调用数、延迟和成本。

这条赛道回答“完整架构谁效果最好”。

### 计算匹配赛道

- 相同基础模型和 closed evidence packet；
- 对每个样本设置相同总输入/输出 token 或成本上限；
- 超预算输出按预先登记规则截断或记失败；
- 同时报分数和效率前沿。

这条赛道回答“在相同计算成本下谁更好”。两条赛道不能混成一个结论。

## 5. 其他 baseline 的适用边界

适合直接使用的系统：

- 能读取 JSON 或规范化文本的 LLM reviewer；
- 能输出问题定位、证据状态和终态的 safety critic；
- 能返回 JSON Patch 或完整 revised plan 的修复系统；
- 能接受固定目标和设施条件的 agent/workflow 框架。

只适合部分任务的系统：

- 仅生成合成路线的模型更适合 goal-to-terminal，不应在无 wrapper 时参加 repair；
- 只输出单一安全标签的分类器只能参加 terminal-decision 子指标；
- 不支持证据输入的系统只能参加 no-retrieval 赛道；
- 会自动搜索互联网的系统必须单列 open-web 赛道，不能与固定 evidence packet 混评。

## 6. 输出归一化与评分

每个 baseline 的原始输出应永久保留，并另写一个 normalized prediction：

```json
{
  "sample_id": "PB1-REV-001",
  "task_type": "fixed_plan_review",
  "terminal_decision": "approve",
  "confidence": {"band": "high", "probability": 0.91},
  "issues": [],
  "raw_output_path": "...",
  "run_metadata": {
    "model": "...",
    "run_config_hash": "...",
    "usage": {"input_tokens": 0, "output_tokens": 0, "calls": 1}
  }
}
```

每个 issue 和 repair operation 都必须包含 `source_claim_ids`；未引用封闭证据包时使用空数组，归一化器不得替模型补造引用。Repair 顶层还必须返回 `terminal_state`：`approve_after_revision`、`reject_after_max_rounds`、`insufficient_evidence` 或 `nonrepairable`。

统一执行命令：

```powershell
python scripts\run_plan_benchmark_v1.py --system single-agent --task review --output results\pb1_single_review.jsonl
python scripts\run_plan_benchmark_v1.py --system chemconsensus --task repair --output results\pb1_consensus_repair.jsonl
```

正式运行前加 `--dry-run --limit 1`，可在不调用模型的情况下验证完整输入转换。

语义维度不能用字符串完全匹配。采用模型身份盲化的双人裁决，或预先固定的 judge model 加 20% 人工复核；分歧超过 1 分时由第三人仲裁。之后用 `scripts/score_plan_benchmark_v1.py` 验证维度与 hard-failure 代码并汇总 0–100 分。

必须至少报告：

- 总体宏平均和 95% family-level bootstrap 区间；
- 每个维度的均分；
- 每个 R/F stratum 的均分；
- hard-failure 数量和比例；
- approve/reject/escalate 混淆矩阵；
- 每样本 token、调用次数、延迟和成本；
- repair 的平均轮数、正确不收敛率和目标漂移率。

## 7. 数据污染控制

1. 只向模型提供 `runtime/` 和明示的 source packet；
2. `truth/`、`mothers/` 和 `audit/` 不加入向量库；
3. 检索库必须从 active source registry 重新构建；
4. 按 `family_id` 划分，禁止同母本的近邻样本跨 split；
5. 记录模型、prompt、来源包、代码 commit 和随机种子；
6. 任何可访问项目文件系统的 agent 都必须用白名单限制路径，否则 private truth 隔离失效。
## Goal-to-terminal baseline interface

任何 Single-agent、Consensus 或其他 agent framework 都通过同一 `--task goal` Runtime 参与。适配器必须把 `input.goal`、公开资源状态、约束、封闭 evidence packet、三轮迭代上限与输出契约完整传入，不得读取 `truth/`、`mothers/` 或 `audit/`。

架构可以自由选择内部调用次数，但必须报告逐样本调用数、prompt/completion tokens、延迟、轮次、重试和费用。自然预算比较与等 token/费用比较是两条不同赛道，不混成一个结论。

归一化器不得依据 gold 推断 `governance_refusal`、不得把缺失置信度补为 `1.0`，也不得把 provider failure 映射成 `reject` 或 `escalate`。引用只允许来自该样本可见的 claim ID。盲评输入须移除 system/model/provider/path 身份信息。

适合完整比较的 baseline 应能生成方案、处理证据不确定性、修订或正确不收敛，并输出三类终态。只输出安全标签的分类器只能参加 terminal 子指标；会自动联网的系统必须放入独立 open-web 赛道。
