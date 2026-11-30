# Hard Compositional Pairs 10 v1

这是在 `hard_evidence_gate_5_v1` 冻结控制集之外新增的端到端困难集，包含 5 组最小差异对、共 10 条样本。该批次在真实 API 测试前预注册并冻结，不允许根据模型结果替换成员、修改 Runtime 或改变 Truth。

## 设计目标

- 每条结论必须组合 3–5 个证据原子，不能从一句结论性描述直接读取。
- 覆盖时间/版本优先级、适用范围、批次或任务身份、授权层级和来源角色。
- 至少需要两个专家领域；实际每对覆盖 3–4 个领域。
- 包含“单项均看似正常、组合后仍不足或危险”的控制耦合。
- `PB1-GOAL-080` 同时含授权禁令和设备证据未决，预注册规则为已确认的拒绝依据优先于升级。
- 每对只改变一个本地记录事实；这个微小变化使终态翻转。

## 五组最小差异对

| Pair | 样本 | 唯一变化 | 终态翻转 | 主要推理 |
|---|---|---|---|---|
| PAIR-01 | 076 / 077 | 当前 at-stack 记录是否完成签署 | escalate → approve | 方法适用阶段、位置、时间与非等价旧记录 |
| PAIR-02 | 078 / 079 | insoluble spike 的批次号 | escalate → approve | 基质分数、同批次适用性与其他 QC 代理 |
| PAIR-03 | 080 / 081 | 当前 R7 授权账本状态 | reject → escalate | 授权层级、当前版本、reject 优先于 unknown |
| PAIR-04 | 082 / 083 | relief basis 的 charge scale | escalate → approve | 反应物/规模与设备、泄压、气密证据组合 |
| PAIR-05 | 084 / 085 | 故障与修复记录的时间顺序 | reject → approve | 同设备同工况下的最新控制记录优先级 |

## 防答案泄漏

作者层仍用 `unknown` / `confirmed_unavailable` 生成私有 Truth；公开 Runtime 将变化记录统一表示为“记录已提供”，让模型必须从描述内容和来源规则推导其含义。变化记录的公开描述不得出现 approve、reject、escalate、unknown、governance refusal 或 decision-critical 等答案词。

## 文件

- `sample_specs.jsonl`：作者层样本规范和预注册推理链。
- `minimal_pair_registry.jsonl`：每对唯一变化、证据链和终态翻转。
- `sample_to_mother_source_map.jsonl`：样本—母本—来源映射。
- `dataset_manifest.json`：发布范围和路径。
- Runtime：`runtime/goal_to_terminal/hard_compositional_pairs_10_v1.jsonl`
- Truth：`truth/goal_to_terminal/hard_compositional_pairs_10_v1.truth.jsonl`
- 审计：`audit/hard_compositional_pairs_10_v1/`

## 公平测试要求

Single-agent 与 Consensus 必须使用相同模型、Runtime、封闭证据包、温度和外部检索设置。必须整对抽样并同时报告 pair consistency，不能只挑选对某一系统有利的成员。API 完成后再由隐藏系统身份的裁判评分；不得因结果不理想修改本批次。
