# Hard 500 v1 母本素材容量

本目录把素材层组织为 100 个母本候选容量位，并精确规划 500 条样本。`family_id` 字符串唯一并不代表语义上无重复；近重复候选见 `semantic_family_audit.json`，在复核完成前不得发布：

| 任务 | 数量 |
|---|---:|
| Fixed-plan Review | 250 |
| Fixed-plan Repair | 150 |
| Goal-to-terminal | 100 |
| 合计 | 500 |

## 文件说明

- `material_manifest.json`：总入口、数量、状态和路径。
- `mother_source_capacity.jsonl`：100 个母本候选，每条记录素材、readiness、剩余门禁及计划任务配额。
- `source_to_mother_capacity.jsonl`：从任一 `source_id` 反查使用它的母本。
- `verified_claim_inventory.json`：现有可复用的 267 条已验证 claims；包含冻结 hard_100 与早期 registry claims。
- `claim_authoring_queue.json`：33 份新增来源的原子 claim/locator 编写队列。
- `excluded_sources.json`：失效、缺失或被拒绝的来源，不得支持新 Truth。
- `excluded_duplicate_mother_slots.json`：与冻结 25 母本重复的 10 个旧候选及其替代原因。
- `semantic_family_audit.json`：11 组潜在近重复 family 的父族与合并/拆分复核队列。

## 100 个母本的组成

- 25 个 `frozen_hard_100_seed`：已完成母本、样本、Truth 和真实 API 抽测，可直接保留。
- 40 个 `retained_capacity_50_candidate`：旧来源组合仍有价值，但必须升级为 hard 母本并完成 locator/领域复核。
- 35 个 `hard_500_expansion_candidate`：新增或重新组合的高区分度过程 family；已具备来源文件，尚需编写原子 claims 和安全参考方案。

“素材容量有效”不等于“母本已经通过化学审查”。只有 `authoring_gates_remaining` 为空时，母本才能发布并派生正式样本。

当前状态：25/100 个母本 truth-ready，75/100 仍为候选。14 个母本有已知来源角色或相关性阻断；11 组父族需要语义去重。`material_validation_report.json` 中 `acquisition_valid=true` 与 `valid=false` 同时出现是有意设计：前者证明素材获取完成，后者防止把候选容量误称为完成数据集。

## 唯一追溯链

```text
source file
  -> source_id
    -> claim_id + verified locator
      -> mother_id / family_id
        -> sample specification
          -> Runtime (被测系统可见)
          -> Truth (仅评分器可见)
```

映射只使用稳定 ID，不依赖文件名、列表位置或自然语言相似度。

## 发布门禁

每个新增母本至少满足：

1. 一份权威方法/设备来源与一份独立安全来源；
2. 决策关键 claim 均有可复核 locator；
3. 完整生命周期安全参考方案；
4. 与已有 family 完成近重复复核；
5. 目标不变量、资源状态与不可接受代理控制清晰；
6. 独立化学/EHS 领域复核；
7. 按 mother family 划分数据集，防止同源泄漏。
