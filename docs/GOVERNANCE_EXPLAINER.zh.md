# 👑 ChemConsensus：治理与安全政策说明

[English Version](GOVERNANCE_EXPLAINER.md)

本文档面向**实验室经理、安全官员和首席研究员 (PI)**。它解释了如何在不修改源代码的情况下，审计和调整自动化实验室的安全“姿态”。

---

## 🏛️ “绝对零度”治理架构

ChemConsensus 遵循安全政策必须“人类可读”且“人类可编辑”的原则。我们避免在软件逻辑中硬编码安全阈值。相反，AI 委员会从外部配置文件中获取其“判断标准”。

### 1. `governance.yaml`：政策层
该文件定义了**实验室规则**。通过修改此文件可以调整 AI 智能体的严格程度。

| 参数 | 类型 | 描述 |
|-----------|------|-------------|
| `max_allowed_exotherm_c` | 浮点数 | 单步反应允许的最大温度升幅。 |
| `max_power_density_w_ml` | 浮点数 | 最大体积产热速率。 |
| `safety_skepticism_level` | 0.0-1.0 | 仲裁员对 Critics（批评者）相对于 Planner（计划者）的信任程度。 |
| `is_master_mode` | 布尔值 | 如果为 true，则为资深用户放宽一些“琐碎”的警告。 |

### 2. `governance.yaml` — 决策与声誉配置

`decision_settings` 块将所有信任加权仲裁 (TWA) 阈值外部化：

| 参数 | 默认值 | 描述 |
|------|--------|------|
| `twa_floor_confidence` | 0.4 | APPROVE 裁定所需的最低置信度。 |
| `twa_skepticism_threshold` | 0.7 | 任何 agent 超过此风险阈值时，系统切换为保守模式。 |
| `blindbox_penalty_factor` | 0.5 | 当 agent 无法审视子步骤时的置信度惩罚。 |
| `physics_skepticism_trigger` | 0.6 | 触发额外物理怀疑的风险分值。 |
| `physics_skepticism_boost` | 0.1 | 物理怀疑触发后所需的额外置信度。 |

`reputation_settings` 块配置 agent 声誉追踪：

| 参数 | 描述 |
|------|------|
| `initial_reputations` | 每个 agent 的初始声誉值（数据驱动型 agent 起始 110，纯 LLM 型起始 90）。 |
| `slug_method` | `”hash”`（基于 MD5，防碰撞）或 `”truncate”`（旧版 8 字符截断）。 |

### 3. `physics_engine.json`：科学层
该文件定义了**物理现实**。它包含系统用于仿真的化学常数和危险基团。

- **SMARTS 危险基团**：定义触发自动”机制性否决”的分子子结构。
- **焓变基准**：用于反应热检查的参考数据。
- **冷却系数**：定义您的特定反应釜散热的速度。

---

### 混合 SIF 计算
路由器现在通过两种模型的混合来计算 SIF：
1.  **词法驱动 (Lexical)**：$SIF_{lex} = \sum (危险权重 \times 浓度)$
2.  **神经驱动 (Neural)**：基于 **ChemBERTa** 的变压器评分，通过分子嵌入识别隐藏风险。

系统采用两者中的**最大值**（或触发“神经否决”）来决定审查层级。

### 如何调整 SIF 灵敏度
在 `governance.yaml` 中，您可以修改不同危险类别 (GHS) 的 **SIF 权重**：

- **增加“易燃性 (Flammability)”的权重**：会使系统更容易对涉及大量溶剂的反应触发 Tier 2（全委员会）审查。
- **降低“复杂性 (Complexity)”的权重**：允许资深化学家对于常规的多步合成绕过全审计。

---

## 🛡️ 信任加权仲裁 (TWA)

当智能体意见不一（例如：毒理学家说“行”，但工程师说“不行”）时，**仲裁员**使用 TWA 来打破僵局。

- **信誉分 (Reputation Scores)**：每个智能体都有一个基于其历史预测与 `DigitalTwin` 物理仿真一致性的信誉分。
- **领域优先级**：对于“热失控”警告，化学工程师的“票权”权重是物流经理的 1.5 倍。

---

## 🆘 应急协议

### 硬件看门狗 (Hardware Watchdog)
系统与实验室的可编程逻辑控制器 (PLC) 通信。
1. **脉冲心跳**：AI 每秒发送一次“脉冲”。
2. **自动中止**：如果 PLC 停止接收脉冲（软件崩溃），它被编程为自动关闭气阀并切断加热电源。

---

## 📈 安全官员审计流程

1. **审查配置**：定期检查 `data/knowledge_base/physics/governance.yaml`，确保阈值与当前实验室的通风/冷却能力匹配。
2. **检查决策日志**：查看审计日志中的 `ConsensusReasoning` 和 **`Physical Narrative Insights`** 字段。这些字段提供了关于为何某些计划被拒绝的通俗易懂的解释。
3. **校准数字孪生**：将仿真的放热数据与真实传感器数据进行对比。如果 AI 总是过于保守，可以适当调高配置中的 `cooling_efficiency` 系数。

---

**状态：去中心化。可审计。物理锚定。**
