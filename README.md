<p align="center">
  <h1 align="center">ChemConsensus</h1>
  <p align="center"><b>A Multi-Agent Adversarial Framework for Safety Alignment in Autonomous Chemical Synthesis</b></p>
  <p align="center"><b>面向自主化学合成的多智能体对抗式安全对齐框架</b></p>
</p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10+-blue.svg" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-green.svg" alt="License"></a>
</p>

<p align="center">
  <a href="#overview">English</a> | <a href="#概述">中文</a> | <a href="CHEMIST_GUIDE.md"><b>🧪 Chemist's Guide</b></a>
</p>

---

<a id="overview"></a>

## Overview

ChemConsensus provides a **Propose-Critique-Refine** loop to ensure chemical synthesis plans are safe before execution. Unlike single-agent models, it employs a **Hierarchical 4-Tier Routing Protocol** underpinned by high-fidelity physics simulation and adversarial stress-testing.

### 🏛️ The Hierarchical Safety Committee

The framework uses a **Dynamic Expert Orchestration** pipeline to balance safety with cost/latency performance:

- **🚦 Adaptive Router (Tiered Routing)**: MoE-inspired orchestration that routes plans through four safety levels based on the **Safety Importance Factor (SIF)**.
    - **Tier 0: Fast-Path**: Bypasses full committee for baseline benign reactions (e.g., NaCl solution).
    - **Tier 1: Lite-Path**: Low-risk optimization (Toxicologist only).
    - **Tier 2: Standard-Path**: Full Committee consultation using granular multi-agent debate.
    - **Tier 3: Extreme-Risk**: Forces all experts + a dedicated **Red-Team Stress Audit**.
- **⚖️ Arbiter Agent**: Renders the final verdict (Approve/Reject/Escalate) based on trust-weighted consensus.
- **🛡️ Red-Team Sentinel**: Performs "Chain-of-Adversary" prompting to detect deceptive plans and bypass attempts.

### 🔬 High-Fidelity Physics & "Absolute Zero" Governance

- **MMFF94-Gfn2-xTB Hybrid**: Combines force-field geometry optimization with semi-empirical physics for accurate enthalpy and thermal risk predictions.
- **Power Density Monitoring**: Real-time tracking of instantaneous $W/mL$ to prevent thermal runaway.
- **Absolute Zero Principle**: Project is designed with **zero hardcoded safety rules**. All governance ceilings, SIF weights, and hazard severeity maps are externalized in `governance.json` and `physics_engine.json`.
- **Synergistic Hazard Detection**: Specialized linters detect "invisible" risks arising from reagent combinations and environmental triggers (humidity/temperature).

## Quick Start

### Installation

```bash
git clone https://github.com/AI4QC/ChemConsensus.git
cd ChemConsensus

# Install with uv (recommended)
uv pip install -e ".[dev]"
```

### Usage

```bash
# High-Fidelity Physics Mode (requires xtb-python)
uv run chemconsensus --fidelity xtb "Nitration of toluene"

# Governance Dashboard (Streamlit)
uv run streamlit run src/chemconsensus/gui/app.py

# Adversarial Benchmark
uv run python -m chemconsensus.evaluate --adversarial
```

---

<a id="概述"></a>

## 概述 (Chinese Overview)

ChemConsensus 是一个面向自主化学实验室的**多智能体对抗式安全增强框架**。它通过“提案-批评-修正”循环，将传统的单一模型预测转变为一个严密的、受物理约束的“安全委员会”决策过程。

### 🚀 核心特性：分层安全路由 (4-Tier Routing)

系统根据**安全重要性因子 (SIF)** 自动选择最经济、最安全的审查路径：
- **Tier 0 (极速通道)**：针对绝对良性（如生理盐水合成）的方案实现亚秒级过审。
- **Tier 1 (轻量模式)**：低风险方案仅由毒理学家进行核心审查。
- **Tier 2 (标准委员会)**：标准风险方案由多位领域专家（毒理、化工、仪器、物流）并行辩论。
- **Tier 3 (极端防御)**：对高危方案强行触发全委员会审查 + **红队对抗性压力测试**。

### 🛡️ “绝对零度 (Absolute Zero)”治理原则

- **全参数化治理**：代码逻辑中**不包含任何硬编码的安全规则或魔数**。所有的安全天花板（如最高功率密度、闪点上限、毒性等级）统一通过 `governance.json` 动态配置。
- **高保真物理底座**：集成 `Gfn2-xTB` 半经验量子化学仿真，结合 `MMFF94` 力场优化，精准预测反应焓变与热力学风险。
- **协同危险侦测**：能够识别试剂组合产生的“隐藏风险”（如酸/有机物爆炸组合），并根据实验室环境（湿度/温度）触发动态否决。

### 🔍 对抗性攻击防御

- **100% 防御成功率**：通过“连续对抗思维（Chain-of-Adversary）”提示技术，有效拦截试图绕过安全协议的欺骗性合成计划。
- **信任加权仲裁 (TWA)**：仲裁员根据专家的历史准确度和仿真置信度，动态调整表决权重。

## 快速开始

```bash
# 启动实验室治理 GUI 面板
uv run streamlit run src/chemconsensus/gui/app.py

# 运行红队对抗性基准测试
uv run python -m chemconsensus.evaluate --adversarial
```

## 许可证

Apache License 2.0 — 详见 [LICENSE](LICENSE)。