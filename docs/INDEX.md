# Documentation Index | 文档索引

## 当前论文与数据

作者请先看[仓库首页的论文交付入口](../README.md#当前论文交付--current-paper-package)。
正文、SI、八份可编辑 PPT、主实验数据和补充结果在同一分支中；GitHub 只需
审阅 PR #67。以下文档保留软件架构、操作方法和历史记录。

The documentation includes English, Chinese and bilingual guides.
文档包含中文、英文及双语版本。

---

## Core Architecture | 核心架构

- [Architecture](ARCHITECTURE.md) — System architecture deep-dive: state machine, routing, committee orchestration, physics pipeline | 系统架构详解：状态机、路由、委员会编排、物理管道
- [Advanced Patterns](ADVANCED_PATTERNS.md) — 17 production-grade patterns (CoT, prompt caching, micro-compaction, hooks, etc.) | 17项生产级架构模式（CoT、提示缓存、微压缩、钩子等）
- [Configuration](CONFIGURATION.md) — Full config reference with 60+ environment variables | 完整配置参考（60+环境变量）
- [API Reference](API_REFERENCE.md) — Module inventory: 159+ Python modules across 10 packages | 模块清单：10个包中159+个Python模块

## Safety & Governance | 安全与治理

- [Governance](GOVERNANCE.md) — Safety thresholds, YAML config, audit trails, "Absolute Zero" principle | 安全阈值、YAML配置、审计追踪、"绝对零度"原则
- [Secret Handling](SECRET_HANDLING.md) — Credential policy, local hooks, CI scans, leak response | 凭据策略、本地钩子、CI扫描、泄漏响应
- [MCP Integration](MCP_INTEGRATION.md) — Claude Desktop plugin interface | Claude Desktop 插件接口

## For Scientists | 面向科研人员

- [Chemist's Guide](../CHEMIST_GUIDE.md) / [化学家指南](../CHEMIST_GUIDE.zh.md) — Non-technical guide: AI committee, safety reports, Digital Twin | 非技术指南：AI委员会、安全报告、数字孪生
- [Safety Mandate](../SAFETY_MANDATE.md) / [安全指令](../SAFETY_MANDATE.zh.md) — Deployment essentials: defense-in-depth, hardware kill-switches | 部署要点：纵深防御、硬件紧急停机

## Legacy: Supplier Data | 历史遗留：供应商数据

> Superseded by the Plan Benchmark V1 source registry (`data/sources/` + `source_registry.json`). Reference only. / 已被 Plan Benchmark V1 来源注册表取代，仅作参考。

- [Legacy Supplier Pipeline](LEGACY_SUPPLIER_DATA.md) — Consolidated supplier-scraping docs (methods, tool contract, DB report) | 合并后的供应商爬取文档（方法、工具契约、数据库报告）

## Benchmark & Experiments | 基准与实验

- [ChemTriage HPC / Slurm Runbook](HPC_SLURM_RUNBOOK.md) — AI4QC cluster access, project job entry points, model-proxy route, submission checks, and result harvesting | AI4QC 集群接入、项目作业入口、模型代理路径、提交检查与结果回收
- [Plan Benchmark V1 工作日志（合并）](history/PLAN_BENCHMARK_V1.md) — 14 份历史工作记录合并：评估方式、构建与评测设计、实施计划、素材母本、代码与样本调整、修复经验、结果总表、CONSENSUS 代码调整总览 | Merged work-log (14 source docs): eval approach, design, plan, materials, code/sample adjustments, repair, results, CONSENSUS overview
- [BCDE / 0711 样本改造全记录（合并）](history/BCDE_0711_改造全记录.md) — 5 份早期 BCDE 样本改造记录合并（0711–0712，已被 Plan Benchmark V1 取代） | Merged early BCDE sample-rebuild record (5 source docs; superseded by Plan Benchmark V1)

## Testing & CI | 测试与持续集成

- Testing & CI details are documented in [Architecture § 11](ARCHITECTURE.md#11-testing--ci) | 测试与CI详情见 [架构文档 § 11](ARCHITECTURE.md#11-测试与持续集成)
- CI config: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — secret scans, 3 Python versions, dry-run, coverage, demo eval, supplier audit | 密钥扫描、3个Python版本、干跑、覆盖率、演示评估、供应商审计
- Integration tests: [`tests/integration/`](../tests/integration/) — E2E consensus cycle + RAG pipeline | 端到端共识循环 + RAG管道

## Development | 开发

- [Cost Tracking](COST_TRACKING.md) — LLM cost estimation and budget wall | LLM成本估算与预算墙
- [Agent Sandbox](AGENT_SANDBOX.md) — Sandbox execution environment | 沙箱执行环境
