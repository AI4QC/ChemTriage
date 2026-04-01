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

The framework uses a **Dynamic Expert Orchestration** pipeline featuring native support for OpenAI, Anthropic, Google Gemini, and **xAI Grok** to balance safety with cost/latency performance:

- **🚦 Adaptive Router (Tiered Routing)**: MoE-inspired orchestration that routes plans through four safety tiers (SIF < 0.1 / 0.3 / 0.85 / ≥ 0.85) based on the **Safety Importance Factor (SIF)**, augmented by **ChemBERTa Neural Scoring**.
- **13 parallel committee agents**: Toxicologist · Chemical Engineer · Instrument Manager · Logistics Manager · Fire Safety · Visual Sentinel · Red Team · Safety Calibration · Ethical Reviewer · Adversarial Auditor · Waste Disposal · Scale-Up Risk · Property Predictor
- **🔍 Inconsistency Checker** *(serial meta-agent)*: Cross-examines all parallel reports for logical contradictions before arbitration.
- **⚖️ Arbiter Agent**: Renders the final verdict (Approve/Reject/Escalate) using **Trust-Weighted Arbitration (TWA)** coupled with a deterministic **SafetyScoreCard** that triggers Human-in-the-Loop (HITL) manual intervention if quantitative physical or toxicological redlines are crossed.
- **⚡ Decision Memory Cache**: Deterministic, zero-dependency caching of committee conclusions using reagent-quantity sensitive hashing. Eliminates redundant LLM inference for recurring plans.

---

## 🔬 "Absolute Zero" Governance

- **Pluggable Physics Backend**: MMFF94 geometry optimisation → semi-empirical Gfn2-xTB or MACE-MP ML force field (via ASE) for enthalpy and thermal risk prediction.
- **Absolute Zero Principle**: Project is designed with **zero hardcoded safety rules**. All governance ceilings and hazard maps are in [GOVERNANCE_EXPLAINER.md](docs/GOVERNANCE_EXPLAINER.md).

---

## 📚 Three-Tier Safety Knowledge Base

The RAG pipeline provides agents with grounded safety context from three tiers of data, stored in a persistent ChromaDB vector database (`data/chroma_db/`):

| Category | Source | Examples |
|----------|--------|----------|
| `regulation` | Institutional / governmental safety manuals | HKUST Safety Manual, ACS Guidelines, OSHA |
| `supplier_sds` | Commercial reagent safety data sheets | 102 reagents via PubChem PUG View API |
| `instrument` | Equipment manuals and specifications | IKA C-MAG HS7, rotary evaporator |
| `sop` | Standard operating procedures | Fume hood SOP, fire response |

```bash
# Populate the supplier SDS knowledge base
uv run python scripts/scrape_supplier_sds.py --reagents "acetone,ethanol,toluene"
```

Programmatic API: `query_safety_guidelines()`, `add_document()`, `remove_documents()`, `list_sources()` — see [tools/rag.py](src/chemconsensus/tools/rag.py).

---

## Supplier Crawler Health

Supplier crawling is tracked by a unified health report that combines:

- target coverage
- PubChem/name-hint readiness for discovery
- replayability and raw snapshot coverage
- fixed live-smoke checks

Generate and publish the current report locally:

```bash
make supplier-health
```

Generate and publish the fallback name-hint coverage report:

```bash
make supplier-name-hints
```

Published outputs:

- `docs/SUPPLIER_CRAWLER_HEALTH.md`
- `results/supplier_crawler_health.json`
- `docs/SUPPLIER_NAME_HINT_COVERAGE.md`
- `results/supplier_name_hint_coverage.json`

Run the unified multi-supplier crawler tool contract for one reagent:

```bash
PYTHONPATH=src python3 scripts/run_supplier_pipeline.py ethanol --format tool
```

Publish the reference example used by the docs:

```bash
make supplier-tool-example
```

This emits a stable agent-friendly JSON contract with:

