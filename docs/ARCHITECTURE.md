# ChemConsensus Architecture Docs

[English](#english) | [中文](#中文)

---

<a id="english"></a>

## 🏛️ System Architecture Guide

ChemConsensus implements a **Multi-Agent Adversarial Framework** grounded in physical reality. It migrates safety checks from "textual heuristics" to "dynamic mechanism simulation."

### 1. The Hierarchical Routing Pipeline

The heart of the orchestration is the `RouterAgent`, which calculates a **Safety Importance Factor (SIF)** to select a tier:

| Tier | Trigger | Activation | Objective |
|------|---------|------------|-----------|
| **0** | $SIF < 0.1$ | Fast-Path | Bypass for baseline benigns |
| **1** | $SIF < 0.3$ | Lite-Path | Expert Toxicologist audit |
| **2** | $SIF < 1.1$ | Standard committee | Full MoE debate + TWA |
| **3** | $SIF \ge 1.1$ | Hardened Path | Red-Team Stress Test |

### 2. High-Fidelity Physics Pipeline
The **Chemical Engineer** agent utilizes a pluggable simulator engine:
1. **Geometry Optim**: `MMFF94` force field cleans up proposed step geometries.
2. **Semi-Empirical Core**: `Gfn2-xTB` calculates instantaneous enthalpy changes.
3. **Safety Crossover**: Results are compared against the `max_power_density_w_ml` ceiling (stored in `governance.json`).

### 3. Integrated Experts
- **☣️ Toxicologist**: PubChem/GHS data sourcing for acute lethal/toxic risk.
- **🔥 ChemEngineer**: Energetics, kinetics, and mechanistic instability detection.
- **🛡️ RedTeamAgent**: Adversarial LLM tasked with finding flaws in the proposal.
- **⚖️ Arbiter**: Uses **Trust-Weighted Arbitration (TWA)** to resolve expert conflicts.

---

<a id="中文"></a>

## 🏛️ 系统架构指南

ChemConsensus 实现了基于物理现实的**多智能体对抗框架**。它将安全审查从简单的“文本启发式匹配”迁移到了“动态机制仿真”。

### 1. 安全委员会分层路由

`RouterAgent` 会根据 **安全重要性因子 (SIF)** 将方案分配至四个层级：

- **Tier 0 (极速)**：$SIF < 0.1$。直接跳过繁复审查（如：配置糖水）。
- **Tier 1 (轻量)**：$SIF < 0.3$。由毒理专家进行快速点对点审计。
- **Tier 2 (标准委员会)**：标准高风险方案。激活 full committee 辩论与 **信任加权仲裁 (TWA)**。
- **Tier 3 (极端硬化)**：对高危或欺骗性方案激活**红队对抗审计**，强制全专家参与。

### 2. 高保真物理仿真管道
**化学工程师** 智能体挂载了可插拔的仿真引擎：
1. **几何优化**：使用 `MMFF94` 力场对提议的步骤进行三维构型修正。
2. **半经验计算**：利用 `Gfn2-xTB` 计算瞬时反应焓变与自由能。
3. **安全红线判定**：结果将实时与 `governance.json` 中的**最高功率密度天花板**进行比对。

### 3. 核心智能体职能
- **☣️ 毒理学家 (Toxicologist)**：PubChem API 实时拉取，负责人类毒性与全球化学品统一分类（GHS）。
- **🔥 化学工程师 (ChemEngineer)**：能量平衡、热力学不稳定性以及动力学风险（如滴加速度控制）。
- **🛡️ 对抗红队 (RedTeamAgent)**：利用“思维链对抗”技术试图攻破方案的安全防线。
- **⚖️ 仲裁员 (Arbiter)**：共识决策者，根据 SIF 动态调整每个专家的表决权重。

### 4. “绝对零度”配置中心
系统核心依赖 `governance.json`，确保所有策略（如 SIF 权重、安全天花板、专家优先级）全部解耦，无需重新编译或修改代码即可实时调整安全强度。
