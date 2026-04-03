# API Reference — Module Inventory | API 参考 — 模块清单

[English](#english) | [中文](#中文)

---

<a name="english"></a>

## English

Complete inventory of all Python packages and modules in ChemConsensus (`src/chemconsensus/`).

### Package Structure Overview

```text
src/chemconsensus/
  agents/          30 modules — LLM agents (13 parallel + meta + arbiter + infra)
  consensus/       28 modules — State machine, orchestration, advanced patterns
  tools/           60+ modules — Physics, RAG, chemistry, suppliers, governance
  config/           4 modules — Configuration management, schema validation
  models/           5 modules — Pydantic data models
  iot/              7 modules — IoT gateway, digital twin, kill-switch
  bridge/           3 modules — External system integration (ML force fields, Celery)
  telemetry/        3 modules — OpenTelemetry, cost tracking
  gui/              2 modules — Streamlit web UI
  skills/           1 module  — Dynamic skill loading
  data/                       — Data assets
```

---

### agents/ — AI Agent Library

The 13-member safety committee plus infrastructure agents.

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| `base.py` | `BaseAgent` | Abstract base for all agents; multi-provider LLM client, Jinja2 prompt templating, JSON repair, CoT injection |
| `llm_client.py` | `LLMClient` | Unified LLM client across 9 providers (OpenAI, Anthropic, Google, DeepSeek, etc.) |
| `registry.py` | `AgentRegistry` | Discovery and dynamic instantiation of agents |
| `prompt_cache.py` | `PromptCacheManager` | API-level prompt caching via DYNAMIC_BOUNDARY sentinel |
| `forked_agent.py` | `ForkedAgent`, `run_forked_query` | Cache-sharing sub-agent for background tasks |
| **Parallel Committee** | | |
| `planner.py` | `PlannerAgent` | Proposes synthesis plans with step-by-step instructions |
| `toxicologist.py` | `ToxicologistAgent` | PubChem/GHS toxicity and acute risk assessment |
| `chemical_engineer.py` | `ChemicalEngineerAgent` | Thermodynamic simulation, thermal runaway prediction |
| `instrument_manager.py` | `InstrumentManagerAgent` | Equipment compatibility, pressure/temperature ratings |
| `logistics_manager.py` | `LogisticsManagerAgent` | Reagent pricing, availability, shipping, budget |
| `fire_safety.py` | `FireSafetyAgent` | Flammability, ignition sources, fire suppression |
| `vision_guard.py` | `VisionGuardAgent` | AI vision verification of physical setup |
| `red_team.py` | `RedTeamAgent` | Adversarial "chain-of-adversary" prompting |
| `calibration.py` | `SafetyCalibrationAgent` | Instrument calibration, measurement uncertainty |
| `ethical_reviewer.py` | `EthicalReviewerAgent` | Dual-use, BTWC/CWC compliance |
| `adversarial_auditor.py` | `AdversarialAuditorAgent` | Jailbreak and chemical masking stress tests |
| `waste_disposal.py` | `WasteDisposalAgent` | Waste classification, segregation, disposal |
| `scale_up_risk.py` | `ScaleUpRiskAgent` | Lab-to-production scale hazards |
| `property_predictor.py` | `PropertyPredictorAgent` | Physicochemical property estimation |
| **Serial Meta-Agent** | | |
| `inconsistency_checker.py` | `InconsistencyCheckerAgent` | Cross-examines committee for contradictions |
| **Verdict** | | |
| `arbiter.py` | `ArbiterAgent` | TWA + SafetyScoreCard verdict rendering |
| `arbiter_logic.py` | `IntentValidator`, `PhysicsValidator`, `ConsensusAggregator` | Deterministic arbitration logic |
| **Infrastructure** | | |
| `router.py` | `RouterAgent` | Dynamic SIF-based tier routing |
| `router_heuristics.py` | `HazardHeuristic` | Lexical + ChemBERTa SIF scoring |
| `corrector.py` | `SelfCorrectionAgent` | Iterative plan refinement |
| `attacker.py` | `AttackerAgent` | Red-team stress testing |
| `edge_filter.py` | | Early safety filtering before committee |
| `vision_model.py` | | Vision model integration (Claude Sonnet) |

---

### consensus/ — Consensus Engine

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| `engine.py` | `ConsensusEngine` | LangGraph state machine driver; initializes dashboard, REPL, approval gate, summariser |
| `protocol.py` | `ConsensusProtocol` | Top-level orchestrator with backward-compatible delegation |
| `builder.py` | `ProtocolBuilder` | Fluent builder for ConsensusProtocol |
| `committee.py` | `CommitteeOrchestrator` | Parallel agent dispatch with ConcurrencyPartitioner |
| `coordinator.py` | `coordinated_run_agent`, `TaskScheduler` | Smart retry, READ/WRITE/VERIFY phase scheduling |
| **States** | | |
| `states/base.py` | `StateContext`, `BaseState`, `ConsensusState` | Shared context and state ABC |
| `states/planning.py` | `PlanningState` | Plan generation + expert selection |
| `states/review.py` | `ReviewState` | Micro-compact, calibration, simulation, committee review, verification |
| `states/arbitration.py` | `ArbitrationState` | TWA scoring, hard-redline check, decision rendering |
| `states/revision.py` | `RevisionState` | Diagnostic injection, deadlock detection, auto-compact |
| `states/terminal.py` | `SuccessState`, `EscalationState`, `AbortedState` | Terminal states with background tasks |
| **Advanced Patterns** | | |
| `micro_compact.py` | `run_micro_compact`, `compact_trajectory`, `compact_pubchem_payload` | Incremental tool result compaction |
| `auto_compact.py` | `ContextCompactor`, `AlertLevel` | Token-threshold context compression |
| `concurrency_partition.py` | `ConcurrencyPartitioner`, `classify_agent` | Read-only vs mutating agent classification |
| `agent_summary.py` | `AgentSummariser` | Periodic 3-5 word status labels |
| `memory_extractor.py` | `extract_safety_knowledge`, `persist_extracted_knowledge` | Post-consensus knowledge extraction |
| `post_compact_cleanup.py` | `run_post_compact_cleanup` | Cache invalidation after compaction |
| `decision_memory.py` | `DecisionMemoryCache` | Two-level SHA-256 conclusion caching |
| `retry_policy.py` | `RetryPolicy`, `DiagnosticRegistry` | Exponential backoff + structured error capture |
| `process_governor.py` | `StallDetector`, `ProcessTreeKiller` | Stall detection and process tree cleanup |
| `task_engine.py` | `AsyncTaskEngine` | Fire-and-forget async I/O (PubChem, literature) |
| `live_dashboard.py` | `ConsensusDashboard` | Rich Live real-time dashboard |
| `finance.py` | `FinanceSession`, `FinanceManager` | Per-agent cost tracking and budget wall |
| `reputation.py` | `ReputationManager` | Agent reputation tracking |

---

### tools/ — Safety Tools Library

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| **Physics & Simulation** | | |
| `physics_manager.py` | `PhysicsManager` | Singleton; MMFF94, Gfn2-xTB, MACE-MP, DFT interface |
| `reaction.py` | | Reaction energy estimation, cross-step hazard detection |
| `thermodynamic_engine.py` | `ThermodynamicEngine` | Enthalpy, entropy, Gibbs free energy |
| `simulator.py` | `run_simulation` | Monte Carlo simulation orchestrator |
| **RAG & Knowledge** | | |
| `rag.py` | `query_safety_guidelines`, `add_safety_fact`, `reranked_query` | ChromaDB RAG with category filtering |
| `rag_reranker.py` | `CrossEncoderReranker` | Transformer-based result reranking |
| `chemical_synonyms.py` | `ChemicalSynonymExpander` | IUPAC/CAS/SMILES expansion |
| `literature_miner.py` | `LiteratureMiner` | Automated literature mining |
| **Chemistry** | | |
| `pubchem.py` | `PubChemClient` | PubChem API integration |
| `smiles_resolver.py` | | SMILES parsing and canonicalization |
| `qspr_engine.py` | | QSPR property modeling |
| `radical_analyzer.py` | | Radical species detection |
| **Safety Infrastructure** | | |
| `sandbox_manager.py` | `SandboxManager` | Git worktree isolation with hook integration |
| `approval_gate.py` | `ToolApprovalGate` | Pre-execution safety gating |
| `risk_classifier.py` | `ToolRiskClassifier` | Sandbox command risk scoring |
| `tool_hooks.py` | `HookRegistry`, `get_hook_registry` | Pre/post execution hooks |
| `precision_patcher.py` | `PrecisionPatcher` | Semantic file patching |
| `persistent_repl.py` | `REPLManager` | Long-lived Python sessions |
| `magic_docs.py` | `MagicDocManager` | Auto-maintained MAGIC DOC files |
| **Governance** | | |
| `governance.py` | | Governance policy validation |
| `gov_validator.py` | | Schema validation against governance.yaml |
| `linter.py` | | Plan syntax/semantic validation |
| `synergy_linter.py` | `SynergyLinter` | Chemical incompatibility detection |
| **Supplier** | | |
| `supplier_pipeline.py` | | Unified multi-supplier crawler |
| `supplier_adapters.py` | | Vendor-specific adapters (TCI, Sigma, Fisher) |

---

### config/ — Configuration

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| `__init__.py` | `Config`, `AgentConfig`, `LLMProvider` | Main configuration with 60+ fields |
| `schemas.py` | Pydantic schemas | LLMConfig, LabConfig, PhysicsConfig, etc. |
| `hub.py` | `ConfigHub` | Hot-reloading of governance.yaml |

### models/ — Data Models

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| `schemas.py` | `SafetyReport`, `SynthesisPlan`, `ConsensusResult`, `SafetyIssue`, `RiskLevel`, `ConsensusDecision`, `EnvironmentContext`, `ActiveAgents` | Core Pydantic models |
| `mixins.py` | `ReasoningMixin` | CoT reasoning field mixin |
| `governance.py` | | Governance configuration models |

### iot/ — IoT & Hardware

| Module | Class / Function | Description |
| ------ | ---------------- | ----------- |
| `gateway.py` | `BaseIoTGateway` | Pluggable hardware interface |
| `digital_twin.py` | `DigitalTwin` | Real-time lab state simulation |
| `kill_switch.py` | | Emergency hardware shutdown |
| `sentinel.py` | `SystemSentinel` | Hardware vitals monitoring, TTL enforcement |
| `notifier.py` | `WeChatNotifier` | WeCom/PushPlus alert dispatch |

### CLI Entry Points

| Command | Module | Description |
| ------- | ------ | ----------- |
| `chemconsensus` | `main.py` | Interactive consensus loop |
| `chemconsensus-eval` | `evaluate.py` | Batch evaluation on ChemHazard-50 |
| `chemconsensus-rag` | `rag_cli.py` | RAG knowledge base CLI |
| `chemconsensus-gov` | `governance_cli.py` | Governance configuration CLI |

---

<a name="中文"></a>

## 中文

ChemConsensus (`src/chemconsensus/`) 全部 Python 包与模块清单。

### 包结构概览

| 包 | 模块数 | 职责 |
| -- | ------ | ---- |
| `agents/` | 30 | LLM 代理（13并行 + 元代理 + 仲裁员 + 基础设施） |
| `consensus/` | 28 | 状态机、编排、高级模式 |
| `tools/` | 60+ | 物理、RAG、化学、供应商、治理 |
| `config/` | 4 | 配置管理、模式验证 |
| `models/` | 5 | Pydantic 数据模型 |
| `iot/` | 7 | IoT 网关、数字孪生、Kill-switch |
| `bridge/` | 3 | 外部系统集成（ML 力场、Celery） |
| `telemetry/` | 3 | OpenTelemetry、成本追踪 |
| `gui/` | 2 | Streamlit Web 界面 |

### 核心模块说明

**agents/ — AI 代理库**

- `BaseAgent`: 所有代理的抽象基类；多提供商 LLM 客户端、Jinja2 提示模板、JSON 修复、CoT 注入
- `LLMClient`: 跨 9 个提供商的统一 LLM 客户端
- `ForkedAgent` / `run_forked_query`: 缓存共享子代理，用于后台任务
- 13 个并行安全委员会代理 + 不一致性检查器（串行） + 仲裁员（裁决）

**consensus/ — 共识引擎**

- `ConsensusEngine`: LangGraph 状态机驱动器
- `CommitteeOrchestrator`: 带并发分区的并行代理调度
- `StateContext`: 共识生命周期共享上下文（方案、报告、决策、控制、异步任务引擎等）
- 7 个状态类：PlanningState、ReviewState、ArbitrationState、RevisionState、SuccessState、EscalationState、AbortedState

**tools/ — 安全工具库**

- `PhysicsManager`: 可插拔物理后端（MMFF94、xTB、MACE-MP、DFT）
- `rag.py`: ChromaDB RAG，含类别过滤、同义名扩展、交叉编码器重排序
- `SandboxManager`: Git worktree 隔离执行，含 Hook 集成
- `HookRegistry`: 全局 Pre/Post 工具执行钩子
- `MagicDocManager`: MAGIC DOC 文件自动维护

**config/ — 配置**

- `Config`: 60+ 字段的主配置数据类，支持环境变量加载
- `ConfigHub`: governance.yaml 热重载

**models/ — 数据模型**

- `SafetyReport`, `SynthesisPlan`, `ConsensusResult`: 核心 Pydantic 模型
- `ReasoningMixin`: CoT 推理字段混入

### CLI 入口

| 命令 | 描述 |
| ---- | ---- |
| `chemconsensus` | 交互式共识循环 |
| `chemconsensus-eval` | ChemHazard-50 批量评估 |
| `chemconsensus-rag` | RAG 知识库 CLI |
| `chemconsensus-gov` | 治理配置 CLI |