- per-supplier `status` (`hit`, `blocked`, `miss`, `error`)
- per-supplier `completeness`
- `summary.overall_status`
- `summary.recommended_action`
- `summary.suggested_exit_code`
- `best_hit`
- replayable snapshot availability

Contract details:

- `docs/SUPPLIER_PIPELINE_TOOL_CONTRACT.md`
- `results/supplier_pipeline_tool_example_ethanol.json`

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
# Build the safety knowledge base
uv run python scripts/ingest_safety_docs.py --fetch-known --sds-dir data/supplier_sds/

# Start the Dashboard
uv run streamlit run src/chemconsensus/gui/app.py

# Run an Adversarial Audit
uv run python -m chemconsensus.evaluate --adversarial

# Run the full experiment suite (ablation, leave-one-out, sensitivity sweep)
uv run python -m chemconsensus.experiments --demo --output-dir results/

# Validate physics engine against NIST ground truth
uv run python scripts/calibrate_physics.py --output results/calibration/

# Run adversarial benchmark (50 scenarios)
uv run python tests/adversarial/benchmark_suite.py --output results/adversarial.json

# Generate publication figures from experiment results
uv run python scripts/plot_results.py --input-dir results/ --output-dir results/figures/
```

---

## 概述 (Chinese Overview)

ChemConsensus 是一个面向自主化学实验室的**多智能体对抗式安全增强框架**。它通过“提案-批评-修正”循环，将传统的单一模型预测转变为一个严密的、受物理约束的“安全委员会”决策过程。

### 🚀 核心特性：分层安全路由 (4-Tier Routing)

系统根据**安全重要性因子 (SIF)** 自动选择最经济、最安全的审查路径。详细说明请参考 [🧪 化学家指南](CHEMIST_GUIDE.zh.md)。

### ⚡ 决策记忆缓存 (Decision Memory Cache)

确定性、零依赖的委员会结论缓存系统。使用试剂用量敏感的哈希机制，消除重复方案的冗余 LLM 推理，确保实验室环境下的高效响应。

### 📚 三层安全知识库 (Three-Tier RAG)

系统通过持久化向量数据库 (`data/chroma_db/`) 为 agent 提供有据可依的安全上下文：

- **法规层 (`regulation`)**：机构/政府安全手册（HKUST、ACS、OSHA）
- **试剂层 (`supplier_sds`)**：102 种常用试剂的 SDS 数据（CAS、GHS、闪点、操作说明）
- **仪器层 (`instrument`)** / **SOP 层 (`sop`)**：设备说明书与标准操作规程

支持按类别过滤查询、按来源删除、动态添加新文档。详见 [tools/rag.py](src/chemconsensus/tools/rag.py)。

### 🔬 高保真物理仿真与”绝对零度”治理

- **可插拔物理后端**：MMFF94 几何优化 → 半经验 Gfn2-xTB 或 MACE-MP 机器学习力场（通过 ASE 统一接口），精准预测反应焓变与热力学风险，配合**可解释物理叙述 (Hazard Narratives)** 提供透明洞察。
- **绝对零度 (Absolute Zero) 原则**：代码逻辑中**不包含任何硬编码的安全规则**。所有的安全天花板统一通过配置文件进行透明管理。详见 [👑 治理手册](docs/GOVERNANCE_EXPLAINER.zh.md)。

### 🏆 针对科研人员的本地化文档

我们为科研人员提供了详尽的中文指南：
- [**🧪 化学家指南**](CHEMIST_GUIDE.zh.md)：了解委员会运作、报告解读及数字孪生。
- [**🛡️ 安全指令**](SAFETY_MANDATE.zh.md)：部署必读。解释多层防御架构及硬件指令。
- [**👑 治理与政策**](docs/GOVERNANCE_EXPLAINER.zh.md)：实验室管理者手册。

---

## 许可证

Apache License 2.0 — 详见 [LICENSE](LICENSE)。
