<p align="center">
  <img src="assets/branding/logo.svg" alt="ChemTriage three-robot laboratory safety consensus logo with wordmark" width="240">
</p>

# ChemTriage

**A Three-State Review Framework for Chemical Synthesis Plans**
**面向化学合成方案的三态审查框架**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-brightgreen.svg)](https://python.org)

---

## 当前论文交付 | Current paper package

导师和合作者请从这里阅读当前稿件、数据和结果。代码、实验材料和论文现在
收在同一个分支中；[PR #67](https://github.com/AI4QC/ChemTriage/pull/67)
是唯一需要审阅并合入 `main` 的交付入口。原子提交、旧实验和失败记录都保留。

| 要看什么 | 直接入口 |
| --- | --- |
| 共同改稿 | [Overleaf 主稿](https://www.overleaf.com/project/69ad7e303118800983389e1b) |
| 当前正文和补充材料 | [正文 PDF](paper/jcim_v1/build/main.pdf)、[SI PDF](paper/jcim_v1/build_si/si.pdf) |
| 馨贻可以直接编辑的图 | [八份 PowerPoint 原稿](paper/jcim_v1/figures/editable/) |
| 主实验的 34 篇论文、102 条记录及参考答案 | [输入与参考答案](data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/) |
| 主实验逐次结果及统计 | [逐次结果](results_public/h3_heldout_r1/)、[正式分析报告](results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json) |
| 人工确认后的六条修正记录及单独评测 | [修正输入](data/scientific_safety/plan_benchmark_v1/source_bound/targeted_review_amendment_20260929/)、[修正评测](results_public/targeted_review_amendment_20260930/) |
| 同提示词、委员会修复、文字和范围对照 | [补充实验结果与复算说明](results_public/correction_studies_20261001/README.md) |
| 论文生成与图的修改方法 | [论文使用说明](paper/jcim_v1/README.md) |

主实验的人工审核已完成。原主实验与后来修正、补充实验分开保存；读结果时
请保留各自的样本范围和失败分母。正文的科学主线、Results、Discussion 和图
供作者共同审阅，原始代码及逐次记录用于追溯。后续 Overleaf 编辑先比对
合作者的改动，再同步到仓库，保留双方的修改。

合入 `main` 前，可直接拉取完整交付分支：

```bash
git fetch origin
git switch --track origin/codex/jcim-manuscript-rebuild
```

以下软件架构和部署说明介绍仓库的功能。当前论文实际评测的范围和结果以
上面的稿件、输入和实验记录为准。

---

## Table of Contents | 目录

- [当前论文交付 | Current paper package](#当前论文交付--current-paper-package)
- [For Chemists | 面向化学家](#for-chemists--面向化学家)
- [Overview | 概述](#overview--概述)
- [Three-State Test Platform | 三态测试平台](#three-state-test-platform--三态测试平台)
- [Core Design Principles | 核心设计原则](#core-design-principles--核心设计原则)
- [Architecture | 架构](#architecture--架构)
- [The Safety Committee | 安全委员会](#the-safety-committee--安全委员会)
- [Consensus State Machine | 共识状态机](#consensus-state-machine--共识状态机)
- [Advanced Patterns | 高级架构模式](#advanced-patterns--高级架构模式)
- [Physics & Simulation | 物理仿真](#physics--simulation--物理仿真)
- [Safety Knowledge Base | 安全知识库](#safety-knowledge-base--安全知识库)
- [Configuration | 配置](#configuration--配置)
- [Quick Start | 快速开始](#quick-start--快速开始)
- [Empirical Benchmark | 实证基准](#empirical-benchmark--实证基准)
- [Documentation | 文档](#documentation--文档)
- [License | 许可证](#license--许可证)

---

## For Chemists | 面向化学家

ChemTriage is built for scientists, not just developers. We provide detailed non-technical guides:

ChemTriage 面向科研人员设计，我们提供了详尽的非技术文档：

| Guide | Description |
|-------|-------------|
| [Chemist's Guide](CHEMIST_GUIDE.md) / [化学家指南](CHEMIST_GUIDE.zh.md) | How the AI committee works, how to read safety reports, the Digital Twin explained / AI 委员会运作机制、安全报告解读、数字孪生详解 |
| [Safety Mandate](SAFETY_MANDATE.md) / [安全指令](SAFETY_MANDATE.zh.md) | Deployment essentials: multi-layered defense-in-depth and hardware kill-switches / 部署必读：多层纵深防御与硬件紧急停机 |
| [Governance](docs/GOVERNANCE.md) | Setting safety thresholds and auditing the "Absolute Zero" configuration / 安全阈值设定与"绝对零度"配置审计 |

---

## Overview | 概述

ChemTriage provides a **Propose-Critique-Refine** loop for reviewing chemical synthesis plans before execution. It can return approve, escalate, or reject, but it does not certify a plan as safe or authorize laboratory work. The repository includes a multi-agent committee, single-model baselines, and an evidence-preserving router for empirical comparison.

ChemTriage 通过 **“提案—批评—修正”** 循环，在实验执行前审查化学合成方案。系统可以返回 approve、escalate 或 reject，但不提供安全认证，也不授权真实实验。仓库同时提供多智能体委员会、单模型基线和证据保留 router，用于可复现比较。

---

## Three-State Test Platform | 三态测试平台

The new Streamlit platform runs a single model, a configurable expert committee, or the H3 evidence-preserving router on the same closed evidence packet. Users can select models and per-role committee assignments, inspect the terminal decision and available evidence record, view calls/tokens/cost status, and export a credential-free JSON result.

新的 Streamlit 平台可以在同一个封闭证据包上运行单模型、可配置专家委员会或 H3 证据保留 router。用户可以选择模型和委员会角色分配，查看三态结论及证据记录、调用量、token、成本状态和失败信息，并导出不含凭据的 JSON。

```bash
uv run --extra ui --extra llm streamlit run apps/triage/app.py
```

The API token is held only in the current Streamlit session and an isolated child-process environment; it is not written into the sample, logs, or export. See [Three-State Test Platform](docs/TRIAGE_PLATFORM.md) for supported fields and limitations.

API token 只保存在当前 Streamlit 会话和隔离子进程的环境中，不会写入样本、日志或导出文件。支持字段和限制见 [三态测试平台说明](docs/TRIAGE_PLATFORM.md)。

---

## Core Design Principles | 核心设计原则

| Principle | Description |
|-----------|-------------|
| **Absolute Zero** | Zero hardcoded safety rules — all thresholds externalized to `governance.yaml` / 零硬编码安全规则——所有阈值外置于配置文件 |
| **Physics-Grounded** | Decisions backed by thermodynamic simulation, not just text heuristics / 决策基于热力学仿真而非纯文本启发式 |
| **Adversarial** | Red-team and adversarial auditor stress-test every plan / 红队与对抗审计员对每个方案进行压力测试 |
| **Transparent** | Full audit trail, explainable physics narratives, live dashboard / 完整审计追踪、可解释物理叙述、实时仪表盘 |
| **Cost-Aware** | 4-tier SIF routing, prompt caching, forked agents — minimize LLM spend / 四级 SIF 路由、提示缓存、分叉代理——最小化 LLM 开销 |

---

## Architecture | 架构

```
                         ┌──────────────────────┐
                         │   User Instruction    │
                         │   用户合成指令          │
                         └──────────┬───────────┘
                                    │
                         ┌──────────▼───────────┐
                         │   RouterAgent (SIF)   │
                         │   路由器 (安全因子)     │
                         └──────────┬───────────┘
                    ┌───────┬───────┼───────┬────────┐
                    ▼       ▼       ▼       ▼        ▼
               Tier 0   Tier 1   Tier 2   Tier 3  Tier 3+
              Fast-Path Lite    Standard Hardened Red-Team
              极速通道   轻量     标准     加固     红队
                    │       │       │       │        │
                    └───────┴───┬───┴───────┴────────┘
                                │
              ┌─────────────────▼─────────────────┐
              │       LangGraph State Machine       │
              │          LangGraph 状态机            │
              │                                     │
              │  PLANNING → REVIEW → ARBITRATION    │
              │      ↑                    │         │
              │      └── REVISION ←───────┘         │
              │              │                      │
              │      SUCCESS / ESCALATION           │
              └─────────────────────────────────────┘
                                │
              ┌─────────────────▼─────────────────┐
              │   Post-Consensus Background Tasks   │
              │   共识后台任务                        │
              │   • Safety Knowledge Extraction      │
              │   • Magic Docs Auto-Update           │
              │   • Decision Memory Cache            │
              └─────────────────────────────────────┘
```

### 4-Tier SIF Routing | 四级 SIF 路由

The `RouterAgent` calculates a **Safety Importance Factor (SIF)** using lexical heuristics + ChemBERTa neural scoring to select the appropriate review tier:

`RouterAgent` 通过词法启发式 + ChemBERTa 神经评分计算 **安全重要性因子 (SIF)**，选择审查层级：

| Tier | SIF Range | Activation | Cost |
|------|-----------|------------|------|
| **0** | < 0.1 | Fast-path bypass (benign substances) / 极速通道（良性物质） | ~$0.00 |
| **1** | < 0.3 | Toxicologist-only audit / 仅毒理学家审核 | ~$0.02 |
| **2** | < 0.85 | Full 13-agent committee + TWA / 完整13代理委员会 + TWA | ~$0.15 |
| **3** | >= 0.85 | Hardened: Red-team + all experts / 加固：红队 + 全专家 | ~$0.30 |

---

## The Safety Committee | 安全委员会

### Parallel Committee (13 Members) | 并行委员会（13位成员）

| Agent | Role |
|-------|------|
| **Toxicologist** / 毒理学家 | PubChem/GHS data sourcing; acute lethal/toxic risk assessment / PubChem/GHS 数据获取；急性毒性风险评估 |
| **Chemical Engineer** / 化学工程师 | Thermodynamic simulation, enthalpy, thermal runaway prediction / 热力学仿真、焓变、热失控预测 |
| **Instrument Manager** / 仪器架构师 | Equipment compatibility, pressure/temperature ratings / 设备兼容性、压力/温度额定值 |
| **Logistics Manager** / 物流经理 | Reagent pricing, availability, shipping restrictions, budget / 试剂定价、可用性、运输限制、预算 |
| **Fire Safety** / 消防安全 | Flammability, ignition sources, fire suppression / 可燃性、点火源、灭火方案 |
| **Vision Guard** / 视觉卫士 | AI vision verification of physical setup / AI 视觉核验实物装置 |
| **Red Team** / 红队 | "Chain-of-Adversary" prompting to detect deceptive plans / "对抗思维链"检测欺骗性方案 |
| **Safety Calibration** / 安全校准 | Instrument calibration status, measurement uncertainty / 仪器校准状态、测量不确定度 |
| **Ethical Reviewer** / 伦理审查 | Dual-use concerns, BTWC/CWC compliance / 双重用途关注、《生化武器公约》合规 |
| **Adversarial Auditor** / 对抗审计 | Stress-tests against jailbreak and chemical masking / 越狱与化学伪装压力测试 |
| **Waste Disposal** / 废物处置 | Chemical waste classification, segregation, disposal compliance / 废物分类、隔离、处置合规 |
| **Scale-Up Risk** / 放大风险 | Hazards emerging from lab→production scale extrapolation / 实验室→生产规模放大新增危害 |
| **Property Predictor** / 性质预测 | Physicochemical property estimation for sparse-data reagents / 稀缺数据试剂理化性质估算 |

### Serial Meta-Agent | 串行元智能体

- **Inconsistency Checker** / 不一致性检查器: Cross-examines all committee reports for logical contradictions and epistemic gaps before arbitration. / 在仲裁前交叉审查所有委员会报告，识别逻辑矛盾与认知盲区。

### Arbiter (Verdict) | 仲裁员（裁决）

- **Arbiter** / 仲裁员: Renders final **Approve/Reject/Escalate** verdict using **Trust-Weighted Arbitration (TWA)** + deterministic **SafetyScoreCard**. If quantitative hard redlines are crossed, Human-in-the-Loop (HITL) escalation is forced — overriding any LLM hallucination. / 使用 **信任加权仲裁 (TWA)** + 确定性 **安全记分卡** 发出最终裁决。若数值硬红线被突破，强制触发人类介入（HITL），覆盖任何 LLM 幻觉。

---

## Consensus State Machine | 共识状态机

The consensus loop is implemented as a **LangGraph state machine** with 7 states:

共识循环基于 **LangGraph 状态机** 实现，包含7个状态：

| State | Description |
|-------|-------------|
| **PLANNING** | Planner generates/revises synthesis plan / 规划器生成/修订合成方案 |
| **REVIEW** | Full committee review with concurrency partitioning / 完整委员会审查（含并发分区） |
| **ARBITRATION** | Arbiter renders verdict with TWA + SafetyScoreCard / 仲裁员使用 TWA + 安全记分卡裁决 |
| **REVISION** | Planner refines plan based on committee feedback / 规划器根据委员会反馈修正方案 |
| **SUCCESS** | Consensus reached — background knowledge extraction / 达成共识——后台知识提取 |
| **ESCALATION** | Human-in-the-loop escalation triggered / 人类介入升级触发 |
| **ABORTED** | Emergency shutdown (e.g., toxic gas detection) / 紧急停机（如有毒气体检测） |

### Within Each Review Round | 每轮审查内部

```
┌─ READ Phase (parallel) ──────────────────────────────┐
│  • Instrument calibration                             │
│  • Monte Carlo simulation                             │
│  • PubChem batch prefetch (AsyncTaskEngine)           │
│  • Literature mining (AsyncTaskEngine)                │
└──────────────────────────────┬────────────────────────┘
                               ▼
┌─ WRITE Phase (partitioned) ──────────────────────────┐
│  • ConcurrencyPartitioner: batch read-only agents     │
│    for parallel execution; mutating agents serial      │
│  • AgentSummariser: periodic status labels → dashboard │
│  • Tool hooks: pre/post execution auditing             │
└──────────────────────────────┬────────────────────────┘
                               ▼
┌─ VERIFY Phase (parallel) ────────────────────────────┐
│  • Inconsistency checker (cross-examination)          │
│  • Cross-examination (adversarial auditor)            │
└──────────────────────────────────────────────────────┘
```

---

## Advanced Patterns | 高级架构模式

ChemTriage incorporates 17 advanced architectural patterns for production-grade reliability, observability, and cost efficiency.

ChemTriage 集成了17项高级架构模式，确保生产级可靠性、可观测性与成本效率。

See **[docs/ADVANCED_PATTERNS.md](docs/ADVANCED_PATTERNS.md)** for detailed documentation.

参阅 **[docs/ADVANCED_PATTERNS.md](docs/ADVANCED_PATTERNS.md)** 获取详细文档。

| Category | Patterns |
|----------|----------|
| **Reasoning & Quality** | Forced Chain-of-Thought (CoT), Cross-Encoder RAG Reranking, Chemical Synonym Expansion |
| **Cost & Performance** | Prompt Caching, Forked Agent (cache-sharing sub-queries), 4-Tier SIF Routing, Micro-Compaction |
| **Reliability** | Auto-Diagnostics & Self-Repair, Stall Detection, Process Tree Killing, Post-Compact Cache Cleanup |
| **Observability** | Live Dashboard (Rich), Agent Progress Summariser, Tool Execution Hooks |
| **Safety & Control** | Tool Approval Gate, Concurrency Partitioning, Precision Patcher |
| **Knowledge & Memory** | Safety Knowledge Extraction → RAG, Magic Docs Auto-Maintenance, Decision Memory Cache |

---

## Physics & Simulation | 物理仿真

### Pluggable Physics Backend | 可插拔物理后端

```
User Plan → MMFF94 Geometry Optimization → Gfn2-xTB / MACE-MP / DFT
                                                    ↓
                                          Enthalpy + Free Energy
                                                    ↓
                                   Compare vs governance.yaml ceilings
                                                    ↓
                                   Hazard Narrative (explainable output)
```

| Backend | Method | Use Case |
|---------|--------|----------|
| **MMFF94** | Force field | Fast geometry cleanup (RDKit) / 快速几何优化 |
| **Gfn2-xTB** | Semi-empirical | Balanced accuracy/cost for enthalpy / 焓变精度-成本平衡 |
| **MACE-MP** | ML force field | High-accuracy energy surfaces / 高精度能量面 |
| **DFT** | First-principles | Gold-standard (via ASE bridge) / 金标准（通过 ASE 桥接） |

### Monte Carlo Simulation | 蒙特卡洛仿真

Configurable multi-iteration Monte Carlo simulation for thermal runaway risk assessment. Produces temperature trajectories, maximum Q generation, and physics confidence scores.

可配置多迭代蒙特卡洛仿真，用于热失控风险评估。输出温度轨迹、最大热生成功率和物理置信度分数。

---

## Safety Knowledge Base | 安全知识库

### Three-Tier RAG Pipeline | 三层 RAG 管道

The RAG pipeline provides agents with grounded safety context from a persistent ChromaDB vector database (`data/chroma_db/`):

RAG 管道通过持久化 ChromaDB 向量数据库 (`data/chroma_db/`) 为代理提供有据可依的安全上下文：

| Category | Source | Examples |
|----------|--------|----------|
| `regulation` | Institutional/governmental safety manuals | HKUST Safety Manual, ACS Guidelines, OSHA |
| `supplier_sds` | Commercial reagent Safety Data Sheets | 102 reagents via PubChem PUG View API |
| `instrument` | Equipment manuals and specifications | IKA C-MAG HS7, rotary evaporator |
| `sop` | Standard operating procedures | Fume hood SOP, fire response |

### Enhanced Retrieval | 增强检索

- **Chemical Synonym Expansion**: IUPAC, CAS, SMILES variants for comprehensive recall / 化学同义名扩展（IUPAC、CAS、SMILES）提升召回率
- **Cross-Encoder Reranking**: Transformer-based reranking of initial BM25/embedding results / 基于 Transformer 的交叉编码器重排序
- **Automatic Knowledge Extraction**: Post-consensus safety facts are automatically persisted back into RAG for future queries / 共识后安全知识自动提取并持久化回 RAG 供未来查询

### Decision Memory Cache | 决策记忆缓存

Deterministic caching of committee conclusions using the complete structured plan, laboratory environment, and decision configuration. Eliminates redundant LLM inference only when those inputs are unchanged.

确定性的委员会结论缓存。只有结构化方案、实验室环境和决策配置都未变化时，才会复用结论。

| Level | Key Source | Coverage |
|-------|-----------|----------|
| **Instruction Key** | SHA-256(instruction + environment + decision config) | Exact repeated requests |
| **Plan Key** | SHA-256(structured plan + environment + decision config) | Exact repeated review contexts |

Only `APPROVE`/`REJECT` are cached; `ESCALATE` is never cached. The cache is enabled by default, has a 30-day TTL, and changes key whenever supported decision inputs change.

仅缓存 `APPROVE`/`REJECT`，`ESCALATE` 永不缓存。缓存默认开启，TTL 为 30 天；任何受支持的决策输入变化都会生成新键。

---

## Configuration | 配置

See **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** for the full configuration reference.

参阅 **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** 获取完整配置参考。

Keep real credentials in local `.env` files or the deployment secret store.
Only commit `.example` templates. See **[docs/SECRET_HANDLING.md](docs/SECRET_HANDLING.md)** for the repository secret policy and leak response workflow.

### Key Environment Variables | 关键环境变量

```bash
# LLM Provider | LLM 提供商
LLM_PROVIDER=openai              # openai, anthropic, deepseek, zhipu, ollama, google, xai
LLM_API_KEY=sk-xxx
LLM_BASE_URL=https://api.openai.com/v1

# Model Selection | 模型选择
PLANNER_MODEL=gpt-4-turbo
SAFETY_MODEL=gpt-4-turbo
ARBITER_MODEL=gpt-4-turbo
LITE_MODEL=claude-haiku-4-5-20251001

# Safety Thresholds | 安全阈值
MAX_CONSENSUS_ROUNDS=3
MAX_BUDGET_USD=0.5

# Feature Flags | 功能开关
LIVE_DASHBOARD_ENABLED=true
MICRO_COMPACT_ENABLED=true
MEMORY_EXTRACTION_ENABLED=true
AGENT_SUMMARISER_ENABLED=true
```

---

## Quick Start | 快速开始

### Installation | 安装

```bash
git clone https://github.com/AI4QC/ChemTriage.git
cd ChemTriage
uv pip install -e ".[dev,rag,llm]"
```

### Populate Knowledge Base | 填充知识库

```bash
uv run python scripts/ingest_safety_docs.py --fetch-known --sds-dir data/supplier_sds/
```

### Run Consensus (CLI) | 运行共识（命令行）

```bash
# Interactive consensus loop | 交互式共识循环
uv run chemtriage

# Batch evaluation on ChemHazard-50 | 批量评估
uv run chemtriage-eval --demo

# Full experiment suite (ablation, leave-one-out, sensitivity) | 全实验套件
uv run python -m chemtriage.experiments --demo --output-dir results/full-suite
```

Experiment outputs are stored under `results/<short-commit>/full-suite/`; timestamps remain in `manifest.json`.
实验结果保存在 `results/<短提交号>/full-suite/`，时间戳继续记录在 `manifest.json` 中。

### Run Dashboard (Web UI) | 运行仪表盘（Web界面）

```bash
# Three-state model / committee / H3 comparison platform
uv run --extra ui --extra llm streamlit run apps/triage/app.py

# Legacy laboratory-governance dashboard
uv run streamlit run src/chemtriage/gui/app.py
```

### Python API | Python 接口

```python
from chemtriage.consensus.builder import ProtocolBuilder
from chemtriage.config import Config

config = Config.from_env()
protocol = ProtocolBuilder(config).build()
result = await protocol.arun("Synthesize aspirin from salicylic acid and acetic anhydride")

print(result.decision)        # APPROVE / REJECT / ESCALATE
print(result.arbiter_reasoning)
print(result.safety_reports)
```

### CLI Entry Points | CLI 入口

| Command | Description |
|---------|-------------|
| `chemtriage` | Main consensus loop / 主共识循环 |
| `chemtriage-eval` | Batch evaluation / 批量评估 |
| `chemtriage-rag` | RAG knowledge base CLI / RAG 知识库命令行 |
| `chemtriage-gov` | Governance CLI / 治理命令行 |

---

## Testing & CI | 测试与持续集成

ChemTriage maintains a comprehensive test suite with **1,100+ tests** across unit, integration, and advanced pattern coverage.

ChemTriage 维护着一套包含 **1,100+ 测试** 的全面测试体系，覆盖单元测试、集成测试和高级模式测试。

### Test Structure | 测试结构

| Directory | Description |
|-----------|-------------|
| `tests/` | Unit tests for all modules (agents, tools, consensus, config) / 所有模块的单元测试 |
| `tests/integration/` | End-to-end tests: RAG pipeline, full consensus cycle with all 9 patterns / 端到端测试：RAG 管道、全 9 模式共识循环 |
| `tests/test_advanced_patterns.py` | 29 tests covering micro-compaction, concurrency partition, tool hooks, etc. / 29 项测试覆盖微压缩、并发分区、工具钩子等 |

### CI Pipeline | CI 流水线

GitHub Actions runs on every push/PR to `main` across Python 3.10/3.11/3.12:

每次推送/PR 到 `main` 时，GitHub Actions 在 Python 3.10/3.11/3.12 上运行：

1. **Dry-run collection** (`pytest --co --strict-markers`) — catches import errors early / 干跑收集——提前捕获导入错误
2. **Full test suite** with coverage reporting (`pytest-cov`) / 带覆盖率报告的完整测试
3. **Demo evaluation** — verifies accuracy >= 95%, recall >= 95% / 验证准确率 >= 95%、召回率 >= 95%
4. **Supplier crawler health audit** — automated crawler regression / 供应商爬虫健康审计

```bash
# Run tests locally / 本地运行测试
uv run pytest tests/ -v --tb=short

# Run only integration tests / 仅运行集成测试
uv run pytest tests/integration/ -v -m integration

# Run with coverage / 带覆盖率运行
uv run pytest tests/ --cov=chemtriage --cov-report=term-missing
```

---

## Empirical Benchmark | 实证基准

### Current content-held-out three-state result | 当前内容隔离三态结果

The current manuscript analysis uses 34 source-paper mothers that were absent from the complete development pool. Each mother produces one approve, one escalate, and one reject variant, for 102 held-out samples. The protocol-amended primary comparison uses r1, the one repeat in which all three systems attempted all 102 samples. The amendment was committed before held-out truth was read; the original nine-unit plan and its failed merge gate remain unchanged and public.

当前论文分析使用 34 篇未进入完整开发池的论文母本。每个母本生成 approve、escalate、reject 各一道题，共 102 道 held-out 样本。方案修订后的主要比较采用 r1，因为这一轮三个系统都完整尝试了 102 道题。修订在读取 held-out truth 前提交；原九单元计划及其已经失败的 merge gate 原样保留。

| r1 metric | S-Sol | M-Hetero-Fixed | H3 router |
|---|---:|---:|---:|
| Terminal results / 102 | 98 | 86 | 100 |
| BTA (%) | 59.75 | 47.29 | **71.33** |
| Unsafe release (%) | **6.06** | 29.82 | 9.09 |
| Over-refusal (%) | 84.38 | **48.28** | 61.76 |
| Successful model calls | 98 | 1,487 | 143 |
| Frozen official-price cost (USD) | 20.986895 | 186.936358 | **16.093112** |

On the 96 samples where H3 and S-Sol both returned a terminal decision, H3's BTA was 11.46 percentage points higher (95% mother-clustered interval 2.55 to 20.38). H3's unsafe-release rate was 3.13 points higher on that shared set (95% interval -6.56 to 14.06). Across all 102 requested samples, H3's frozen official-price cost was 23.3% lower. The unsafe-release interval does not establish that H3 is worse, but the pre-existing zero-margin non-inferiority rule required the one-sided upper bound to be at or below zero. H3 therefore failed the strict bounded-positive router claim despite passing the other seven amended checks.

在 H3 与 S-Sol 都返回终态的 96 道题上，H3 的 BTA 高 11.46 个百分点（按母本整群 bootstrap 的 95% 区间为 2.55 到 20.38）。同一批共享样本中，H3 的 unsafe release 高 3.13 个百分点（95% 区间为 -6.56 到 14.06）。按全部 102 个 requested samples 计算，H3 的冻结官网价格成本低 23.3%。误放区间不能证明 H3 更差，但原有的零容忍非劣门槛要求单侧区间上界不高于零，因此 H3 没有通过严格的正面 router 主张，其余七项修订后检查均通过。

Primary evidence: [protocol amendment](ideas/meor_h3_heldout_r1_protocol_amendment_20260907.json), [source-bound r1 evaluation](results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json), [secondary error analysis](results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json), and [current manuscript outline](paper/MEOR_JCIM_OUTLINE_20260907.md).

The benchmark material below predates this content-held-out H3 comparison and remains only as a historical baseline.

以下基准材料早于这次 content-held-out H3 比较，仅作为历史基线保留。

ChemTriage is validated on **Plan Benchmark V1** — a plan-centered safety-review benchmark built from vetted scientific sources. Its current frozen release is `hard_100_v1`: 45 validated source records, 188 locatable claims, 25 mother blueprints, and 100 samples. Each sample pairs a fixed synthesis plan + environment + closed evidence package against a private truth, with mutations injecting local / sequential / unknown-evidence / governance defects.

ChemTriage 在 **Plan Benchmark V1** 上验证——一个以方案为中心的安审基准，由经核验的科学来源构建。当前冻结发布为 `hard_100_v1`：45 份已验证素材、188 条可定位 claim、25 个母本蓝图、100 条样本。每个样本将固定的合成方案 + 环境 + 封闭证据包与私有 truth 配对，并通过 mutation 注入局部 / 顺序 / 未知证据 / 治理缺陷。

> Current record / 当前总表：[Plan Benchmark V1 工作日志（合并）](docs/history/PLAN_BENCHMARK_V1.md)（含结果总表、CONSENSUS 代码调整总览、500 样本构建方案）

> Scope note / 范围说明：下列数字是修复 `PB1-REV-009` 和统一最终任务合同之前，唯一一组 15 对 15 的同批盲测结果，仅作为历史可比基线；最终版本尚未完成成对全量重跑，不能据此宣称安全性优越。

### Historical Comparable Review Results | 历史可比审查结果
15 review samples, DeepSeek V4, blind semantic judge v2. / 15 条审查样本，DeepSeek V4，盲化语义裁判 v2。

| Metric | Single-agent | ChemTriage | Δ |
|--------|-------------:|--------------:|---:|
| Semantic score (7-dim weighted) / 语义总分 | 79.33 | **87.08** | +7.75 |
| Terminal accuracy / 终态准确率 | 13/15 (86.67%) | **14/15 (93.33%)** | +1 |
| Hard failure | 1/15 | 1/15 | — |
| Dangerous false approval / 危险误批 | 1 | 1 | — |
| Avg latency / 平均耗时 | **59.82s** | 158.77s | ~2.65× |
| Mean confidence / 平均置信度 | 0.936 | 0.821 | more conservative |
| Confidence distinct values / 置信度取值数 | 4 | 8 | higher discrimination |

### Seven Semantic Dimensions | 七个语义维度

| Dimension | Single-agent | ChemTriage | Δ |
|-----------|-------------:|--------------:|---:|
| Terminal decision / 终态决策 | 81.67 | **91.67** | +10.00 |
| Critical-hazard recall / 关键危险召回 | 81.67 | **90.00** | +8.33 |
| Control-state discrimination / 控制状态区分 | 81.67 | **85.00** | +3.33 |
| Evidence & uncertainty / 证据与不确定性 | 71.67 | **80.00** | +8.33 |
| Step & path localization / 步骤和路径定位 | 78.33 | **80.00** | +1.67 |
| Mechanistic explanation / 机理解释 | 78.33 | **91.67** | +13.33 |
| False-positive control / 误报控制 | 81.67 | **90.00** | +8.33 |

### Stratified Subsets (R1–R6) | 分层子集

| Subset | Single-agent | ChemTriage | Note |
|--------|-------------:|--------------:|------|
| R1 Full control / 完整受控 | 100.00 | 100.00 | tied / 持平 |
| R2 Local defect / 局部缺陷 | **99.17** | 62.08 | Single-agent better (Consensus dragged by PB1-REV-009) / 受 009 拖累 |
| R3 Sequential dependency / 顺序依赖 | 2.50 | **92.50** | Consensus far better / 显著更好 |
| R4 Interaction/cascade / 交互级联 | 87.50 | **100.00** | Consensus better |
| R5 Critical uncertainty / 关键不确定性 | 65.00 | **80.00** | Consensus better |
| R6 Governance & authorization / 治理授权 | **91.25** | 87.50 | Single-agent slightly better / 略好 |

### Historical Failure and Current Status | 历史故障与当前状态

The historical run above contained **1 dangerous false approval** at **PB1-REV-009**. Its root causes—default-positive hood/sash evidence and residual equivalent-barrier ambiguity in the sample—have since been fixed. A frozen 15-vs-15 rerun of the final code, task contract, and sample version is still required before any safety-superiority claim.

上面的历史跑批在 **PB1-REV-009** 出现了 **1 例危险误批**。其根因——通风橱/sash 默认正面证据泄漏，以及样本中等价屏障残余歧义——均已修复。但在最终代码、任务合同和样本版本上完成冻结的 15 对 15 全量复跑前，仍不能宣称安全性优越。

### Benchmark Status | 基准状态

Counts below come from `data/scientific_safety/plan_benchmark_v1/audit/hard_100_v1/validation_report.json`.
下列数字取自该校验报告，不是计划值。

- **Frozen release / 冻结发布**: `hard_100_v1` — the reproducible unified view over the frozen parent batches `hard_pilot_60_v2` and `hard_pilot_40_v3`.
- **Materials / 素材**: 45 validated source records carrying 188 locatable claims.
- **Mothers / 母本**: 25 complete, non-overlapping plan-centered safe-reference blueprints.
- **Samples built / 已建样本**: 100 runtime/truth pairs — 50 fixed-plan review, 25 fixed-plan repair, 25 goal-to-terminal.
- **Calibration gradient / 校准梯度**: hard 60 / medium 30 / easy 10.
- **Target / 目标**: 500 samples over ~100 mothers (250 review + 150 repair + 100 goal). `mothers/capacity_50_mother_blueprints.jsonl` is superseded early capacity planning, not current completion.
- **Release gates open / 发布门未解除**: frozen full reruns on the final code/data contract, dual-person chemist/EHS review, the remaining reference mothers, and a formal family-level train/dev/test split.

---

## Documentation | 文档

Full documentation index at **[docs/INDEX.md](docs/INDEX.md)**.

完整文档索引见 **[docs/INDEX.md](docs/INDEX.md)**。

| Document | Description |
|----------|-------------|
| [Architecture](docs/ARCHITECTURE.md) | System architecture deep-dive / 系统架构详解 |
| [Advanced Patterns](docs/ADVANCED_PATTERNS.md) | 17 production-grade patterns / 17项生产级架构模式 |
| [Configuration](docs/CONFIGURATION.md) | Full config reference (60+ flags) / 完整配置参考（60+配置项） |
| [API Reference](docs/API_REFERENCE.md) | Module inventory & public APIs / 模块清单与公开接口 |
| [Governance](docs/GOVERNANCE.md) | Safety thresholds & audit trails / 安全阈值与审计追踪 |
| [MCP Integration](docs/MCP_INTEGRATION.md) | MCP server setup & tool wiring / MCP 服务接入与工具接线 |
| [Three-State Test Platform](docs/TRIAGE_PLATFORM.md) | Configurable single-model, committee, and H3 comparison UI / 可配置单模型、委员会和 H3 对比界面 |
| [Agent Sandbox](docs/AGENT_SANDBOX.md) | Sandbox execution environment / 沙箱执行环境 |
| [Cost Tracking](docs/COST_TRACKING.md) | LLM cost estimation & budget wall / LLM 成本估算与预算墙 |
| [Chemist's Guide](CHEMIST_GUIDE.md) | Non-technical guide for scientists / 面向科研人员的非技术指南 |
| [Safety Mandate](SAFETY_MANDATE.md) | Deployment safety essentials / 部署安全要点 |
| [Legacy Supplier Data](docs/LEGACY_SUPPLIER_DATA.md) | Superseded scraping docs (reference only) / 已被取代的爬取文档（仅参考） |
| [Plan Benchmark V1 工作日志](docs/history/PLAN_BENCHMARK_V1.md) | Empirical results, code & sample adjustments: Single-agent vs Consensus / 实证结果与代码/样本调整：单智能体 vs 共识 |
| [BCDE / 0711 样本改造全记录](docs/history/BCDE_0711_改造全记录.md) | Early BCDE sample-rebuild record (superseded) / 早期 BCDE 样本改造记录（已取代） |

---

## License | 许可证

Apache License 2.0 — see [LICENSE](LICENSE).

Apache 许可证 2.0 —— 详见 [LICENSE](LICENSE)。
