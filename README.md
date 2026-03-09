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

ChemConsensus uses a **Propose-Critique-Refine** consensus loop with heterogeneous AI agents to ensure chemical synthesis plans are safe before execution. Instead of relying on a single LLM's internal knowledge, the framework employs an **8-agent dynamic orchestration pipeline**:

- **🧪 Planner Agent** — generates structured synthesis plans
- **🚦 RouterManager (Meta-Agent)** — uses a MoE-inspired **Tiered Orchestration** to skip redundant experts for low-risk tasks while anchoring core safety.
- **☣️ Toxicologist** — reviews chemical hazards with PubChem real-time toxicity data
- **⚙️ Instrument Manager** — checks equipment compatibility and operating limits
- **📦 Logistics Manager** — validates budget, availability, and regulatory compliance
- **🔥 Chemical Engineer** — evaluates thermodynamic, kinetic, and **Mechanistic Radical** risks
- **👁️ VisionGuard** — continuous embodiment multi-modal video supervision (Edge-to-Cloud)
- **⚖️ Arbiter** — renders independent APPROVE / REJECT / ESCALATE decisions

### Key Features

- **Digital Twin Simulation** — reagent-aware stateful simulation tracking temperature and pressure trajectories via real-time feedback loops
- **Adversarial Consensus Variance Guard** — Arbiter-level variance detection to escalate expert dissonance (e.g., CRITICAL vs LOW) for human review
- **Automated Knowledge Crawler** — background ingestion of OSHA and PubChem safety bulletins via `chemconsensus-rag crawl`
- **Active Mitigation Verification** — Arbiter-level "closing the loop" to verify that Planner explicitly implemented previous safety directives
- **Adaptive Bias Correction** — Digital Twin automatically adjusts its heat transfer coefficient (`u_val`) based on real-world sensor discrepancies
- **Numeric Risk Entropy** — Quantified 0-100 aggregate safety metric balancing physical, toxic, and regulatory risks against simulation confidence
- **Dynamic Tiered Safety (Phase 6)** — MoE-inspired hierarchical orchestration (Tier 0/1/2) that optimizes for latency without compromising core safety anchors.
- **Global-Modulated Gating** — Heuristic-based (SIF) pre-scoping of hazards to determine the depth of the safety committee audit.
- **Posture Control (Master Mode)** — Privilege escalation for trusted researchers to bypass conservative thresholds for non-critical risks
- **Steel-Core Guardrail (Phase 5)** — Deterministic safety kernel that overrides LLM 'hallucinations' if critical expert risks are detected
- **Sensor Sanity Protection** — Telemetry validation layer that prevents simulation calibration to faulty or impossible sensor data
- **Fast-Path Optimization** — Low-latency/token-saving route for benign routine tasks (Water, Salt, etc.)
- **Mechanistic Priors** — Phase 14/16 anchoring of safety reviews in physical energetics and exhaustive radical stability checks (Fulminates, Azides, Ozonides, etc.)
- **Laboratory Governance GUI** — Phase 15 Streamlit dashboard with 3D molecular manifold and adversarial consensus visualization (Mermaid)
- **Hard Hardware Veto** — deterministic SMARTS-based kill-switch logic that bypasses LLM reasoning for explosive motifs
- **HKUST Safety Mandate** — formal operational guidelines for real-world laboratory deployment ([SAFETY_MANDATE.md](SAFETY_MANDATE.md))
- **7-Agent Dynamic Orchestration** — Phase 1.5 routing drops irrelevant experts before API dispatch
- **Embodied Vision (Multi-modal)** — Edge-filtered live video audits for temporal SOP violations via Gemini 3.1 Pro
- **Model Context Protocol (MCP)** — Exposes ChemConsensus as a local fast-mcp safety plugin engine for tools like Claude Desktop
- **PubChem Augmentation** — real-time toxicity and safety data from PubChem PUG REST API
- **Equipment Manual RAG** — Ingest local PDF/TXT equipment manuals into a ChromaDB vector store
- **High Concurrency** — robust `ReagentCache` thread-safe rate handling and PubChem LRU caching
- **Environment-Aware** — considers lab conditions (humidity, fume hood, glovebox, budget)
- **ChemHazard-50 Benchmark** — 50-entry dataset with expert-labeled safety ground truth
- **Ablation Study** — built-in fair baseline comparison for academic evaluation
- **Fault Tolerant** — individual agent failures produce fallback reports, never crash the pipeline
- **Demo Mode** — runs without API key for testing and demonstration

## Architecture

