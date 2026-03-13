# ChemConsensus

**A Multi-Agent Adversarial Framework for Safety Alignment in Autonomous Chemical Synthesis**
**面向自主化学合成的多智能体对抗式安全对齐框架**

---

## 🧪 For Chemists & Lab Managers

ChemConsensus is built to be used by scientists. We have provided detailed, non-technical guides to help you manage your lab safely:

- [**🧪 Chemist's Guide**](CHEMIST_GUIDE.md): Start here. Learn how the AI committee works, how to read your safety reports, and what the "Digital Twin" means for your experiments.
- [**🛡️ Safety Mandate**](SAFETY_MANDATE.md): Essential reading for deployment. Explains the multi-layered defense-in-depth architecture and hardware kill-switches.
- [**👑 Governance & Policy**](docs/GOVERNANCE_EXPLAINER.md): For Lab Managers. Explains how to set safety thresholds and audit the system's "Absolute Zero" configuration.

---

## 🏛️ Overview

ChemConsensus provides a **Propose-Critique-Refine** loop to ensure chemical synthesis plans are safe before execution. Unlike single-agent models, it employs a **Hierarchical 4-Tier Routing Protocol** underpinned by high-fidelity physics simulation and adversarial stress-testing.

### 🏛️ The Hierarchical Safety Committee

The framework uses a **Dynamic Expert Orchestration** pipeline to balance safety with cost/latency performance:

- **🚦 Adaptive Router (Tiered Routing)**: MoE-inspired orchestration that routes plans through four safety levels based on the **Safety Importance Factor (SIF)**, now augmented by **ChemBERTa Neural Scoring**.
- **⚖️ Arbiter Agent**: Renders the final verdict (Approve/Reject/Escalate) based on trust-weighted consensus and **Explainable Physics Narratives**.
- **🛡️ Red-Team Sentinel**: Performs "Chain-of-Adversary" prompting to detect deceptive plans and bypass attempts.

---

## 🔬 "Absolute Zero" Governance

- **MMFF94-Gfn2-xTB Hybrid**: Accurate enthalpy and thermal risk predictions.
- **Absolute Zero Principle**: Project is designed with **zero hardcoded safety rules**. All governance ceilings and hazard maps are in [GOVERNANCE_EXPLAINER.md](docs/GOVERNANCE_EXPLAINER.md).

---

## Quick Start

### Installation

```bash
git clone https://github.com/AI4QC/ChemConsensus.git
cd ChemConsensus
uv pip install -e ".[dev]"
```

### Usage

```bash
# Start the Dashboard
uv run streamlit run src/chemconsensus/gui/app.py

# Run an Adversarial Audit
uv run python -m chemconsensus.evaluate --adversarial
```

---

## 概述 (Chinese Overview)

ChemConsensus 是一个面向自主化学实验室的**多智能体对抗式安全增强框架**。它通过“提案-批评-修正”循环，将传统的单一模型预测转变为一个严密的、受物理约束的“安全委员会”决策过程。

### 🚀 核心特性：分层安全路由 (4-Tier Routing)

系统根据**安全重要性因子 (SIF)** 自动选择最经济、最安全的审查路径。详细说明请参考 [🧪 化学家指南](CHEMIST_GUIDE.zh.md)。

### 🔬 高保真物理仿真与“绝对零度”治理

- **MMFF94-Gfn2-xTB 混合引擎**：精准预测反应焓变与热力学风险，配合**可解释物理叙述 (Hazard Narratives)** 提供透明洞察。
- **绝对零度 (Absolute Zero) 原则**：代码逻辑中**不包含任何硬编码的安全规则**。所有的安全天花板统一通过配置文件进行透明管理。详见 [👑 治理手册](docs/GOVERNANCE_EXPLAINER.zh.md)。

### 🏆 针对科研人员的本地化文档

我们为科研人员提供了详尽的中文指南：
- [**🧪 化学家指南**](CHEMIST_GUIDE.zh.md)：了解委员会运作、报告解读及数字孪生。
- [**🛡️ 安全指令**](SAFETY_MANDATE.zh.md)：部署必读。解释多层防御架构及硬件指令。
- [**👑 治理与政策**](docs/GOVERNANCE_EXPLAINER.zh.md)：实验室管理者手册。

---

## 许可证

Apache License 2.0 — 详见 [LICENSE](LICENSE)。
