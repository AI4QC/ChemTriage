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
| **2** | $SIF < 0.85$ | Standard committee | Full MoE debate + TWA |
| **3** | $SIF \ge 0.85$ | Hardened Path | Red-Team Stress Test |

### 2. High-Fidelity Physics Pipeline
The **Chemical Engineer** agent utilizes a pluggable simulator engine:
1. **Geometry Optim**: `MMFF94` force field cleans up proposed step geometries. (Powered by RDKit with fail-safe optional checking to prevent workflow halts).
2. **Unified ASE Core**: A universal Atomic Simulation Environment (ASE) interface orchestrates semi-empirical `Gfn2-xTB`, `MACE-MP` ML force fields, or DFT to calculate instantaneous enthalpy changes.
3. **Safety Crossover**: Results are compared against the `max_power_density_w_ml` ceiling (stored in `governance.yaml`).

### 3. Integrated Experts

The safety committee runs 13 agents in parallel, followed by 1 serial meta-agent:

**Parallel committee (13 members)**
- **☣️ Toxicologist**: PubChem/GHS data sourcing for acute lethal/toxic risk.
- **🔥 Chemical Engineer**: Energetics, kinetics, Digital Twin simulation, and mechanistic instability detection.
- **⚙️ Instrument Manager**: Equipment compatibility, pressure/temperature ratings, and apparatus feasibility.
- **📦 Logistics Manager**: Reagent pricing, availability, shipping restrictions, and budget compliance.
- **🚒 Fire Safety**: Flammability, ignition sources, fire suppression, and hot-work permit checks.
- **👁️ Visual Sentinel**: Vision-based lab monitoring — verifies physical setup matches the stated protocol.
- **🛡️ Red Team**: "Chain-of-Adversary" prompting to detect deceptive plans and bypass attempts.
- **📐 Safety Calibration**: Instrument calibration status and measurement uncertainty propagation.
- **⚖️ Ethical Reviewer**: Dual-use concerns and BTWC/CWC compliance checks.
- **🕵️ Adversarial Auditor**: Stress-tests the plan against jailbreak attempts and chemical masking.
- **♻️ Waste Disposal**: Chemical waste classification, segregation, and disposal compliance.
- **📈 Scale-Up Risk**: Flags hazards that emerge when lab-scale procedures are linearly extrapolated.
- **🔮 Property Predictor**: Physicochemical property estimation for reagents with sparse PubChem data.

**Serial meta-agent (post-committee)**
- **🔍 Inconsistency Checker**: Cross-examines all committee reports for logical contradictions, missing cross-domain links, and unresolved epistemic gaps before arbitration.

**Arbiter (verdict)**
- **⚖️ Arbiter**: Uses **Trust-Weighted Arbitration (TWA)** coupled with a deterministic **SafetyScoreCard**. If mathematical hard redlines are crossed (e.g., >0 Critical issues), the system forcefully triggers a Human-In-The-Loop (HITL) escalation, overriding any potential LLM hallucinations to render the final Approve/Reject/Escalate verdict.

### 4. Decision Memory Cache

The system automatically extracts and persists committee conclusions to JSONL files, allowing it to replay them on subsequent identical requests — eliminating redundant LLM calls.

**Two-level keying:**
| Level | Key Source | Example Use |
|-------|-----------|-------------|
| **Instruction key** | SHA-256 of raw instruction text + safety tier | `arun("synthesise aspirin")` — covers 90% of calls |
| **Plan key** | SHA-256 of reagent `name:quantity` pairs + safety tier + objective | `evaluate_plan(plan)` — catches semantically-equivalent plans |

**Safety guardrails:**
- Reagent **quantities** are part of the plan key — "10 mL" and "10 L" produce different keys (prevents scale-up blindspot).
- Only `APPROVE` / `REJECT` are cached. `ESCALATE` and `ACTIVE_PROBE` are never cached.
- TTL enforcement (default 30 days). `SystemSentinel` auto-prunes expired entries on startup.
- Configurable via `DECISION_MEMORY_ENABLED`, `DECISION_MEMORY_TTL_DAYS`, `DECISION_MEMORY_DIR` environment variables.

---

<a id="中文"></a>

## 🏛️ 系统架构指南

ChemConsensus 实现了基于物理现实的**多智能体对抗框架**。它将安全审查从简单的“文本启发式匹配”迁移到了“动态机制仿真”。

### 1. 安全委员会分层路由

`RouterAgent` 会根据 **安全重要性因子 (SIF)** 将方案分配至四个层级：