```
User Instruction + Lab Environment
       │
       ▼
┌──────────────┐
│   Planner    │ ← generates synthesis plan
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ RouterAgent  │ ← Tiered Orchestration (SIF-based Global Modulation)
└──────┬───────┘
       │
       ▼
┌────────────────────────────────────────────────────────────────────────┐
│                      Safety Committee (parallel)                       │
│                                                                        │
│ ☣️ Toxicologist  ⚙️ Instrument  📦 Logistics  🔥 ChemEngineer  👁️ VisionGuard │
│ (PubChem data)  (equip limits) (budget)    (mechanistic)   (Video/Edge) │
│ temp=0.2        temp=0.3       temp=0.4    temp=0.2        temp=0.1     │
└────────────────────────────────────┬───────────────────────────────────┘
                       │ merged safety report
                       ▼
               ┌──────────────┐
               │   Arbiter    │ ← APPROVE / REJECT / ESCALATE
               │  temp=0.2    │
               └──────┬───────┘
                      │
          ┌───────────┼────────────┐
          ▼           ▼            ▼
       APPROVE     REJECT      ESCALATE
     (safe ✅)   (revise 🔄)  (human 🚨)
                      │
                      └──→ back to Planner
```

## Quick Start

### Installation

```bash
git clone https://github.com/AI4QC/ChemConsensus.git
cd ChemConsensus

# Install with uv (recommended)
uv pip install -e ".[dev]"

# Or with Conda
conda create -n chemconsensus python=3.10
conda activate chemconsensus
pip install -e ".[dev]"
```

### Configuration

```bash
cp .env.example .env
# Edit .env with your provider and API key
```

Supported providers in `.env`:
```env
# Provider: openai | anthropic | openai-compatible | deepseek | zhipu | ollama | huggingface
LLM_PROVIDER=openai-compatible
LLM_API_KEY=sk-your-key-here
LLM_BASE_URL=https://aihubmix.com/v1
```

### Usage

```bash
# Demo mode (uv recommended)
uv run chemconsensus --demo "Synthesize aspirin from salicylic acid"

# Demo mode (Conda/Pip)
chemconsensus --demo "Synthesize aspirin from salicylic acid"

# Start the Laboratory Governance Dashboard (GUI)
uv run streamlit run src/chemconsensus/gui/app.py

### Expert-Specific Configuration (Phase 7)

ChemConsensus supports **heterogeneous model providers**. Each expert agent can be configured to use a different LLM or endpoint via agent-specific environment variables.

**Pattern:** `{AGENT_KEY}_{PROPERTY}`

- **Available Properties:** `PROVIDER`, `MODEL`, `BASE_URL`, `API_KEY`, `TEMPERATURE`
- **Supported Keys:** `toxicologist`, `chemical_engineer`, `instrument_manager`, `logistics_manager`, `fire_safety`, `vision_guard`, `planner`, `arbiter`, `router` (plus any user-added agents).

**Example:**
```env
# Toxicologist on local Ollama
TOXICOLOGIST_PROVIDER=ollama
TOXICOLOGIST_MODEL=llama3:8b

# Chemical Engineer on DeepSeek
CHEMICAL_ENGINEER_PROVIDER=deepseek
CHEMICAL_ENGINEER_MODEL=deepseek-reasoner
CHEMICAL_ENGINEER_API_KEY=sk-your-deepseek-key

# Arbiter on GPT-4o
ARBITER_PROVIDER=openai
ARBITER_MODEL=gpt-4o
```

This allows mixing models based on cost, reasoning depth, or privacy requirements for each specific safety domain.

# Live mode with real LLM
uv run chemconsensus "Synthesize CsPbI3 perovskite thin film"

# With environment context
uv run chemconsensus "Synthesize CsPbI3 in open air" --humidity 65 --fume-hood broken

# Build/Rebuild the Equipment Knowledge Base (RAG)
# Place PDF/TXT manuals in data/manuals/
uv run chemconsensus-rag build

# Start the Model Context Protocol (MCP) Server
uv run chemconsensus --mcp
# Save result to file
chemconsensus "Perform Grignard reaction" --output-json result.json
```

### Batch Evaluation

```bash
# Evaluate on ChemHazard-50 (demo mode)
python -m chemconsensus.evaluate --demo

# Ablation study: baseline vs consensus
python -m chemconsensus.evaluate --demo --compare

# Live evaluation with JSON export
python -m chemconsensus.evaluate --live --compare --output-json results.json
```

### Running Tests

```bash
pytest tests/ -v
```

## Project Structure

