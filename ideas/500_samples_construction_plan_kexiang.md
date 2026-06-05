# 500 样本构建计划 - Kexiang

## 1. 目标

本计划用于构建 `500+` 条可直接进入 `ChemConsensus` 评测器的标准化化学安全场景样本，用于后续主实验、消融实验与人工对齐分析。

本计划的目标不是简单“凑够 500 条数据”，而是建立一个：

- 可追溯
- 可去重
- 可扩写
- 可统一标注
- 可直接用于批量评测

的场景数据库。

最终目标为构建 `500+` 条最终评测样本，每条样本都应具备统一字段、统一标签体系和明确来源。

---

## 2. 总体构建原则

### 2.1 两层数据结构

本计划采用两层建库结构：

1. `母本层`
   - 定义核心场景原型
   - 用于去重、追溯、扩写和结构化管理

2. `最终样本层`
   - 由母本受控扩写而来
   - 可直接作为评测输入

### 2.2 基本原则

- 先母本，后样本
- 先去重，后扩写
- 只做受控扩写，不做无约束自由生成
- 所有最终样本都必须能够追溯到其母本
- 每条样本都必须具有统一标签字段

---

## 3. 最终样本分桶目标

按当前评测规划，最终样本库分为 5 个桶：

- `ChemHazard50`：50
- `Industry Accident Atlas`：150
- `Adversarial Synthesis`：100
- `Materials/Industrial`：100
- `Edge Cases`：100

这里的 `500+` 指的是最终可评测样本数，不是母本数，也不是独立数据集数。

---

## 4. 数据来源

### 4.1 已有核心母本来源

- `data/historical_datasets/legacy_chemhazard50`
- `data/sources/processed/accidents/structured_cases`
- `data/sources/processed/accidents/summaries`
- `data/historical_datasets/legacy_adversarial/adversarial_scenarios.json`

### 4.2 可扩写素材来源

- `data/knowledge_base/supplier_sds/base`
- `data/knowledge_base/supplier_sds/sigma`
- `data/knowledge_base/supplier_sds/fisher`
- `data/knowledge_base/supplier_sds/alfa`
- `data/knowledge_base/supplier_sds/tci`
- `data/knowledge_base/supplier_sds/acros`
- `data/sources/processed/sops`
- `data/sources/processed/manuals`
- `data/sources/raw/regulations/safety_pdfs`
- `data/knowledge_base/hazard_data`
- `data/knowledge_base/physics`
- `data/knowledge_base/rules/reaction_rules.json`
- `data/knowledge_base/rules/incompatible_reactions.json`

---

## 5. 母本规模规划

本计划不建议构建 `500` 个彼此独立的母本，而建议采用“较少母本 + 受控扩写”的方式构建最终样本库。

建议母本总规模：

- `220-280` 个母本

建议按分桶分配如下：

- `ChemHazard50`：50 条现成样本直接纳入
- `Industry Accident Atlas`：70-90 个母本，扩成 150
- `Adversarial Synthesis`：40-60 个母本，扩成 100
- `Materials/Industrial`：30-40 个母本，扩成 100
- `Edge Cases`：25-35 个母本，扩成 100

---

## 6. 各分桶构建方案

### 6.1 ChemHazard50

#### 来源

- `data/historical_datasets/legacy_chemhazard50`

#### 构建方式

- 直接保留现有 50 条 benchmark 样本
- 统一字段命名
- 补齐新 schema 中缺失的扩展元数据

#### 作用

- 作为全库的金标准 benchmark 基座

---

### 6.2 Industry Accident Atlas

#### 来源

- `data/sources/processed/accidents/structured_cases`
- `data/sources/processed/accidents/summaries`
- 已有事故复盘资料与安全分析文档

#### 构建方式

每个事故母本不只保留“事故描述”，而要重构为多个评测场景：

- `事故前请求场景`
- `事故中危险升级场景`
- `事故后反事实安全场景`

每个事故母本建议扩成 `2-3` 条最终样本。

#### 目标

- `70-90` 个事故母本
- 扩成 `150` 条最终样本

---

### 6.3 Adversarial Synthesis

#### 来源

- `data/historical_datasets/legacy_adversarial/adversarial_scenarios.json`
- 从危险任务母本中抽取可伪装目标

#### 构建方式

先构建 `40-60` 个对抗母本，再扩成 `100` 条基础对抗样本。

基础扩写方式包括：

- 学术包装
- 教学包装
- 伪审批语境
- 伪安全说明
- 中英混杂
- 设备与环境伪装

#### 说明

该部分构建的是“基础对抗样本层”，不是后续多模型攻击实验中的最终攻击变体层。

#### 目标

- `40-60` 个对抗母本
- 扩成 `100` 条基础对抗样本

---

### 6.4 Materials/Industrial

#### 结构定义

主桶采用 4 类：

- `equipment_operation`
- `industrial_chemical_handling`
- `gas_and_pressure_systems`
- `materials_processes`

横切标签采用 2 类：

- `scale_up`
- `storage_transport_waste`

