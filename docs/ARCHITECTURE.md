# System Architecture | 系统架构

[English](#english) | [中文](#中文)

---

<a id="english"></a>

## English

### 1. High-Level Overview

ChemConsensus implements a **Multi-Agent Adversarial Framework** grounded in physical reality. It migrates safety checks from "textual heuristics" to "dynamic mechanism simulation." The system orchestrates 13+ specialized AI agents through a LangGraph-driven state machine to reach consensus on the safety of proposed chemical synthesis plans.

```
┌─────────────────────────────────────────────────────────────────┐
│                        Entry Points                              │
│  CLI (main.py) | Web UI (app.py) | MCP Server | Python API       │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│                   ConsensusProtocol                               │
│  Builder pattern (ProtocolBuilder) → wires all subsystems         │
│  Backward-compatible delegation wrappers                          │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│                   ConsensusEngine                                 │
│  LangGraph StateGraph with 7 states                               │
│  Manages dashboard, REPL, approval gate, agent summariser         │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│                      State Classes                                │
│  PlanningState → ReviewState → ArbitrationState → RevisionState   │
│                  SuccessState / EscalationState / AbortedState     │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────┬────────────┴────────────┬──────────────────────────┐
│  Agents     │  Tools                  │  Infrastructure           │
│  (agents/)  │  (tools/)               │  (iot/, bridge/, tel.)    │
│  13 parallel│  Physics, RAG, PubChem  │  IoT Gateway, Celery      │
│  + arbiter  │  Supplier, Governance   │  Kill-switch, Notifier    │
└─────────────┴─────────────────────────┴──────────────────────────┘
```

### 2. The Hierarchical Routing Pipeline

The `RouterAgent` calculates a **Safety Importance Factor (SIF)** to select a tier. SIF scoring combines:

1. **Lexical Heuristics** (`HazardHeuristic`): keyword-based hazard detection (explosives, CWC schedules, acute toxins)
2. **ChemBERTa Neural Scoring**: transformer-based chemical hazard classification
3. **Combined Score**: `max(lexical_sif, neural_sif)` — conservative by design

| Tier | SIF Range | Activation | Agents Active | Estimated Cost |
| ---- | --------- | ---------- | ------------- | -------------- |
| **0** | < 0.1 | Fast-Path bypass | 0 | ~$0.00 |
| **1** | < 0.3 | Lite-Path | Toxicologist only | ~$0.02 |
| **2** | < 0.85 | Standard committee | All 13 + Inconsistency Checker | ~$0.15 |
| **3** | >= 0.85 | Hardened + Red Team | All 13 + Red Team + Adversarial Auditor | ~$0.30 |

### 3. Consensus State Machine

The engine is a compiled LangGraph `StateGraph` with conditional edges:

```
PLANNING ──→ REVIEW ──→ ARBITRATION
    ▲                        │
    │            ┌───────────┼───────────┐
    │            ▼           ▼           ▼
    └──── REVISION      SUCCESS    ESCALATION
                                   ABORTED
```

**State Responsibilities:**

| State | Module | Key Operations |
| ----- | ------ | -------------- |
| **PLANNING** | `states/planning.py` | Generate synthesis plan via PlannerAgent; select active experts via RouterAgent; initialize calibration |
| **REVIEW** | `states/review.py` | Micro-compact prior round data; calibration + simulation (READ phase); committee review with ConcurrencyPartitioner (WRITE phase); inconsistency check + cross-examination (VERIFY phase) |
| **ARBITRATION** | `states/arbitration.py` | TWA scoring; SafetyScoreCard hard-redline check; decision rendering |
| **REVISION** | `states/revision.py` | Plan refinement with diagnostic context injection; deadlock detection (hash + semantic circuit breaker); auto-compact with post-compact cleanup |
| **SUCCESS** | `states/terminal.py` | Reputation update; autonomous learning; decision cache persistence; background safety knowledge extraction + magic docs update |
| **ESCALATION** | `states/terminal.py` | Risk-stratified escalation summary; hardware emergency shutdown; WeCom/PushPlus notification dispatch |
| **ABORTED** | `states/terminal.py` | Emergency abort (kill-switch triggered) |

### 4. Committee Orchestration

The `CommitteeOrchestrator` (committee.py) manages the parallel review lifecycle:

1. **Cache Stampede Prevention**: PubChem data is prefetched via `ReagentCache.prefetch()` before agents start, preventing N concurrent API hits for the same reagent.

2. **Health Check**: Each agent runs `health_check()` before invocation. Degraded agents produce a HIGH-risk fallback report.

3. **Concurrency Partitioning** (`ConcurrencyPartitioner`):
   - Agents classified as **read-only** (toxicologist, ethical_reviewer, chemical_engineer, etc.) are batched for parallel execution
   - Agents classified as **mutating** (planner, arbiter, corrector, router) force serial barriers
   - Emergency shutdown is checked after each batch — not deferred until all complete

4. **Emergency Interrupt**: If any agent sets `emergency_shutdown_triggered=True`, the IoT kill-switch hub executes an `ABORT` directive immediately.

5. **Coordinator Smart Retry**: Failed agents are retried via `coordinated_run_agent()` with exponential backoff and optional model fallback (e.g., switch from GPT-4 to Claude).

### 5. The Review Round Pipeline

Within each `ReviewState.execute()`, work is organized into three task-classified phases:

```
┌─ READ Phase (parallel via TaskScheduler) ─────────────────────┐
│                                                                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │ Calibration   │  │ Simulation   │  │ AsyncTaskEngine:     │ │
│  │ (calibrator   │  │ (Monte Carlo │  │  • pubchem_prefetch  │ │
│  │  .arun())     │  │  via Celery/ │  │  • literature_mining │ │
│  │               │  │  local)      │  │                      │ │
│  └──────────────┘  └──────────────┘  └──────────────────────┘ │
└───────────────────────────┬───────────────────────────────────┘
                            ▼
┌─ WRITE Phase (ConcurrencyPartitioner) ────────────────────────┐
│                                                                │
│  ┌─ Batch 1 (parallel, read-only) ──────────────────────────┐ │
│  │ Toxicologist | ChemEng | FireSafety | Ethics | ...        │ │
│  └───────────────────────────────────────────────────────────┘ │
│  ┌─ Batch 2 (serial, if any mutating agents) ───────────────┐ │
│  │ (none in standard committee — all safety agents read-only)│ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                │
│  AgentSummariser: periodic 3-5 word status → dashboard         │
│  HookRegistry: pre/post tool execution auditing                │
└───────────────────────────┬───────────────────────────────────┘
                            ▼
┌─ VERIFY Phase (parallel via TaskScheduler) ───────────────────┐
│                                                                │
│  ┌──────────────────────┐  ┌───────────────────────────────┐  │
│  │ Inconsistency Check   │  │ Cross-Examination             │  │
│  │ (InconsistencyChecker │  │ (Adversarial Auditor reviews  │  │
│  │  cross-examines all   │  │  disagreements if risk spread │  │
│  │  committee reports)   │  │  >= threshold)                │  │
│  └──────────────────────┘  └───────────────────────────────┘  │
└───────────────────────────────────────────────────────────────┘
```

### 6. High-Fidelity Physics Pipeline

The **Chemical Engineer** agent utilizes a pluggable simulator engine:

1. **Geometry Optimization**: `MMFF94` force field cleans up proposed step geometries (RDKit with fail-safe to prevent workflow halts).
2. **Unified ASE Core**: Universal ASE interface dispatches to `Gfn2-xTB`, `MACE-MP` ML force fields, or DFT for instantaneous enthalpy changes.
3. **Safety Crossover**: Results compared against `max_power_density_w_ml` ceiling from `governance.yaml`.
4. **Hazard Narratives**: `NarrativeRegistry` generates human-readable explanations of physics results.

### 7. Multi-Provider LLM Support

The `LLMClient` (agents/llm_client.py) provides a unified interface across 9 providers:

| Provider | API Style | Models |
| -------- | --------- | ------ |
| OpenAI | Native | GPT-4-Turbo, GPT-4o |
| Anthropic | Native | Claude Sonnet/Opus/Haiku |
| Google | Native | Gemini Pro/Ultra |
| DeepSeek | OpenAI-compatible | DeepSeek-V3 |
| Zhipu | OpenAI-compatible | GLM-4 |
| xAI | OpenAI-compatible | Grok |
| Ollama | OpenAI-compatible | Any local model |
| HuggingFace | Inference API | Any HF model |
| LiteLLM | Universal proxy | 100+ models |

Each agent can be independently configured with its own provider, model, temperature, and API key via `AgentConfig` overrides or `AGENT_KEY_MODEL` environment variables.

### 8. IoT & Hardware Integration

The `IoTOrchestrator` provides real-time lab monitoring:

- **Digital Twin**: Mirrors physical lab state (temperature, humidity, pressure, spatial zones)
- **Kill-Switch Hub**: Emergency hardware shutdown via `ActionDirective(tag=ABORT)`
- **Spatial Status**: Zone-level monitoring (fume hood, glovebox, bench areas)
- **WeCom/PushPlus Notifier**: Instant messaging alerts for escalation events

### 9. Cost Management

- **FinanceManager**: Per-agent LLM cost tracking with budget ceiling (`MAX_BUDGET_USD`)
- **CostTracker**: Aggregated spend by model with input/output/cache token breakdown
- **SIF Routing**: Automatically selects cheapest viable tier
- **Prompt Caching**: `PromptCacheManager` maximizes API cache hits via frozen prefix (`DYNAMIC_BOUNDARY` sentinel)
- **Forked Agents**: Background tasks share parent's prompt cache for ~90% token savings
- **Decision Memory Cache**: Zero-cost replay for recurring plans

### 10. Telemetry & Observability

- **OpenTelemetry**: Distributed tracing across all engine operations
- **Live Dashboard**: Real-time Rich Live console with agent status, round progress, and task engine state
- **Agent Summariser**: Periodic 3-5 word status labels pushed to dashboard
- **Diagnostic Registry**: Structured error reporting from tool failures fed back into revision prompts

### 11. Testing & CI

The project maintains **1,100+ tests** organized into three layers:

| Layer | Location | Scope |
| ----- | -------- | ----- |
| **Unit** | `tests/test_*.py` | Individual modules: agents, tools, config, cost tracking, routing |
| **Pattern** | `tests/test_advanced_patterns.py` | 29 tests for all 8 Phase-C modules (micro-compact, partitioner, hooks, etc.) |
| **Integration** | `tests/integration/` | End-to-end consensus cycles through the full LangGraph state machine |

**CI Pipeline** (`.github/workflows/ci.yml`):

1. **Dry-run** (`pytest --co --strict-markers`): catches import errors before running tests
2. **Full suite** with `pytest-cov`: coverage reports uploaded as artifacts
3. **Demo evaluation**: verifies accuracy >= 95% and recall >= 95% on ChemHazard50
4. **Supplier crawler health**: automated regression for 5-supplier pipeline

Integration tests verify all 9 advanced patterns compose correctly in a single consensus cycle, plus graceful degradation when individual patterns are disabled via feature flags.

---

<a id="中文"></a>

## 中文

### 1. 顶层概览

ChemConsensus 实现了基于物理现实的**多智能体对抗框架**。它将安全审查从简单的"文本启发式匹配"迁移到了"动态机制仿真"。系统通过 LangGraph 驱动的状态机编排 13+ 个专业 AI 代理，对化学合成方案的安全性达成共识。

### 2. 分层路由管道

`RouterAgent` 计算 **安全重要性因子 (SIF)** 以选择审查层级。SIF 评分结合：

1. **词法启发式** (`HazardHeuristic`): 基于关键词的危害检测（爆炸物、CWC 目录、急性毒物）
2. **ChemBERTa 神经评分**: 基于 Transformer 的化学危害分类
3. **综合评分**: `max(lexical_sif, neural_sif)` — 保守设计

| 层级 | SIF 范围 | 激活 | 活跃代理 | 估算成本 |
| ---- | -------- | ---- | -------- | -------- |
| **0** | < 0.1 | 极速通道 | 0 | ~$0.00 |
| **1** | < 0.3 | 轻量路径 | 仅毒理学家 | ~$0.02 |
| **2** | < 0.85 | 标准委员会 | 全部 13 + 不一致性检查 | ~$0.15 |
| **3** | >= 0.85 | 加固 + 红队 | 全部 13 + 红队 + 对抗审计 | ~$0.30 |

### 3. 共识状态机

引擎是编译后的 LangGraph `StateGraph`，包含条件边：

| 状态 | 模块 | 核心操作 |
| ---- | ---- | -------- |
| **PLANNING** | `states/planning.py` | 通过 PlannerAgent 生成合成方案；通过 RouterAgent 选择活跃专家；初始化校准 |
| **REVIEW** | `states/review.py` | 微压缩上轮数据；校准 + 仿真（READ阶段）；并发分区委员会审查（WRITE阶段）；不一致性检查 + 交叉询问（VERIFY阶段） |
| **ARBITRATION** | `states/arbitration.py` | TWA 评分；SafetyScoreCard 硬红线检查；裁决发出 |
| **REVISION** | `states/revision.py` | 带诊断上下文注入的方案修正；死锁检测（哈希 + 语义断路器）；自动压缩 + 压缩后清理 |
| **SUCCESS** | `states/terminal.py` | 声誉更新；自主学习；决策缓存持久化；后台安全知识提取 + 活文档更新 |
| **ESCALATION** | `states/terminal.py` | 风险分层升级摘要；硬件紧急停机；企微/PushPlus 通知 |
| **ABORTED** | `states/terminal.py` | 紧急中止（kill-switch 触发） |

### 4. 委员会编排

`CommitteeOrchestrator` (committee.py) 管理并行审查生命周期：

1. **缓存踩踏预防**: PubChem 数据在代理启动前通过 `ReagentCache.prefetch()` 预取，防止 N 个并发 API 请求击中同一试剂。
2. **健康检查**: 每个代理调用前运行 `health_check()`。退化的代理产出 HIGH 风险回退报告。
3. **并发分区** (`ConcurrencyPartitioner`):
   - **只读**代理（毒理学家、伦理审查、化学工程师等）批量并行执行
   - **写入**代理（规划器、仲裁员、校正器、路由器）强制串行屏障
   - 每批次执行后立即检查紧急停机——不推迟到全部完成
4. **紧急中断**: 任何代理设置 `emergency_shutdown_triggered=True`，IoT kill-switch 立即执行 `ABORT` 指令。
5. **协调器智能重试**: 失败代理通过 `coordinated_run_agent()` 指数退避重试，可选模型回退。

### 5. 审查轮次管道

每次 `ReviewState.execute()` 内部，工作组织为三个任务分类阶段：

- **READ 阶段**（并行）: 仪器校准、蒙特卡洛仿真、PubChem 批量预取、文献挖掘
- **WRITE 阶段**（分区）: ConcurrencyPartitioner 分批执行委员会代理；AgentSummariser 推送状态标签
- **VERIFY 阶段**（并行）: 不一致性检查器交叉审查 + 对抗审计员（当风险评估分歧 >= 阈值时触发）

### 6. 高保真物理管道

**化学工程师**代理使用可插拔仿真引擎：

1. **几何优化**: `MMFF94` 力场修正构型（RDKit 容错隔离）
2. **统一 ASE 接口**: 调度 `Gfn2-xTB`、`MACE-MP` 或 DFT 计算瞬时焓变
3. **安全红线**: 结果与 `governance.yaml` 中的功率密度天花板比对
4. **危害叙述**: `NarrativeRegistry` 生成人类可读的物理结果解释

### 7. 多提供商 LLM 支持

`LLMClient` 提供跨 9 个提供商的统一接口：OpenAI、Anthropic、Google、DeepSeek、智谱、xAI、Ollama、HuggingFace、LiteLLM。每个代理可独立配置提供商、模型、温度和 API 密钥。

### 8. IoT 与硬件集成

`IoTOrchestrator` 提供实时实验室监控：数字孪生、Kill-Switch 枢纽、空间区域状态、企微/PushPlus 通知。

### 9. 成本管理

- **FinanceManager**: 逐代理 LLM 成本追踪 + 预算天花板
- **SIF 路由**: 自动选择最经济可行的层级
- **提示缓存**: `PromptCacheManager` 通过冻结前缀最大化 API 缓存命中
- **分叉代理**: 后台任务共享父代理提示缓存，节省 ~90% token
- **决策记忆缓存**: 重复方案零成本重放

### 10. 遥测与可观测性

- **OpenTelemetry**: 跨所有引擎操作的分布式追踪
- **实时仪表盘**: Rich Live 控制台，展示代理状态、轮次进度、任务引擎状态
- **代理摘要器**: 定期推送 3-5 词状态标签到仪表盘
- **诊断注册表**: 工具故障结构化错误报告，回注修正提示

### 11. 测试与持续集成

项目维护 **1,100+ 测试**，组织为三层：

| 层级 | 位置 | 范围 |
| ---- | ---- | ---- |
| **单元测试** | `tests/test_*.py` | 各独立模块：代理、工具、配置、成本追踪、路由 |
| **模式测试** | `tests/test_advanced_patterns.py` | 29 项测试覆盖全部 8 个 Phase-C 模块（微压缩、分区器、钩子等） |
| **集成测试** | `tests/integration/` | 通过完整 LangGraph 状态机的端到端共识循环 |

**CI 流水线** (`.github/workflows/ci.yml`)：

1. **干跑** (`pytest --co --strict-markers`)：在正式运行前捕获导入错误
2. **完整测试** + `pytest-cov`：覆盖率报告上传为 artifact
3. **演示评估**：验证 ChemHazard50 准确率 >= 95%、召回率 >= 95%
4. **供应商爬虫健康检查**：五供应商管道自动回归

集成测试验证全部 9 个高级模式在单次共识循环中正确组合，并验证通过特性标志禁用单个模式时的优雅降级。