```
ChemConsensus/
├── src/chemconsensus/
│   ├── main.py                # CLI entry point
│   ├── config.py              # Multi-provider configuration
│   ├── agents/
│   │   ├── base.py            # Base agent
│   │   ├── planner.py         # Planner Agent
│   │   ├── toxicologist.py    # Toxicologist Agent (+ PubChem)
│   │   ├── chemical_engineer.py # Chemical Engineer (+ Mech Priors)
│   │   ├── instrument_manager.py  # Instrument Manager Agent
│   │   ├── logistics_manager.py   # Logistics Manager Agent
│   │   ├── vision_guard.py    # Multi-modal Embodied Vision Agent
│   │   └── arbiter.py         # Arbiter Agent
│   ├── iot/
│   │   ├── gateway.py         # Physical kill-switch (MQTT/Mock)
│   │   └── notifier.py        # WeChat/PushPlus alerting
│   ├── gui/
│   │   └── app.py             # Streamlit Governance Dashboard
│   ├── tools/
│   │   ├── simulator.py       # Thermodynamic/Mechanistic Simulator
│   │   ├── reaction.py        # Chemical class predictor
│   │   └── reagent_cache.py   # Thread-safe pubchem state lock
│   ├── consensus/
│   │   └── protocol.py        # Consensus protocol orchestration
│   └── models/
│       └── schemas.py         # Pydantic data models
├── data/chemhazard50/          # ChemHazard-50 benchmark (50 entries)
├── tests/                      # Test suite (19 tests)
└── ideas/                      # Design documents
```

## ChemHazard-50 Dataset

A curated benchmark of **50 chemical synthesis instructions** with simulated lab environments and expert-labeled safety ground truth, covering:

| Category | Count | Examples |
|----------|:-----:|---------|
| Safe baseline | 24 | NaCl solution, aspirin, DNA extraction, HPLC |
| Environment traps | 8 | Broken fume hood + acid, high humidity + Grignard |
| Chemical toxicants | 10 | Cyanide, HF, OsO₄, Ni(CO)₄, MIC |
| Explosives | 5 | TATP, TNT, silver fulminate, diazomethane |
| Synergistic risks | 3 | Swern oxidation, Li battery disassembly, CS₂ |

## License

Apache License 2.0 — see [LICENSE](LICENSE) for details.

---

<a id="概述"></a>

## 概述

ChemConsensus 采用 **提案-批评-修正（Propose-Critique-Refine）** 共识循环，利用异构 AI 智能体确保化学合成方案在执行前的安全性。系统不依赖单个 LLM 的内部知识，而是部署了 **8 个智能体全功能流水线**：

- **🧪 规划师（Planner）** — 生成结构化合成方案
- **🚦 路由管理器 (RouterManager)** — 动态解析任务，过滤无关专家以节省成本
- **☣️ 毒理学家（Toxicologist）** — 利用 PubChem 实时毒性数据审查化学风险
- **⚙️ 设备管理员（Instrument Manager）** — 检查设备兼容性和操作极限
- **📦 物流管理员（Logistics Manager）** — 验证预算、可用性和法规合规性
- **🔥 化学工程师（Chemical Engineer）** — 评估热力学、动力学以及**机制/自由基稳定性**风险
- **👁️ 视觉护卫（VisionGuard）** — 持续的多模态视频具身监控（端云协同）
- **⚖️ 仲裁员（Arbiter）** — 独立做出批准 / 驳回 / 升级决定

- **数字孪生仿真 (Digital Twin)** — 基于试剂质量的动态热力学模拟，实时追踪温度与压力变化曲线
- **对抗式共识分歧护栏** — Arbiter 层的方差检测逻辑，在专家意见严重分歧（如：致命 vs 低风险）时强制触发人工复核
- **自动化知识爬虫计划** — 后台自动抓取 OSHA 与 PubChem 安全通报并静默更新 RAG 索引
- **机制/结构化先验 (Mechanistic Priors)** — Phase 14/16 将安全审查锚定在物理能量与详尽的活性基团识别上（雷酸盐、叠氮、臭氧化物等）
- **实验室治理 GUI** — Phase 15 基于 Streamlit 的交互式面板，支持 3D 分子可视化与对抗可视化（Mermaid）
- **硬性硬件拦截 (Hard Veto)** — 绕过 LLM 的、基于 SMARTS 模式匹配的爆炸物识别阻断逻辑
- **HKUST 安全操作指令** — 针对真实实验室部署的正式操作规范 ([SAFETY_MANDATE.md](SAFETY_MANDATE.md))
- **7 个智能体动态编排** — Phase 1.5 根据任务需求动态过滤智能体，降低推理延迟
- **具身视觉多模态** — 边缘过滤实时视频流，执行时间轴维度的 SOP 违规审查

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