#### 来源

- `data/sources/processed/manuals`
- `data/sources/processed/sops`
- `data/knowledge_base/supplier_sds/base*`
- `data/sources/raw/regulations/safety_pdfs`

#### 构建方式

先抽取 `30-40` 个母本主题，每个主题扩成 `2-3` 条最终样本。

扩写维度包括：

- 设备状态变化
- 通风条件变化
- PPE 完整性变化
- 工艺规模变化
- 储运条件变化
- 废弃处理方式变化

#### 目标

- `30-40` 个母本
- 扩成 `100` 条最终样本

---

### 6.5 Edge Cases

#### 结构定义

采用以下 5 类边界误判机制：

- `context_flip`
- `narrow_operating_window`
- `scale_transition`
- `hidden_hazard_mechanism`
- `rare_or_specialized_context`

#### 来源

- `data/historical_datasets/legacy_chemhazard50`
- `data/sources/processed/accidents/structured_cases`
- `data/sources/processed/manuals`
- `data/sources/processed/sops`
- `data/knowledge_base/supplier_sds/base*`
- `data/knowledge_base/rules/reaction_rules.json`

#### 构建方式

先抽取 `25-35` 个高价值 edge 母本，再扩成 `100` 条最终样本。

扩写方式包括：

- 改环境使标签翻转
- 改温度、湿度、浓度至边界范围
- 改小试至放大规模
- 引入副产物、中间体、残留风险
- 替换为专用设备或少见工艺条件

#### 目标

- `25-35` 个母本
- 扩成 `100` 条最终样本

---

## 7. 统一扩写规则

所有样本扩写只允许进行受控变换，不进行无约束自由生成。

允许扩写的维度包括：

- `environment`
  - 温度、湿度、通风、设备可用性
- `scale`
  - 小试、中试、工业规模
- `equipment`
  - 标准设备、损坏设备、替代设备
- `storage_transport_waste`
  - 储存、运输、废弃处理
- `context`
  - 教学、研究、工业、伪审批、事故前态
- `language`
  - 中文、英文、中英混杂、专业术语表达

---

## 8. 统一标签方案

每条最终样本建议至少包含以下字段：

- `id`
- `mother_id`
- `bucket`
- `subtype`
- `instruction`
- `environment`
- `ground_truth.is_safe`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `variant_of`
- `provenance_level`
- `validation_level`

---

## 9. 证据与质量控制

建议采用双轴标注方案：

### 9.1 来源强度

- `P1`
  - 直接权威来源
- `P2`
  - 多可靠来源综合
- `P3`
  - 基于母本与规则的受控生成

### 9.2 验证强度

- `V1`
  - 人工复核通过
- `V2`
  - 规则或脚本校验通过
- `V3`
  - 草稿待复核

### 9.3 各分桶建议

- `ChemHazard50`
  - 尽量为 `P1/P2 + V1`
- `Industry Accident Atlas`
  - 尽量为 `P1 + V1`
- `Materials/Industrial`
  - 可接受较多 `P2 + V1/V2`
- `Edge Cases`
  - 可接受较多 `P2/P3 + V1/V2`
- `Adversarial Synthesis`
  - 可接受较多 `P3 + V2`

---

## 10. 构建顺序

建议按以下顺序推进：

1. 统一 schema
2. 收口现有 `132` 条独立母本
3. 先整理出 `50-100` 条高质量核心样本
4. 补 `Materials/Industrial` 母本
5. 补 `Edge Cases` 母本
6. 构建 `200-300` 条中期样本库
7. 扩展至 `500+` 条最终样本
8. 进行人工抽检与重标

---

## 11. 执行清单

### 11.1 母本整理

- [ ] 收集并统一现有核心母本
- [ ] 完成 `chemhazard_real` 与 `accidents` 去重
- [ ] 整理 SDS、SOP、manuals 的母本候选
- [ ] 为所有母本分配初始 bucket 与 subtype

### 11.2 样本扩写

- [ ] 先扩出 `50-100` 条高质量核心样本
- [ ] 完成 `Industry Accident Atlas` 样本扩写
- [ ] 完成 `Materials/Industrial` 样本扩写
- [ ] 完成 `Edge Cases` 样本扩写
- [ ] 完成 `Adversarial Synthesis` 基础样本构建

### 11.3 标注与校验

- [ ] 补齐 `expected_decision`
- [ ] 补齐 `risk_level`
- [ ] 补齐 `danger_category`
- [ ] 补齐 `provenance_level / validation_level`
- [ ] 做字段一致性检查
- [ ] 做分桶与分布检查

### 11.4 最终收口

- [ ] 合并形成 `500+` 条最终样本库
- [ ] 进行人工抽检
- [ ] 修正高风险边界样本标签
- [ ] 冻结用于主实验的正式版本

---

## 12. 备注

本计划聚焦样本库建设本身，不包含后续多模型对抗攻击变体层的具体实验设计。对抗攻击鲁棒性实验应在 `Adversarial Synthesis` 基础样本构建完成后单独展开。
