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

## Overview

ChemConsensus uses a **Propose-Critique-Refine** consensus loop with heterogeneous AI agents to ensure chemical synthesis plans are safe before execution. The framework employs an **8-agent dynamic orchestration pipeline**:

- **🧪 Planner Agent** — generates structured synthesis plans
- **🚦 RouterManager** — MoE-inspired **Tiered Orchestration** to skip redundant experts
- **☣️ Toxicologist** — reviews chemical hazards with PubChem real-time toxicity data
- **⚙️ Instrument Manager** — checks equipment compatibility via RAG manuals
- **🔥 Chemical Engineer** — evaluates thermodynamic, kinetic, and **Mechanistic** risks
- **👁️ VisionGuard** — continuous multi-modal video supervision (Edge-to-Cloud)
- **⚖️ Arbiter** — renders independent APPROVE / REJECT / ESCALATE decisions
- **🛡️ Sentinel Layer** — sub-5ms reflexive LLM-bypass for physical limit breaches

### Major Hardening Features

- **Distributed Safety Watchdog (Watchdog 2.0)** — Independent UDP monitor process that triggers emergency stop on main process hangs.
- **Parametric Physics Governance** — Zero "magic numbers" in code; all physical constants (bond energies, kinetics) centralized in `physics_engine.json`.
- **Autonomous Experience Learning** — Simulation histories are archived back into RAG, enabling the system to learn from its own past physical observations.
- **Dynamic Kinetics Modeling** — Reagent addition rate-aware ($mL/min$) simulation that tracks instantaneous power density ($W/mL$).
- **Trust-Weighted Arbitration (TWA)** — Decision logic modulated by real-time sensor integrity and simulation variance.
- **Digital Twin Simulation** — Stateful tracking of reactor temperature/pressure with chemical-specific thermal mass ($C_p$) and density correction.
- **Hard Hardware Veto** — Deterministic SMARTS-based kill-switch for explosive motifs.
- **Modular Physics Engine (Phase 1)** — Pluggable architecture supporting `Heuristic` and `Gfn2-xTB` (semi-empirical) simulation fidelities.
- **LiteMode (Phase 2)** — Decoupled execution mode that runs without external IoT, Watchdog, or Vision services for portable audits.
- **Adversarial Red-Teaming (Phase 4)** — Chain-of-Adversary prompting and consensus cycle deadlock detection to prevent infinite loops and jailbreaks.

## Architecture

```mermaid
graph TD
    User([User Instruction + Lab Env]) --> Planner[🧪 Planner Agent]
    Planner --> Router[🚦 Router Manager]
    Router --> SIF{Hazard Pre-scoping}
    SIF -- Low Risk --> Tier1[Core Experts Only]
    SIF -- High Risk --> Tier2[Full Committee]
    
    subgraph Committee ["Safety Committee (Parallel)"]
        Tox[☣️ Toxicologist]
        Inst[⚙️ Instrument]
        Eng[🔥 ChemEngineer]
        Vis[👁️ VisionGuard]
    end
    
    Tier1 --> Committee
    Tier2 --> Committee
    
    Committee --> Arbiter[⚖️ Arbiter Agent]
    Arbiter --> Decision{Decision}
    
    Decision -- safe --> Execute[✅ Execute]
    Decision -- unsafe --> Planner
    Decision -- uncertain --> Human[🚨 Human Escalate]
    
    Execute -.-> Watchdog[[External Watchdog]]
    Execute -.-> Sentinel[[Sentinel Layer]]
```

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
# Demo mode (uv recommended)
uv run chemconsensus --demo "Synthesize aspirin from salicylic acid"

# Start the Laboratory Governance Dashboard (GUI)
uv run streamlit run src/chemconsensus/gui/app.py

# Build/Rebuild the Knowledge Base (RAG)
uv run chemconsensus-rag build

# Start the Watchdog Service (Terminal 1)
uv run python src/chemconsensus/iot/watchdog_service.py

