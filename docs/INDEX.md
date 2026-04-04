# Documentation Index | 文档索引

All documents are bilingual (English / Chinese).
所有文档均为中英双语。

---

## Core Architecture | 核心架构

- [Architecture](ARCHITECTURE.md) — System architecture deep-dive: state machine, routing, committee orchestration, physics pipeline | 系统架构详解：状态机、路由、委员会编排、物理管道
- [Advanced Patterns](ADVANCED_PATTERNS.md) — 17 production-grade patterns (CoT, prompt caching, micro-compaction, hooks, etc.) | 17项生产级架构模式（CoT、提示缓存、微压缩、钩子等）
- [Configuration](CONFIGURATION.md) — Full config reference with 60+ environment variables | 完整配置参考（60+环境变量）
- [API Reference](API_REFERENCE.md) — Module inventory: 159+ Python modules across 10 packages | 模块清单：10个包中159+个Python模块

## Safety & Governance | 安全与治理

- [Governance](GOVERNANCE.md) — Safety thresholds, YAML config, audit trails, "Absolute Zero" principle | 安全阈值、YAML配置、审计追踪、"绝对零度"原则
- [MCP Integration](MCP_INTEGRATION.md) — Claude Desktop plugin interface | Claude Desktop 插件接口

## For Scientists | 面向科研人员

- [Chemist's Guide](../CHEMIST_GUIDE.md) / [化学家指南](../CHEMIST_GUIDE.zh.md) — Non-technical guide: AI committee, safety reports, Digital Twin | 非技术指南：AI委员会、安全报告、数字孪生
- [Safety Mandate](../SAFETY_MANDATE.md) / [安全指令](../SAFETY_MANDATE.zh.md) — Deployment essentials: defense-in-depth, hardware kill-switches | 部署要点：纵深防御、硬件紧急停机

## Data & Suppliers | 数据与供应商

- [Data Collection](DATA_COLLECTION.md) — Supplier data acquisition strategy | 供应商数据采集策略
- [Add New Supplier](add_new_supplier.md) — Step-by-step integration guide | 新供应商接入指南
- [OpenClaw Guide](OPENCLAW_GUIDE.md) — Browser-assisted supplier capture | 浏览器辅助采集
- [Supplier Pipeline Contract](SUPPLIER_PIPELINE_TOOL_CONTRACT.md) — Agent-friendly crawler contract | 面向代理的爬虫契约
- [Supplier Crawler Health](SUPPLIER_CRAWLER_HEALTH.md) — Coverage, replayability, smoke status | 覆盖率、可重放性、冒烟状态
- [Supplier Name Hints](SUPPLIER_NAME_HINT_COVERAGE.md) — PubChem/fallback synonym readiness | PubChem/回退同义名覆盖率

## Testing & CI | 测试与持续集成

- Testing & CI details are documented in [Architecture § 11](ARCHITECTURE.md#11-testing--ci) | 测试与CI详情见 [架构文档 § 11](ARCHITECTURE.md#11-测试与持续集成)
- CI config: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — 3 Python versions, dry-run, coverage, demo eval, supplier audit | 3个Python版本、干跑、覆盖率、演示评估、供应商审计
- Integration tests: [`tests/integration/`](../tests/integration/) — E2E consensus cycle + RAG pipeline | 端到端共识循环 + RAG管道

## Development | 开发

- [Cost Tracking](COST_TRACKING.md) — LLM cost estimation and budget wall | LLM成本估算与预算墙
- [Agent Sandbox](AGENT_SANDBOX.md) — Sandbox execution environment | 沙箱执行环境
- [Dynamic Skills](DYNAMIC_SKILLS.md) — Dynamic skill loading | 动态技能加载
- [Database Improvements](database_improvements_2026-03-29.md) — Data enrichment results | 数据富化结果
