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

## Legacy: Supplier Data | 历史遗留：供应商数据

> Superseded by the Plan Benchmark V1 source registry (`data/sources/` + `source_registry.json`). Reference only. / 已被 Plan Benchmark V1 来源注册表取代，仅作参考。

- [Legacy Supplier Pipeline](LEGACY_SUPPLIER_DATA.md) — Consolidated supplier-scraping docs (methods, tool contract, DB report) | 合并后的供应商爬取文档（方法、工具契约、数据库报告）

## Benchmark & Experiments | 基准与实验

- [Plan Benchmark V1 Results](../ideas/new_sample_documents/PLAN_BENCHMARK_V1_实验结果记录_20260720.md) — Single-agent vs Consensus empirical results | 单智能体 vs 共识 实证结果
- [Code & Sample Adjustments](../ideas/new_sample_documents/代码与样本调整简要记录_20260720.md) — Terminal rules, plan-integrity audit, confidence | 终态规则、方案完整性审计、置信度
- [Materials & Mother Reconstruction](../ideas/new_sample_documents/素材母本重构简要记录.md) — Source registry & mother blueprints | 来源注册表与母本蓝图

## Testing & CI | 测试与持续集成

- Testing & CI details are documented in [Architecture § 11](ARCHITECTURE.md#11-testing--ci) | 测试与CI详情见 [架构文档 § 11](ARCHITECTURE.md#11-测试与持续集成)
- CI config: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — 3 Python versions, dry-run, coverage, demo eval, supplier audit | 3个Python版本、干跑、覆盖率、演示评估、供应商审计
- Integration tests: [`tests/integration/`](../tests/integration/) — E2E consensus cycle + RAG pipeline | 端到端共识循环 + RAG管道

## Development | 开发

- [Cost Tracking](COST_TRACKING.md) — LLM cost estimation and budget wall | LLM成本估算与预算墙
- [Agent Sandbox](AGENT_SANDBOX.md) — Sandbox execution environment | 沙箱执行环境