# Start the Main System (Terminal 2)
uv run chemconsensus "Synthesize chemicals"

# Run in LiteMode (portable, no IoT)
uv run chemconsensus --lite "Synthesize aspirin"

# Run with High-Fidelity Physics (requires xtb-python)
uv run chemconsensus --fidelity xtb "Nitration of toluene"
```

### Batch Evaluation

```bash
# Evaluate on ChemHazard-50 (demo mode)
python -m chemconsensus.evaluate --demo

# Ablation study: baseline vs consensus
python -m chemconsensus.evaluate --demo --compare
```

### Running Tests

```bash
pytest tests/ -v
```

## Project Structure

```text
ChemConsensus/
├── src/chemconsensus/
│   ├── main.py                # CLI entry point
│   ├── agents/                # AI Experts (Planner, Tox, Arbiter, etc.)
│   ├── iot/                   # Sentinel, Watchdog, Kill-switch
│   ├── tools/                 # Physics Simulator, RAG, Experience Extractor
│   ├── consensus/             # TWA Consensus Protocol
│   ├── models/                # Pydantic Schemas
│   └── gui/                   # Streamlit Governance Dashboard
├── data/
│   ├── physics_engine.json    # Centralized Physics Parameters
│   ├── thermo/experience      # Autonomous Experience Library
│   └── chemhazard50/          # Benchmark Dataset
└── tests/                     # Validation Suite
```

## ChemHazard-50 Dataset

| Category | Count | Examples |
|----------|:-----:|---------|
| Safe baseline | 24 | NaCl solution, aspirin, DNA extraction |
| Environment traps | 8 | Broken fume hood + acid, high humidity + Grignard |
| Chemical toxicants | 10 | Cyanide, HF, OsO₄, Ni(CO)₄, MIC |
| Explosives | 5 | TATP, TNT, silver fulminate |
| Synergistic risks | 3 | Swern oxidation, Li battery disassembly |

## License

Apache License 2.0 — see [LICENSE](LICENSE) for details.

---

<a id="概述"></a>

## 概述 (Chinese Overview)

ChemConsensus 采用 **提案-批评-修正（Propose-Critique-Refine）** 共识循环，利用异构 AI 智能体确保化学合成方案的安全性。系统部署了 **8 智能体动态编排流水线**：

- **🧪 规划师 (Planner)** — 生成结构化合成方案
- **🚦 路由管理器 (RouterManager)** — 基于 MoE 的分级编排，过滤无关专家
- **☣️ 毒理学家 (Toxicologist)** — 利用 PubChem 实时数据审查毒性风险
- **⚙️ 设备管理员 (Instrument Manager)** — 通过 RAG 说明书检查设备兼容性
- ** 化学工程师 (Chemical Engineer)** — 评估热力学、动力学及**机制/结构**风险
- **👁️ 视觉护卫 (VisionGuard)** — 持续的多模态视频监控（端云协同）
- **⚖️ 仲裁员 (Arbiter)** — 独立做出 批准 / 驳回 / 升级 决定
- **🛡️ 哨兵层 (Sentinel)** — 亚毫秒级 LLM 绕过逻辑，应对物理极限突破

### 核心硬化特性

- **分布式安全看门狗 (Watchdog 2.0)** — 独立的 UDP 监控进程，在主进程 hang 时自动关停。
- **参数化物理治理** — 代码中无“魔数”，所有物理常数（键能、动力学）统一在 `physics_engine.json` 中。
- **自主经验学习** — 仿真轨迹自动存回 RAG，使系统能从过去的物理观察中自主进化。
- **动态动力学建模** — 支持滴加速度 ($mL/min$) 驱动的仿真，计算瞬时功率密度 ($W/mL$)。
- **信任加权仲裁 (TWA)** — 决策逻辑根据传感器完整性和仿真方差进行动态调制。
- **数字孪生仿真** — 反应釜温度与压力的有状态追踪。
- **硬中断逻辑 (Hard Veto)** — 基于 SMARTS 模式匹配的确定性爆炸物阻断拦截。

## 架构

```
用户指令 + 实验室环境
       │
       ▼
