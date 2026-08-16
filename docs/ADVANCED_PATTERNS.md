# Advanced Architectural Patterns | 高级架构模式

[English](#english) | [中文](#中文)

---

<a name="english"></a>

## English

ChemConsensus incorporates 17 production-grade architectural patterns organized into six categories. Each pattern is independently toggleable via configuration flags.

### Category 1: Reasoning & Quality

#### 1.1 Forced Chain-of-Thought (CoT)

**Module**: `models/mixins.py` (ReasoningMixin), `agents/base.py`
**Config**: Always enabled (core reasoning quality)

Forces all LLM responses to begin with structured reasoning before conclusions. Implemented via:

- `ReasoningMixin`: Pydantic mixin adding `reasoning: str` field to 5 core output schemas (SafetyReport, SynthesisPlan, ConsensusResult, etc.)
- Central injection in `BaseAgent.acall_llm()`: appends CoT instruction to every system prompt — no per-agent modification needed
- Ensures the LLM "thinks aloud" before rendering safety verdicts, reducing hallucination risk

#### 1.2 Cross-Encoder RAG Reranking

**Module**: `tools/rag_reranker.py` (CrossEncoderReranker)
**Config**: `RAG_RERANKING_ENABLED` (default: false — requires `sentence-transformers`)

Initial BM25/embedding retrieval returns many candidates. The cross-encoder reranker uses a transformer model to score (query, document) pairs for semantic relevance, producing significantly better safety context for agents.

**Pipeline**: Query -> BM25 + Embedding retrieval (N candidates) -> Cross-encoder scoring -> Top-K results

#### 1.3 Chemical Synonym Expansion

**Module**: `tools/chemical_synonyms.py` (ChemicalSynonymExpander)
**Config**: `RAG_SYNONYM_EXPANSION` (default: true)

Expands chemical queries with IUPAC names, CAS numbers, and SMILES representations. This dramatically improves RAG recall — a query for "ethanol" also searches for "ethyl alcohol", "64-17-5", and "CCO".

---

### Category 2: Cost & Performance

#### 2.1 Prompt Caching

**Module**: `agents/prompt_cache.py` (PromptCacheManager), `agents/llm_client.py`
**Config**: `PROMPT_CACHE_ENABLED` (default: true)

Maximizes API-level prompt cache hits by splitting messages at a `DYNAMIC_BOUNDARY` sentinel:
- **Static prefix** (system prompt + CoT instruction): byte-identical across calls, cached by the API
- **Dynamic suffix** (user message, per-request context): varies per call
- Reduces input token cost by up to 90% on Anthropic and OpenAI APIs

#### 2.2 Forked Agent (Cache-Sharing Sub-Queries)

**Module**: `agents/forked_agent.py` (ForkedAgent, run_forked_query)
**Config**: `FORKED_AGENT_ENABLED` (default: true)

Creates lightweight sub-agents that inherit the parent's config and model settings, ensuring prompt cache compatibility. Used by:
- **AgentSummariser**: fast LLM calls for 3-5 word status labels
- **MemoryExtractor**: post-consensus safety knowledge extraction
- **MagicDocManager**: background documentation updates

```python
# One-shot forked query (convenience function)
result = await run_forked_query(
    config=config,
    system_prompt="Extract safety facts as JSON array.",
    user_message=session_summary,
    model="claude-haiku-4-5-20251001",
    temperature=0.1,
)
```

#### 2.3 Micro-Compaction

**Module**: `consensus/micro_compact.py`
**Config**: `MICRO_COMPACT_ENABLED` (default: true)

Incrementally compacts large tool outputs between consensus rounds. Unlike full auto-compact (a last resort), micro-compaction runs after every round and targets specific data:

| Target | Strategy | Savings |
| ------ | -------- | ------- |
| Simulation trajectories | Keep last 3 steps + summary of max temp/Q | ~70% |
| PubChem JSON payloads | Strip to safety-critical fields (GHS, CAS, hazard codes) | ~80% |
| Prior safety reports | Replace with one-line digests (agent, risk, issue count) | ~90% |
| History entries | Cap at last 2 rounds | Variable |

#### 2.4 Decision Memory Cache

**Module**: `consensus/decision_memory.py`
**Config**: `DECISION_MEMORY_ENABLED` (default: false), `DECISION_MEMORY_TTL_DAYS` (default: 30)

Opt-in replay for an unchanged review context. Two-level SHA-256 keying:
- **Instruction key**: normalized instruction + full environment + decision configuration
- **Plan key**: full structured plan + full environment + decision configuration

Trace-only fields and credentials do not affect keys. Only `APPROVE`/`REJECT` are cached; `ESCALATE` is never cached. TTL is enforced.

---

### Category 3: Reliability

#### 3.1 Auto-Diagnostics & Self-Repair

**Module**: `consensus/retry_policy.py` (RetryPolicy, DiagnosticRegistry)
**Config**: `LLM_MAX_RETRIES` (default: 3), `LLM_RETRY_BACKOFF` (default: 2.0)

When a tool or agent call fails:
1. `DiagnosticRegistry` captures structured error context (tool name, error type, stack trace)
2. On next revision round, diagnostic context is injected into the planner's prompt
3. Retry with exponential backoff + optional model fallback

#### 3.2 Stall Detection & Process Governance

**Module**: `consensus/process_governor.py` (StallDetector, ProcessTreeKiller)
**Config**: `STALL_DETECTION_THRESHOLD_S` (default: 45.0), `AUTO_BACKGROUND_BUDGET_MS` (default: 15000)

- **StallDetector**: Monitors task elapsed time vs threshold. Stalled tasks are flagged for auto-backgrounding.
- **ProcessTreeKiller**: When sandbox commands timeout, kills the entire process tree (not just the parent PID). Uses `grace_period_s` for clean shutdown before SIGKILL.

#### 3.3 Post-Compact Cache Cleanup

**Module**: `consensus/post_compact_cleanup.py`
**Config**: `POST_COMPACT_CLEANUP_ENABLED` (default: true)

After any compaction event, systematically invalidates caches that may hold stale references:

| Cache | Action | Reason |
| ----- | ------ | ------ |
| `plan_history_hashes` | Reset to current plan only | Prevent false deadlock detection |
| `plan_length_history` | Clear | Reset semantic circuit breaker |
| `round_digests` | Trim to last 2 | Keep recent context only |
| `diagnostic_registry` | Clear (full compact only) | Stale tool error references |
| `task_engine` terminal tasks | Cleanup | Free memory |
| `linter_state` | Reset (full compact only) | May reference compacted plan data |
| `stall_detector` | Clear stalled set | Stale task references |

---

### Category 4: Observability

#### 4.1 Live Dashboard

**Module**: `consensus/live_dashboard.py` (ConsensusDashboard)
**Config**: `LIVE_DASHBOARD_ENABLED` (default: true)

Real-time Rich Live console dashboard showing:
- Current state machine state and round number
- Per-agent progress (status, elapsed time)
- Task engine summary (pending/running/completed tasks)
- Cost accumulation

#### 4.2 Agent Progress Summariser

**Module**: `consensus/agent_summary.py` (AgentSummariser)
**Config**: `AGENT_SUMMARISER_ENABLED` (default: true), `AGENT_SUMMARISER_INTERVAL_S` (default: 30.0)

Background task that periodically generates 3-5 word status labels for running agents using a fast LLM model (Haiku-class). Labels are chemistry-specific:

- Good: "Analysing ethanol toxicity", "Checking exotherm limits", "Reviewing CWC compliance"
- Bad: "Processing data" (too vague), "Reviewed the plan" (wrong tense)

Tracking is started before committee dispatch and stopped after review completion. Labels are pushed to the Live Dashboard.

#### 4.3 Tool Execution Hooks

**Module**: `tools/tool_hooks.py` (HookRegistry)
**Config**: `TOOL_HOOKS_ENABLED` (default: true)

Pre/post execution hooks for any tool, matched by glob patterns:

```python
registry = get_hook_registry()

# Block dangerous commands
registry.register_pre_hook("sandbox_*", security_checker)

# Audit all tool executions
registry.register_post_hook("*", audit_logger)
```

Features:
- Glob pattern matching (`fnmatch`) for tool names
- Supports both sync and async hook callables
- Timeout enforcement per hook (default 10s)
- Pre-hooks can block execution; post-hooks can modify output
- All three sandbox paths (success, timeout, error) trigger post-hooks for complete audit trails

---

### Category 5: Safety & Control

#### 5.1 Tool Approval Gate

**Module**: `tools/approval_gate.py` (ToolApprovalGate), `tools/risk_classifier.py` (ToolRiskClassifier)
**Config**: `TOOL_APPROVAL_MODE` (default: "auto_safe")

Three approval modes:
- **interactive**: All tool calls require human approval
- **auto_safe**: Low/medium risk auto-approved; high/critical require human approval
- **bypass**: All calls auto-approved (testing only)

`ToolRiskClassifier` scores sandbox commands based on keywords (e.g., `rm`, `curl`, `pip install` = higher risk).

#### 5.2 Concurrency Partitioning

**Module**: `consensus/concurrency_partition.py` (ConcurrencyPartitioner)
**Config**: `CONCURRENCY_PARTITION_ENABLED` (default: true)

Auto-classifies agents by their side-effect profile:

| Classification | Agents | Execution |
| -------------- | ------ | --------- |
| **Read-only** | toxicologist, ethical_reviewer, chemical_engineer, fire_safety, waste_disposal, adversarial_auditor, inconsistency_checker, scale_up_risk, property_predictor, red_team, vision_guard, logistics_manager, calibration, instrument_manager | Parallel batch |
| **Mutating** | planner, arbiter, corrector, router | Serial barrier |

Emergency shutdown is checked after each batch completes — never deferred to end.

#### 5.3 Precision Patcher

**Module**: `tools/precision_patcher.py` (PrecisionPatcher)
**Config**: Available in sandbox operations

Semantic file patching within sandboxes. Applies targeted edits to files using fuzzy matching, avoiding the need for agents to rewrite entire files.

---

### Category 6: Knowledge & Memory

#### 6.1 Safety Knowledge Extraction

**Module**: `consensus/memory_extractor.py`
**Config**: `MEMORY_EXTRACTION_ENABLED` (default: true)

After successful consensus, a forked agent extracts durable safety lessons from the session:

1. Builds session summary (plan, decision, safety reports, round count)
2. LLM extracts up to 10 specific, actionable safety facts (reagent names, temperature thresholds, risk levels)
3. Facts persisted to ChromaDB via `add_safety_fact()` for future RAG queries
4. Falls back to file-based persistence if ChromaDB unavailable

Example extracted facts:
- "Reagent X is unstable above 60C (discovered in 3 consensus rounds)"
- "Combination of A + B produces toxic gas (flagged by adversarial auditor)"

#### 6.2 Magic Docs Auto-Maintenance

**Module**: `tools/magic_docs.py` (MagicDocManager)
**Config**: `MAGIC_DOCS_ENABLED` (default: true)

Files marked with `# MAGIC DOC: <title>` are automatically updated by a background agent after each consensus round. Creates living safety documentation that evolves with the project's knowledge.

Rules:
- New findings appended under appropriate sections (never removes existing content)
- Header must be preserved (LLM output validated before writing)
- Date-stamped with round number
- Scans `./` and `docs/` directories for `.md` files
- Background task — never blocks the main consensus loop

#### 6.3 Persistent REPL

**Module**: `tools/persistent_repl.py` (REPLManager)
**Config**: Initialized by ConsensusEngine

Long-lived Python sessions for agent-assisted computation. RDKit sessions persist across calls, caching molecular objects and computed properties. Max 5 concurrent sessions, automatically shutdown on engine exit.

---

<a name="中文"></a>

## 中文

ChemConsensus 集成了 17 项生产级架构模式，分为六大类别。每项模式均可通过配置开关独立控制。

### 类别一：推理与质量

#### 1.1 强制链式思维 (CoT)

**模块**: `models/mixins.py`、`agents/base.py`

强制所有 LLM 响应先输出结构化推理再给出结论。通过 `ReasoningMixin` 为 5 个核心输出模式添加 `reasoning` 字段，在 `BaseAgent.acall_llm()` 中央注入 CoT 指令——无需修改任何代理文件。

#### 1.2 交叉编码器 RAG 重排序

**模块**: `tools/rag_reranker.py`
**配置**: `RAG_RERANKING_ENABLED`（默认关闭，需 `sentence-transformers`）

使用 Transformer 模型对 (查询, 文档) 对进行语义相关性评分，显著提升检索精度。

#### 1.3 化学同义名扩展

**模块**: `tools/chemical_synonyms.py`
**配置**: `RAG_SYNONYM_EXPANSION`（默认开启）

将化学查询扩展为 IUPAC 名称、CAS 号、SMILES 表示，大幅提升 RAG 召回率。

---

### 类别二：成本与性能

#### 2.1 提示缓存

**模块**: `agents/prompt_cache.py`、`agents/llm_client.py`
**配置**: `PROMPT_CACHE_ENABLED`（默认开启）

通过 `DYNAMIC_BOUNDARY` 哨兵分割消息为静态前缀（可缓存）和动态后缀（每次变化），输入 token 成本降低可达 90%。

#### 2.2 分叉代理（缓存共享子查询）

**模块**: `agents/forked_agent.py`
**配置**: `FORKED_AGENT_ENABLED`（默认开启）

创建轻量子代理，继承父代理的配置和模型设置，确保提示缓存兼容性。用于代理摘要器、记忆提取器、活文档管理器。

#### 2.3 微压缩

**模块**: `consensus/micro_compact.py`
**配置**: `MICRO_COMPACT_ENABLED`（默认开启）

在共识轮次之间增量压缩大型工具输出：仿真轨迹保留最后3步+摘要、PubChem 负载剥离至安全关键字段（GHS、CAS、危害代码）、历史安全报告替换为单行摘要。

#### 2.4 决策记忆缓存

**模块**: `consensus/decision_memory.py`
**配置**: `DECISION_MEMORY_ENABLED`（默认关闭）、`DECISION_MEMORY_TTL_DAYS`（默认30天）

只有完整审查上下文不变时才重放。指令键和方案键都包含完整环境与决策配置；仅缓存 APPROVE/REJECT。

---

### 类别三：可靠性

#### 3.1 自动诊断与自修复

**模块**: `consensus/retry_policy.py`
**配置**: `LLM_MAX_RETRIES`（默认3次）、`LLM_RETRY_BACKOFF`（默认2.0）

工具失败时捕获结构化诊断上下文，在下一修正轮次注入规划器提示，指数退避重试+可选模型回退。

#### 3.2 停滞检测与进程治理

**模块**: `consensus/process_governor.py`
**配置**: `STALL_DETECTION_THRESHOLD_S`（默认45秒）

`StallDetector` 监控任务耗时。`ProcessTreeKiller` 在沙箱命令超时时杀死整个进程树（不仅是父 PID），先优雅关闭再 SIGKILL。

#### 3.3 压缩后缓存清理

**模块**: `consensus/post_compact_cleanup.py`
**配置**: `POST_COMPACT_CLEANUP_ENABLED`（默认开启）

压缩事件后系统性失效可能持有陈旧引用的缓存：计划哈希历史、语义断路器、轮次摘要、诊断注册表、任务引擎、linter 状态、停滞检测器。幂等设计，安全多次调用。

---

### 类别四：可观测性

#### 4.1 实时仪表盘

**模块**: `consensus/live_dashboard.py`
**配置**: `LIVE_DASHBOARD_ENABLED`（默认开启）

Rich Live 实时控制台：状态机状态、轮次号、逐代理进度、任务引擎摘要、成本累积。

#### 4.2 代理进度摘要器

**模块**: `consensus/agent_summary.py`
**配置**: `AGENT_SUMMARISER_ENABLED`（默认开启）、`AGENT_SUMMARISER_INTERVAL_S`（默认30秒）

后台任务定期生成 3-5 词化学领域相关状态标签（如"分析乙醇毒性"、"检查放热限值"），推送至仪表盘。

#### 4.3 工具执行钩子

**模块**: `tools/tool_hooks.py`
**配置**: `TOOL_HOOKS_ENABLED`（默认开启）

基于 glob 模式匹配的 pre/post 执行钩子。支持同步/异步回调、超时强制。沙箱的成功、超时、错误三条路径均触发 post-hook，确保完整审计追踪。

---

### 类别五：安全与控制

#### 5.1 工具审批门

**模块**: `tools/approval_gate.py`、`tools/risk_classifier.py`
**配置**: `TOOL_APPROVAL_MODE`（默认 "auto_safe"）

三种审批模式：interactive（全部人工审批）、auto_safe（低/中风险自动放行）、bypass（全部放行，仅测试用）。

#### 5.2 并发分区

**模块**: `consensus/concurrency_partition.py`
**配置**: `CONCURRENCY_PARTITION_ENABLED`（默认开启）

自动将代理分为只读（14个安全审查代理→并行批次）和写入（4个控制代理→串行屏障）。每批次后立即检查紧急停机。

#### 5.3 精确补丁器

**模块**: `tools/precision_patcher.py`

沙箱内语义文件补丁。使用模糊匹配进行定向编辑，避免代理重写整个文件。

---

### 类别六：知识与记忆

#### 6.1 安全知识自动提取

**模块**: `consensus/memory_extractor.py`
**配置**: `MEMORY_EXTRACTION_ENABLED`（默认开启）

共识成功后，分叉代理从会话中提取持久安全教训（试剂名、温度阈值、风险等级），持久化到 ChromaDB 供未来 RAG 查询。ChromaDB 不可用时回退到文件存储。

#### 6.2 活文档自维护

**模块**: `tools/magic_docs.py`
**配置**: `MAGIC_DOCS_ENABLED`（默认开启）

标记 `# MAGIC DOC: <title>` 的 Markdown 文件在每轮共识后由后台代理自动追加新发现。创建随项目知识演进的活文档。仅追加不删除，校验 header 完整性。

#### 6.3 持久 REPL

**模块**: `tools/persistent_repl.py`

长生命周期 Python 会话。RDKit 会话跨调用持久化，缓存分子对象和计算属性。最多 5 个并发会话，引擎退出时自动关闭。
