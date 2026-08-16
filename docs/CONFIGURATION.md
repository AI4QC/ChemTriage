# Configuration Reference | 配置参考

[English](#english) | [中文](#中文)

---

<a name="english"></a>

## English

All configuration is managed via the `Config` dataclass in `config/__init__.py`. Values can be set via environment variables, `.env` files, or directly in code. Use `Config.from_env()` to load from environment.

### LLM Provider & Connection

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `LLM_PROVIDER` | str | `openai` | LLM backend: `openai`, `anthropic`, `deepseek`, `zhipu`, `ollama`, `google`, `huggingface`, `xai`, `openai-compatible` |
| `LLM_API_KEY` | str | `""` | API key for the selected provider |
| `LLM_BASE_URL` | str | (auto) | API base URL (auto-detected from provider) |

### Model Selection

Each agent role can have its own model and temperature override:

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `PLANNER_MODEL` | str | `gpt-4-turbo` | Model for PlannerAgent |
| `PLANNER_TEMPERATURE` | float | `0.7` | Temperature for PlannerAgent |
| `SAFETY_MODEL` | str | `gpt-4-turbo` | Default model for safety committee |
| `SAFETY_TEMPERATURE` | float | `0.7` | Default temperature for safety committee |
| `ARBITER_MODEL` | str | `gpt-4-turbo` | Model for ArbiterAgent |
| `ARBITER_TEMPERATURE` | float | `0.7` | Temperature for ArbiterAgent |
| `TOXICOLOGIST_MODEL` | str | (SAFETY_MODEL) | Override for Toxicologist |
| `CHEMICAL_ENGINEER_MODEL` | str | (PLANNER_MODEL) | Override for Chemical Engineer |
| `INSTRUMENT_MANAGER_MODEL` | str | (PLANNER_MODEL) | Override for Instrument Manager |
| `RECALIBRATOR_MODEL` | str | (PLANNER_MODEL) | Override for Recalibrator |
| `ROUTER_MODEL` | str | (PLANNER_MODEL) | Override for RouterAgent |
| `ETHICAL_REVIEWER_MODEL` | str | (SAFETY_MODEL) | Override for Ethical Reviewer |
| `ADVERSARIAL_AUDITOR_MODEL` | str | (SAFETY_MODEL) | Override for Adversarial Auditor |
| `LITE_MODEL` | str | `claude-haiku-4-5-20251001` | Fast model for background tasks (summaries, extraction) |
| `LITE_MODEL_PROVIDER` | str | (LLM_PROVIDER) | Provider for lite model |

### Consensus Control

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `MAX_CONSENSUS_ROUNDS` | int | `3` | Maximum Propose-Critique-Refine iterations before escalation |
| `MAX_LINTER_RETRIES` | int | `2` | Maximum plan linting retry attempts |
| `LLM_MAX_RETRIES` | int | `3` | Maximum LLM API call retries |
| `LLM_RETRY_BACKOFF` | float | `2.0` | Exponential backoff multiplier for retries |

### Cost & Budget

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `MAX_BUDGET_USD` | float | `0.5` | Per-session budget ceiling (USD). Exceeding triggers escalation. |
| `COST_TRACKING_ENABLED` | bool | `true` | Enable per-agent LLM cost tracking |
| `COST_TRACKING_FILE` | str | `.chemconsensus_costs.json` | Cost tracking persistence file |

### Physics & Simulation

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `PHYSICS_FIDELITY` | str | `heuristic` | Physics backend: `heuristic` or `xtb` |
| `MONTE_CARLO_ITERATIONS` | int | `10` | Number of Monte Carlo simulation iterations |
| `DEFAULT_COOLING_W` | float | `20.0` | Default cooling power (Watts) |
| `SIMULATION_DT` | float | `1.0` | Simulation time step (seconds) |
| `VISUAL_ENTROPY_THRESHOLD` | float | `0.5` | Vision entropy threshold for anomaly detection |

### Auto-Compact (Context Management)

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `AUTO_COMPACT_ENABLED` | bool | `true` | Enable token-threshold-based context compression |
| `COMPACT_WARNING_THRESHOLD` | float | `0.70` | Token usage ratio to log warning |
| `COMPACT_COMPRESS_THRESHOLD` | float | `0.85` | Token usage ratio to trigger auto-summarization |
| `COMPACT_BLOCKING_THRESHOLD` | float | `0.95` | Token usage ratio to refuse new agent calls |
| `COMPACT_CIRCUIT_BREAKER_MAX` | int | `3` | Consecutive compact failures before tripping breaker |

### Decision Memory Cache

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `DECISION_MEMORY_ENABLED` | bool | `false` | Enable exact-context committee conclusion caching |
| `DECISION_MEMORY_TTL_DAYS` | int | `30` | Cache entry time-to-live (days) |
| `DECISION_MEMORY_DIR` | str | `memory/decisions` | Cache storage directory |

### Advanced Patterns — Feature Flags

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `LIVE_DASHBOARD_ENABLED` | bool | `true` | Real-time Rich Live dashboard |
| `TOOL_APPROVAL_MODE` | str | `auto_safe` | Tool approval gate mode: `interactive`, `auto_safe`, `bypass` |
| `PROMPT_CACHE_ENABLED` | bool | `true` | API-level prompt caching |
| `STALL_DETECTION_THRESHOLD_S` | float | `45.0` | Seconds before a task is considered stalled |
| `AUTO_BACKGROUND_BUDGET_MS` | int | `15000` | Budget (ms) before auto-backgrounding a task |
| `RAG_RERANKING_ENABLED` | bool | `false` | Cross-encoder reranking (requires sentence-transformers) |
| `RAG_SYNONYM_EXPANSION` | bool | `true` | Chemical synonym expansion for RAG queries |
| `MICRO_COMPACT_ENABLED` | bool | `true` | Incremental tool result compaction between rounds |
| `MEMORY_EXTRACTION_ENABLED` | bool | `true` | Post-consensus safety knowledge extraction to RAG |
| `TOOL_HOOKS_ENABLED` | bool | `true` | Pre/post tool execution hook system |
| `CONCURRENCY_PARTITION_ENABLED` | bool | `true` | Agent read-only vs mutating classification |
| `AGENT_SUMMARISER_ENABLED` | bool | `true` | Periodic agent progress status labels |
| `AGENT_SUMMARISER_INTERVAL_S` | float | `30.0` | Summarisation interval (seconds) |
| `MAGIC_DOCS_ENABLED` | bool | `true` | Auto-update MAGIC DOC files |
| `FORKED_AGENT_ENABLED` | bool | `true` | Cache-sharing sub-agent pattern |
| `POST_COMPACT_CLEANUP_ENABLED` | bool | `true` | Cache invalidation after compaction |

### Lab Environment

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `DATABASE_URL` | str | `postgresql://...` | PostgreSQL connection URL |
| `PLUGINS_CRAWLERS_DIR` | str | `plugins/crawlers` | Dynamic crawler plugins directory |
| `LITE_MODE` | bool | `false` | Enable lite mode (reduced agent count) |

### Notification

| Environment Variable | Type | Default | Description |
| -------------------- | ---- | ------- | ----------- |
| `WECHAT_WEBHOOK_URL` | str | `""` | WeChat webhook URL for alerts |
| `WECOM_CORPID` | str | `""` | WeCom corp ID |
| `WECOM_CORPSECRET` | str | `""` | WeCom corp secret |
| `WECOM_AGENTID` | str | `""` | WeCom agent ID |
| `PUSHPLUS_TOKEN` | str | `""` | PushPlus notification token |

### Per-Agent Overrides

Any agent can be individually configured via the `agent_overrides` dict or environment variables:

```python
config = Config.from_env()
config.agent_overrides["toxicologist"] = AgentConfig(
    provider=LLMProvider.ANTHROPIC,
    model="claude-sonnet-4-6",
    temperature=0.3,
    api_key="sk-ant-xxx",
)
```

---

<a name="中文"></a>

## 中文

所有配置通过 `config/__init__.py` 中的 `Config` 数据类管理。可通过环境变量、`.env` 文件或代码直接设置。使用 `Config.from_env()` 从环境加载。

### LLM 提供商与连接

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `LLM_PROVIDER` | str | `openai` | LLM 后端：`openai`、`anthropic`、`deepseek`、`zhipu`、`ollama`、`google`、`huggingface`、`xai` |
| `LLM_API_KEY` | str | `""` | 选定提供商的 API 密钥 |
| `LLM_BASE_URL` | str | (自动) | API 基础 URL（根据提供商自动检测） |

### 模型选择

每个代理角色可独立配置模型和温度。详见上方英文表格中的变量名，命名规则为 `{角色}_MODEL` 和 `{角色}_TEMPERATURE`。

### 共识控制

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `MAX_CONSENSUS_ROUNDS` | int | `3` | 最大"提案-批评-修正"迭代次数 |
| `MAX_LINTER_RETRIES` | int | `2` | 方案检验最大重试次数 |
| `LLM_MAX_RETRIES` | int | `3` | LLM API 调用最大重试次数 |
| `LLM_RETRY_BACKOFF` | float | `2.0` | 重试指数退避乘数 |

### 成本与预算

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `MAX_BUDGET_USD` | float | `0.5` | 每会话预算上限（美元），超出触发升级 |
| `COST_TRACKING_ENABLED` | bool | `true` | 启用逐代理 LLM 成本追踪 |

### 物理仿真

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `PHYSICS_FIDELITY` | str | `heuristic` | 物理后端：`heuristic` 或 `xtb` |
| `MONTE_CARLO_ITERATIONS` | int | `10` | 蒙特卡洛仿真迭代次数 |

### 自动压缩（上下文管理）

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `AUTO_COMPACT_ENABLED` | bool | `true` | 启用基于 token 阈值的上下文压缩 |
| `COMPACT_WARNING_THRESHOLD` | float | `0.70` | Token 使用率达此值记录警告 |
| `COMPACT_COMPRESS_THRESHOLD` | float | `0.85` | Token 使用率达此值触发自动摘要 |
| `COMPACT_BLOCKING_THRESHOLD` | float | `0.95` | Token 使用率达此值拒绝新代理调用 |

### 决策记忆缓存

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `DECISION_MEMORY_ENABLED` | bool | `false` | 启用完整上下文一致时的委员会结论缓存 |
| `DECISION_MEMORY_TTL_DAYS` | int | `30` | 缓存条目生存时间（天） |

### 高级模式 — 功能开关

| 环境变量 | 类型 | 默认值 | 描述 |
| -------- | ---- | ------ | ---- |
| `LIVE_DASHBOARD_ENABLED` | bool | `true` | 实时 Rich Live 仪表盘 |
| `TOOL_APPROVAL_MODE` | str | `auto_safe` | 工具审批模式：`interactive`、`auto_safe`、`bypass` |
| `PROMPT_CACHE_ENABLED` | bool | `true` | API 级提示缓存 |
| `STALL_DETECTION_THRESHOLD_S` | float | `45.0` | 任务被视为停滞前的秒数 |
| `MICRO_COMPACT_ENABLED` | bool | `true` | 轮次间增量工具结果压缩 |
| `MEMORY_EXTRACTION_ENABLED` | bool | `true` | 共识后安全知识提取到 RAG |
| `TOOL_HOOKS_ENABLED` | bool | `true` | Pre/post 工具执行钩子系统 |
| `CONCURRENCY_PARTITION_ENABLED` | bool | `true` | 代理只读/写入分类 |
| `AGENT_SUMMARISER_ENABLED` | bool | `true` | 定期代理进度状态标签 |
| `AGENT_SUMMARISER_INTERVAL_S` | float | `30.0` | 摘要生成间隔（秒） |
| `MAGIC_DOCS_ENABLED` | bool | `true` | 自动更新 MAGIC DOC 文件 |
| `FORKED_AGENT_ENABLED` | bool | `true` | 缓存共享子代理模式 |
| `POST_COMPACT_CLEANUP_ENABLED` | bool | `true` | 压缩后缓存失效 |

### 逐代理覆盖

任何代理可通过 `agent_overrides` 字典或环境变量独立配置提供商、模型、温度和 API 密钥。