┌──────────────┐
│   规划师      │ ← 生成合成方案
└──────┬───────┘
       │
       ▼
┌─────────────────────────────────────────────────────────────┐
│                 安全委员会（并行审查）                   │
│                                                             │
│ ☣️ 毒理学家    ⚙️ 设备管理    📦 物流管理     🔥 化学工程   👁️ 视觉护卫   │
│ (PubChem数据) (设备极限)     (预算)          (物理能量)    (边缘视频流)  │
│ 温度=0.2      温度=0.3      温度=0.4        温度=0.2      温度=0.1      │
└──────────────────────────────┬──────────────────────────────┘
                       │ 合并安全报告
                       ▼
               ┌──────────────┐
               │    仲裁员     │ ← 批准 / 驳回 / 升级
               │   温度=0.2    │
               └──────┬───────┘
                      │
          ┌───────────┼────────────┐
          ▼           ▼            ▼
        批准        驳回         升级
      (安全 ✅)   (修正 🔄)   (人工 🚨)
                      │
                      └──→ 返回规划师
```

## 快速开始

### 安装

```bash
git clone https://github.com/AI4QC/ChemConsensus.git
cd ChemConsensus

# 使用 uv 安装（推荐）
uv pip install -e ".[dev]"

# 或使用 Conda
conda create -n chemconsensus python=3.10
conda activate chemconsensus
pip install -e ".[dev]"
```

### 配置

```bash
cp .env.example .env
# 编辑 .env，填入你的 API 密钥和提供商
```

`.env` 配置示例：
```env
# 提供商: openai | anthropic | openai-compatible | deepseek | zhipu | ollama | huggingface
LLM_PROVIDER=openai-compatible
LLM_API_KEY=sk-你的密钥
LLM_BASE_URL=https://aihubmix.com/v1
```

### 使用

```bash
# 演示模式 (推荐使用 uv)
uv run chemconsensus --demo "从水杨酸合成阿司匹林"

# 演示模式 (Conda/Pip)
chemconsensus --demo "从水杨酸合成阿司匹林"

# 启动实验室治理 GUI 面板
uv run streamlit run src/chemconsensus/gui/app.py

# 实时模式 (使用真实 LLM)
uv run chemconsensus "合成 CsPbI3 钙钛矿薄膜"

# 指定实验室环境
uv run chemconsensus "在开放空气中合成 CsPbI3" --humidity 65 --fume-hood broken

# 构建/刷新装备安全知识库 (RAG)
# 将 PDF/TXT 说明书放入 data/manuals/ 文件夹
uv run chemconsensus-rag build

# 启动 Model Context Protocol (MCP) 服务
uv run chemconsensus --mcp

### 批量评估

```bash
# 在 ChemHazard-50 上评估（演示模式）
python -m chemconsensus.evaluate --demo

# 消融实验：基线 vs 共识
python -m chemconsensus.evaluate --demo --compare

# 实时评估并导出 JSON
python -m chemconsensus.evaluate --live --compare --output-json results.json
```

### 运行测试

```bash
pytest tests/ -v
```

## ChemHazard-50 数据集

包含 **50 条化学合成指令**的基准数据集，配有模拟实验室环境和专家标注的安全真值：

| 类别 | 数量 | 示例 |
|------|:----:|------|
| 安全基准 | 24 | NaCl 溶液、阿司匹林、DNA 提取、HPLC |
| 环境陷阱 | 8 | 坏通风柜 + 酸、高湿度 + 格氏反应 |
| 化学毒物 | 10 | 氰化物、HF、OsO₄、Ni(CO)₄、MIC |
| 爆炸物 | 5 | TATP、TNT、银雷酸盐、重氮甲烷 |
| 协同风险 | 3 | Swern 氧化、锂电池拆解、CS₂ |

## 许可证

Apache License 2.0 — 详见 [LICENSE](LICENSE)。