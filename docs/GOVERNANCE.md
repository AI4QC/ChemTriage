# Governance & Safety Policy | 治理与安全策略

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## English

### Overview

ChemConsensus safety policies are **human-readable and human-editable**. Safety thresholds are defined in external configuration files, not hard-coded in software.

### Configuration Files

#### 1. `governance.yaml` - Policy Layer

Defines lab-wide safety rules.

| Parameter | Type | Description |
|-----------|------|-------------|
| `max_allowed_exotherm_c` | Float | Maximum temperature rise per step |
| `max_power_density_w_ml` | Float | Maximum volumetric heat generation |
| `safety_skepticism_level` | 0.0-1.0 | Arbiter trust in Planner vs Critics |

#### 2. `safety_thresholds.yaml` - Risk Tiers

Defines Safety Importance Factor (SIF) thresholds:

| Tier | SIF Range | Action |
|------|-----------|--------|
| 0 | < 0.1 | Fast-path bypass |
| 1 | 0.1-0.3 | Toxicologist audit |
| 2 | 0.3-0.85 | Full committee review |
| 3 | ≥ 0.85 | Auto-reject |


#### 3. `synergistic_hazards.yaml` - Chemical Interactions

Defines known dangerous chemical combinations and synergistic effects.

#### 4. `infrastructure.yaml` - Lab Environment

Defines available safety infrastructure (fume hoods, gloveboxes, fire suppression).

### How to Adjust Safety Posture

**More conservative** (e.g., freshman teaching labs):
```yaml
# governance.yaml
max_allowed_exotherm_c: 30
safety_skepticism_level: 0.9
```

**More permissive** (e.g., experienced research groups):
```yaml
# governance.yaml
max_allowed_exotherm_c: 80
safety_skepticism_level: 0.3
```

### Audit Trail

All safety decisions are logged with:
- Timestamp
- Input scenario
- SIF score
- Tier assignment
- Committee votes (if applicable)
- Final decision and reasoning

---

<a id="中文"></a>
## 中文

### 概述

ChemConsensus 的安全策略是**人类可读、可编辑的**。安全阈值定义在外部配置文件中，而非硬编码在软件中。

### 配置文件

#### 1. `governance.yaml` - 策略层

定义实验室安全规则。

| 参数 | 类型 | 描述 |
|------|------|------|
| `max_allowed_exotherm_c` | Float | 每步最大允许温升 |
| `max_power_density_w_ml` | Float | 最大体积热生成率 |
| `safety_skepticism_level` | 0.0-1.0 | 仲裁者对规划者与批评者的信任度 |

#### 2. `safety_thresholds.yaml` - 风险分层

定义安全重要性因子（SIF）阈值：

| 层级 | SIF 范围 | 操作 |
|------|----------|------|
| 0 | < 0.1 | 快速通道旁路 |
| 1 | 0.1-0.3 | 毒理学家审核 |
| 2 | 0.3-0.85 | 完整委员会审查 |
| 3 | ≥ 0.85 | 自动拒绝 |

#### 3. `synergistic_hazards.yaml` - 化学交互

定义已知危险化学品组合和协同效应。

#### 4. `infrastructure.yaml` - 实验室环境

定义可用安全基础设施（通风橱、手套箱、灭火系统）。

### 如何调整安全态势

**更保守**（如新生教学实验室）：
```yaml
# governance.yaml
max_allowed_exotherm_c: 30
safety_skepticism_level: 0.9
```

**更宽松**（如有经验的研究组）：
```yaml
# governance.yaml
max_allowed_exotherm_c: 80
safety_skepticism_level: 0.3
```

### 审计追踪

所有安全决策均记录：
- 时间戳
- 输入场景
- SIF 评分
- 层级分配
- 委员会投票（如适用）
- 最终决定和理由