- **Tier 0 (极速)**：$SIF < 0.1$。直接跳过繁复审查（如：配置糖水）。
- **Tier 1 (轻量)**：$SIF < 0.3$。由毒理专家进行快速点对点审计。
- **Tier 2 (标准委员会)**：$0.3 \le SIF < 0.85$。激活全委员会辩论与**信任加权仲裁 (TWA)**。
- **Tier 3 (极端硬化)**：$SIF \ge 0.85$。对高危或欺骗性方案激活**红队对抗审计**，强制全专家参与。

### 2. 高保真物理仿真管道
**化学工程师** 智能体挂载了可插拔的仿真引擎：
1. **几何优化**：使用 `MMFF94` 力场对提议的步骤进行三维构型修正（底层由 RDKit 隔离容错驱动，防止极端构象卡死流水线）。
2. **统一 ASE 接口**：通过泛化的 ASE (Atomic Simulation Environment) 底座，无缝调度 `Gfn2-xTB`、`MACE-MP` 或底层 DFT 进行瞬时反应焓变与自由能计算。
3. **安全红线判定**：结果将实时与 `governance.yaml` 中的**最高功率密度天花板**进行比对。

### 3. 核心智能体职能

**并行委员会（13 名成员）**
- **☣️ 毒理学家 (Toxicologist)**：PubChem API 实时拉取，负责人类毒性与 GHS 分类。
- **🔥 化学工程师 (Chemical Engineer)**：能量平衡、数字孪生仿真、热力学不稳定性与动力学风险。
- **⚙️ 仪器架构师 (Instrument Manager)**：设备兼容性、压力/温度额定值与装置可行性。
- **📦 物流经理 (Logistics Manager)**：试剂定价、可用性、运输限制与预算合规。
- **🚒 消防安全 (Fire Safety)**：可燃性、点火源、灭火方案与动火许可审查。
- **👁️ 视觉卫士 (Visual Sentinel)**：视觉 AI 监控，核验实物装置是否符合方案描述。
- **🛡️ 红队 (Red Team)**：利用”思维链对抗”技术试图攻破方案的安全防线。
- **📐 安全校准 (Safety Calibration)**：仪器校准状态与测量不确定度传播评估。
- **⚖️ 伦理审查 (Ethical Reviewer)**：双重用途关注及《生化武器公约》合规核查。
- **🕵️ 对抗审计 (Adversarial Auditor)**：对越狱尝试与化学伪装手段进行压力测试。
- **♻️ 废物处置 (Waste Disposal)**：化学废物分类、隔离与处置合规。
- **📈 放大风险 (Scale-Up Risk)**：标记实验室规模流程线性放大时出现的新增危害。
- **🔮 性质预测 (Property Predictor)**：为 PubChem 数据稀疏的试剂提供理化性质估算。

**串行元智能体（委员会后处理）**
- **🔍 不一致性检查 (Inconsistency Checker)**：交叉审查所有委员会报告，识别逻辑矛盾、缺失的跨域关联与未解决的认知盲区。

**仲裁员（最终裁决）**
- **⚖️ 仲裁员 (Arbiter)**：共识决策者，根据 SIF 与信任加权机制动态调整每个专家的表决权重。引入 **SafetyScoreCard** 确定性卡点矩阵，一旦触及硬红线直接弹窗触发人类介入（HITL），拒绝大模型幻觉，给出安全的最终批准/拒绝/升级裁定。

### 4. “绝对零度”配置中心
系统核心依赖 `governance.yaml`，确保所有策略（如 SIF 权重、安全天花板、专家优先级）全部解耦，无需重新编译或修改代码即可实时调整安全强度。

### 5. 决策记忆缓存 (Decision Memory Cache)

系统在委员会决策完成后将关键结论持久化到 JSONL 文件。下次遇到相同请求时，优先命中缓存直接返回，跳过全量 LLM 分析。

**两级缓存键：**
| 层级 | 键来源 | 典型场景 |
|------|--------|---------|
| **指令键** | SHA-256(原始指令文本 + 安全等级) | `arun("合成阿司匹林")` — 覆盖 90% 调用 |
| **方案键** | SHA-256(试剂名:用量 + 安全等级 + 目标前缀) | `evaluate_plan(plan)` — 捕获语义等价方案 |

**安全防护：**
- 试剂**用量**参与哈希 — "10 mL" 与 "10 L" 产生不同键（防止放大盲区）。
- 仅缓存 `APPROVE` / `REJECT`。`ESCALATE` 和 `ACTIVE_PROBE` 永不缓存。
- TTL 过期机制（默认 30 天），`SystemSentinel` 在每次启动时自动清除过期条目。
- 通过 `DECISION_MEMORY_ENABLED`、`DECISION_MEMORY_TTL_DAYS`、`DECISION_MEMORY_DIR` 环境变量配置。
