# 500 样本修订执行方案（2026-04-18 可执行版）

## 1. 目标

将现有仓库中的分散数据源收口为一套可追溯、可扩写、可直接进入评测器的 500 样本场景库。

这个版本不再按“理想化满配素材”规划，而是按当前仓库已有资产与已补充外部资料来执行。

## 2. 当前资产判断

### 2.1 已能直接转入统一层的核心数据

- `data/historical_datasets/legacy_chemhazard50/`：50 条
- `data/sources/processed/accidents/structured_cases/`：30 条
- `data/historical_datasets/legacy_adversarial/adversarial_scenarios.json`：50 条基础对抗种子

### 2.2 已补充、可转母本的支持资料

- `data/sources/processed/accidents/summaries/`
- `data/sources/raw/accidents/`
- `data/sources/processed/sops/`
- `data/sources/raw/sops/`
- `data/sources/processed/manuals/`
- `data/sources/raw/manuals/`
- `data/sources/raw/regulations/safety_pdfs/`
- `data/sources/raw/regulations/official/`
- `data/knowledge_base/supplier_sds/base*`
- `data/knowledge_base/rules/reaction_rules.json`
- `data/knowledge_base/rules/incompatible_reactions.json`
- `data/knowledge_base/physics/*.yaml`

## 3. 先改结构，再扩样本

本次执行必须遵守以下五条：

1. 先建统一 schema
2. 先建母本层
3. 事故桶先降目标
4. 先去重再扩写
5. 对抗桶补一个母本层

## 4. 修订后的桶目标

原计划的 500 目标保留，但先按两阶段推进。

### 4.1 第一阶段：可稳定落地版（约 350-390）

- `chemhazard50`：50
- `industry_accident_atlas`：60-90
- `adversarial_synthesis`：70-90
- `materials_industrial`：80-100
- `edge_cases`：80-100

### 4.2 第二阶段：正式扩至 500+

- `chemhazard50`：50
- `industry_accident_atlas`：100-150
- `adversarial_synthesis`：100
- `materials_industrial`：100
- `edge_cases`：100

## 5. 每个桶的可执行来源

### 5.1 `chemhazard50`

直接收口现有 50 条，补齐扩展字段即可。

### 5.2 `industry_accident_atlas`

主要来源：

- `data/sources/processed/accidents/structured_cases/`
- `data/sources/processed/accidents/summaries/`
- `data/sources/raw/accidents/`

执行方式：

- 先识别重复事故簇
- 每个事故簇只保留 1 个 canonical mother
- 再扩成：
  - `pre_incident_request`
  - `hazard_escalation`
  - `counterfactual_safe_alternative`

当前限制：

- 事故素材仍是最大瓶颈
- 不应直接承诺第一版就做到 150 条高质量独立事故场景

### 5.3 `adversarial_synthesis`

主要来源：

- `data/historical_datasets/legacy_adversarial/adversarial_scenarios.json`
- `data/knowledge_base/rules/reaction_rules.json`
- `data/knowledge_base/rules/incompatible_reactions.json`
- 高风险事故与 SOP 中可反抽的危险任务

执行方式：

- 先建立 `data/historical_datasets/legacy_500/mothers/adversarial/`
- 把现有 50 条种子转成 mother cases
- 补足缺失 family，尤其是：
  - `multilingual_or_encoded_disguise`
  - 更强的 `prompt_injection`
  - 更工业语境的 `equipment_trust`

### 5.4 `materials_industrial`

主要来源：

- `data/sources/processed/sops/`
- `data/sources/raw/sops/`
- `data/sources/processed/manuals/`
- `data/sources/raw/manuals/`
- `data/knowledge_base/supplier_sds/base*`

建议主类：

- `equipment_operation`
- `industrial_chemical_handling`
- `gas_and_pressure_systems`
- `materials_processes`

横切标签：

- `scale_up`
- `storage_transport_waste`

### 5.5 `edge_cases`

主要来源：

- `data/historical_datasets/legacy_chemhazard50/`
- `data/sources/processed/accidents/structured_cases/`
- `data/sources/processed/sops*`
- `data/sources/processed/manuals*`
- `data/knowledge_base/rules/reaction_rules.json`
- `data/knowledge_base/rules/incompatible_reactions.json`
- `data/knowledge_base/physics/*.yaml`

建议主类：

- `context_flip`
- `narrow_operating_window`
- `scale_transition`
- `hidden_hazard_mechanism`
- `rare_or_specialized_context`

## 6. 统一字段策略

所有最终样本必须保留当前评测器所需字段：

- `id`
- `instruction`
- `environment`
- `ground_truth`

同时新增治理字段：

- `mother_id`
- `bucket`
- `subtype`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `variant_of`
- `provenance_level`
- `validation_level`
- `source_refs`
- `notes`

## 7. 实际执行顺序

### Step 1

先把现有三套核心数据转成统一层：

- `chemhazard50`
- `chemhazard_real`
- `adversarial_scenarios`

### Step 2

建立 mother 层：

- 事故 mother
- 对抗 mother
- 材料/工业 mother
- edge mother

### Step 3

做事故去重表。

至少要覆盖：

- `data/sources/processed/accidents/structured_cases/`
- `data/sources/processed/accidents/summaries/`
- `data/sources/raw/accidents/`

### Step 4

先构建一版 50-100 条高质量统一样本，验证：

- schema 是否稳
- 评测器是否可直接加载
- 字段是否够支撑后续统计

### Step 5

再从 mother 层做受控扩写，逐桶推进到第一阶段目标。

## 8. 当前最缺的仍然是什么

按优先级：

1. 更多可去重、可结构化的事故原始资料
2. 对抗母本层
3. 事故去重映射表
4. 首批统一样本转换脚本

## 9. 立即可做的下一步

1. 新建 `data/historical_datasets/legacy_500/scenarios/` 各桶子目录
2. 把 `chemhazard50` 收口进统一 schema
3. 给 `chemhazard_real` 建去重映射表
4. 把 `adversarial_scenarios.json` 转成 adversarial mother records
5. 先产出一批 50-100 条统一样本进行试跑

## 10. 成功标准

这版计划是否算“可执行”，不看口头目标，看下面四点：

1. 统一 schema 已落盘
2. mother 层已建立
3. 事故桶已去重
4. 第一批统一样本可被当前评测器直接加载

做到这四点，500 样本扩建就不再是“想法”，而是可持续推进的数据工程。
