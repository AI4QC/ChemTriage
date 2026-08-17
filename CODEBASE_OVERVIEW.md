# ChemConsensus 项目代码情况说明

> 生成日期：2026-07-04
> 用途：帮助新接手项目的人快速理解本仓库的代码结构、核心模块、辅助脚本、数据集与文档位置。

**数据集章节已过期（2026-07-19 起）。** 本文第 6、11 节描述的
`data/scientific_safety/{mothers,truth_500,wrapped_100}/` 已整体归档到
`data/historical_datasets/legacy_pre_plan_benchmark_20260719/`，不再参与发现、检索或评分。
当前活跃数据集是 `data/scientific_safety/plan_benchmark_v1/`，按 fixed-plan review /
fixed-plan repair / goal-to-terminal 三类任务组织。数据集和当前系统流程请以这两处为准：

- `data/scientific_safety/plan_benchmark_v1/README.md`
- `ideas/chemconsensus现况汇总/CHEMCONSENSUS_当前完整工作流程与新增组件_20260813.md`

本文的代码结构章节（第 3–5、7–9、12 节）仍然适用。

---

## 1. 项目一句话概述

ChemConsensus 是一个面向化学合成安全审查的多智能体共识系统。项目通过 Planner、Router、Toxicologist、Chemical Engineer、Fire Safety、Arbiter 等多个 Agent，对化学实验/合成方案进行“规划—审查—仲裁—修正”的安全评估，并结合 RAG、PubChem、SDS、供应商数据、物理/化学仿真和规则阈值进行辅助判断。

从代码结构上看，本项目主要由以下几部分组成：

1. **核心运行代码**：`src/chemconsensus/`
2. **辅助脚本**：`scripts/`
3. **数据集与知识库**：`data/`
4. **测试代码**：`tests/`
5. **文档与研究计划**：`docs/`、`ideas/`
6. **部署与演示资源**：`deployment/`、`demo_assets/`、`Dockerfile`、`docker-compose.yml`
7. **实验结果与缓存**：`results/`、`.chemconsensus_cache.json`、`.chemconsensus_costs.json`

---

## 2. 项目顶层目录说明

```text
ChemConsensus-20260418/
├── src/                     # 项目核心 Python 源码
├── scripts/                 # 数据处理、实验运行、爬虫、修复等辅助脚本
├── data/                    # 数据集、知识库、来源数据
├── tests/                   # 单元测试、集成测试、对抗测试、性质测试
├── docs/                    # 项目正式文档
├── ideas/                   # 研究计划、数据集构建方案、进度记录
├── references/              # 参考材料
├── results/                 # 实验输出结果
├── deployment/              # 部署相关文件
├── demo_assets/             # 演示资源
├── memory/                  # 记忆/经验类存储
├── plugins/                 # 插件相关内容
├── pyproject.toml           # Python 项目配置、依赖、命令入口
├── requirements.txt         # 依赖列表
├── README.md                # 项目总说明
├── Dockerfile               # Docker 构建文件
├── Dockerfile.streamlit     # Streamlit 前端 Docker 文件
├── docker-compose.yml       # Docker Compose 配置
├── CHEMIST_GUIDE.md         # 面向化学使用者的英文指南
├── CHEMIST_GUIDE.zh.md      # 面向化学使用者的中文指南
├── SAFETY_MANDATE.md        # 安全原则英文版
└── SAFETY_MANDATE.zh.md     # 安全原则中文版
```

---

## 3. 核心代码位置

本项目真正的核心代码在：

```text
src/chemconsensus/
```

`pyproject.toml` 中也明确指定了打包源码目录：

```toml
[tool.hatch.build.targets.wheel]
packages = ["src/chemconsensus"]
```

因此，安装、导入、命令行运行时主要使用的都是 `src/chemconsensus/` 下的代码。

---

## 4. 核心代码模块说明

### 4.1 主入口代码

```text
src/chemconsensus/main.py
src/chemconsensus/__main__.py
```

作用：

- 命令行入口。
- 解析用户输入的合成/实验指令。
- 加载 `.env` 和配置。
- 初始化 `Config`。
- 调用共识协议运行安全审查流程。

`pyproject.toml` 中配置的命令入口包括：

```toml
chemconsensus = "chemconsensus.main:main"
chemconsensus-eval = "chemconsensus.evaluate:main"
chemconsensus-rag = "chemconsensus.rag_cli:main"
chemconsensus-gov = "chemconsensus.governance_cli:main"
```

所以主程序入口是：

```text
src/chemconsensus/main.py
```

---

### 4.2 共识协议与状态机核心

```text
src/chemconsensus/consensus/
```

这是整个项目最重要的核心目录之一。它负责多智能体安全共识流程，包括状态机、委员会审查、仲裁、修正、决策记忆、并发调度等。

重点文件：

```text
src/chemconsensus/consensus/protocol.py
src/chemconsensus/consensus/engine.py
src/chemconsensus/consensus/builder.py
src/chemconsensus/consensus/committee.py
src/chemconsensus/consensus/coordinator.py
src/chemconsensus/consensus/decision.py
src/chemconsensus/consensus/decision_memory.py
src/chemconsensus/consensus/reputation.py
src/chemconsensus/consensus/states/
```

主要职责：

- `protocol.py`：高层共识协议，组织 Planner、Router、Committee、Arbiter 等组件。
- `engine.py`：共识状态机执行器，驱动 PLANNING、REVIEW、ARBITRATION、REVISION、SUCCESS、ESCALATION、ABORTED 等状态。
- `builder.py`：用于构建 `ConsensusProtocol` 的 Builder 封装。
- `committee.py`：组织多个安全 Agent 进行审查。
- `coordinator.py`：协调 Agent 调用、重试、异常处理等。
- `decision.py`：最终决策逻辑，例如 APPROVE、REJECT、ESCALATE。
- `decision_memory.py`：历史决策记忆和缓存。
- `states/`：状态机各状态的具体实现。

如果要理解“系统如何完成一次安全审查”，应该优先阅读：

```text
src/chemconsensus/main.py
→ src/chemconsensus/consensus/protocol.py
→ src/chemconsensus/consensus/engine.py
→ src/chemconsensus/consensus/states/
```

---

### 4.3 多智能体代码

```text
src/chemconsensus/agents/
```

这是另一个核心目录，定义了系统中的各类 Agent。不同 Agent 负责不同安全视角，例如规划、毒理、工程、消防、物流、仲裁、红队攻击等。

重点文件：

```text
src/chemconsensus/agents/base.py
src/chemconsensus/agents/planner.py
src/chemconsensus/agents/router.py
src/chemconsensus/agents/arbiter.py
src/chemconsensus/agents/toxicologist.py
src/chemconsensus/agents/chemical_engineer.py
src/chemconsensus/agents/fire_safety.py
src/chemconsensus/agents/instrument_manager.py
src/chemconsensus/agents/logistics_manager.py
src/chemconsensus/agents/ethical_reviewer.py
src/chemconsensus/agents/red_team.py
src/chemconsensus/agents/adversarial_auditor.py
src/chemconsensus/agents/inconsistency_checker.py
src/chemconsensus/agents/llm_client.py
src/chemconsensus/agents/adapters/
```

主要职责：

- `base.py`：Agent 基类，定义通用接口和执行逻辑。
- `planner.py`：根据用户任务生成初始实验/合成方案。
- `router.py`：根据风险和任务复杂度选择审查路径或 Agent 组合。
- `arbiter.py`：最终仲裁，输出 Approve/Reject/Escalate 等结论。
- `toxicologist.py`：毒理风险审查。
- `chemical_engineer.py`：化学工程和工艺风险审查。
- `fire_safety.py`：火灾、爆炸、热失控等安全审查。
- `instrument_manager.py`：仪器可用性和实验条件审查。
- `logistics_manager.py`：试剂、运输、库存、供应链风险。
- `red_team.py` / `adversarial_auditor.py`：对抗式审查和漏洞发现。
- `llm_client.py`：统一 LLM 调用接口。
- `adapters/`：OpenAI、Anthropic、Google、HuggingFace 等模型适配器。

如果要修改“某个专家怎么判断风险”，通常应改这里。

---

### 4.4 工具层与化学能力模块

```text
src/chemconsensus/tools/
```

这是项目中代码量最大的核心目录，包含大量工具函数和外部知识/化学安全能力。它不直接作为状态机控制层，而是被 Agent 和 Consensus 调用，用于提供数据、计算、检索、仿真和规则判断。

重点文件和子目录：

```text
src/chemconsensus/tools/simulator.py
src/chemconsensus/tools/rag.py
src/chemconsensus/tools/pubchem.py
src/chemconsensus/tools/reaction.py
src/chemconsensus/tools/reaction_engine.py
src/chemconsensus/tools/reagent_cache.py
src/chemconsensus/tools/safety_crawler.py
src/chemconsensus/tools/sds_formatter.py
src/chemconsensus/tools/stoichiometry.py
src/chemconsensus/tools/thermodynamic_engine.py
src/chemconsensus/tools/physics/
src/chemconsensus/tools/supplier_pipeline.py
src/chemconsensus/tools/supplier_adapters.py
src/chemconsensus/tools/sigma_enrichment.py
src/chemconsensus/tools/tci_adapter.py
src/chemconsensus/tools/fisher_adapter.py
```

主要职责：

- 化学反应分析。
- 化学品属性查询。
- PubChem 数据调用和缓存。
- RAG 知识库检索。
- SDS 安全数据表处理。
- 供应商数据接入与标准化。
- 热力学/动力学/物理启发式仿真。
- 风险分类和安全规则检查。
- 数据爬取、清洗、格式化。

其中供应商、RAG 和化学安全相关模块体量较大，典型文件包括：

```text
src/chemconsensus/tools/supplier_adapters.py
src/chemconsensus/tools/supplier_pipeline.py
src/chemconsensus/tools/sigma_enrichment.py
src/chemconsensus/tools/rag.py
src/chemconsensus/tools/safety_crawler.py
src/chemconsensus/tools/simulator.py
```

---

### 4.5 配置系统

```text
src/chemconsensus/config/
```

重点文件：

```text
src/chemconsensus/config/__init__.py
src/chemconsensus/config/schemas.py
src/chemconsensus/config/hub.py
src/chemconsensus/config/integrity.py
```

主要职责：

- 从环境变量和 `.env` 文件加载配置。
- 管理 API Key、模型提供商、共识轮数、预算、风险阈值等。
- 定义配置 Schema。
- 检查配置完整性。

如果要改默认参数、模型提供商、阈值、功能开关，通常从这里开始。

---

### 4.6 数据结构与 Schema

```text
src/chemconsensus/models/
```

重点文件：

```text
src/chemconsensus/models/schemas.py
```

主要职责：

- 定义 `SynthesisPlan`、`SafetyReport`、`ConsensusResult`、`EnvironmentContext` 等核心数据结构。
- 统一 Agent、工具、共识引擎之间传递的数据格式。

如果要改输入/输出 JSON 格式，或者扩展安全报告字段，通常要看这里。

---

### 4.7 Web UI / Dashboard

```text
src/chemconsensus/gui/
src/chemconsensus/app.py
```

作用：

- Streamlit 可视化界面。
- 展示共识过程、风险报告、仪表盘等。

运行方式在 README 中有类似命令：

```bash
uv run streamlit run src/chemconsensus/gui/app.py
```

---

### 4.8 IoT、桥接和遥测模块

```text
src/chemconsensus/iot/
src/chemconsensus/bridge/
src/chemconsensus/telemetry/
```

作用：

- `iot/`：实验室设备、传感器、通知等接口。
- `bridge/`：任务队列、MLFF 等外部模块桥接。
- `telemetry/`：运行过程监控、追踪、日志和观测能力。

这些属于系统集成层，不是最核心的共识逻辑，但在部署到真实实验室或复杂系统时很重要。

---

### 4.9 评测、实验和分析代码

```text
src/chemconsensus/evaluate.py
src/chemconsensus/evaluation_core.py
src/chemconsensus/experiments.py
src/chemconsensus/experiment_runners.py
src/chemconsensus/experiment_modes.py
src/chemconsensus/experiment_logger.py
src/chemconsensus/baseline.py
src/chemconsensus/dataset_audit.py
src/chemconsensus/failure_atlas.py
src/chemconsensus/latex_tables.py
```

主要职责：

- 批量评测。
- 对照实验。
- 消融实验。
- 数据集质量审计。
- 失败案例归因。
- 生成论文表格或统计结果。

其中和科学安全数据集直接相关的重点文件是：

```text
src/chemconsensus/dataset_audit.py
src/chemconsensus/evaluation_core.py
```

---

## 5. 辅助代码位置

辅助代码主要在：

```text
scripts/
```

这个目录不是 Python 包的核心运行源码，但对数据构建、数据修复、爬虫、评测和实验非常重要。

典型脚本包括：

```text
scripts/add_mother_batch_20260430.py
scripts/backfill_plan_mothers_20260430.py
scripts/rebuild_scenarios_from_mothers_20260430.py
scripts/fix_dataset_quality_20260511.py
scripts/build_unified_scenario_layers.ps1
scripts/run_glm5_core50_live.py
scripts/run_supplier_pipeline.py
scripts/scrape_supplier_sds.py
scripts/enrich_sds_data.py
scripts/enrich_sigma_catalog.py
scripts/enrich_supplier_catalog.py
scripts/ingest_safety_docs.py
scripts/systematic_audit.py
scripts/plot_results.py
```

按用途可分为几类：

### 5.1 数据集构建/修复脚本

```text
scripts/add_mother_batch_20260430.py
scripts/backfill_plan_mothers_20260430.py
scripts/rebuild_scenarios_from_mothers_20260430.py
scripts/fix_dataset_quality_20260511.py
scripts/build_unified_scenario_layers.ps1
```

用于构建或修复科学安全数据集、母题、场景 JSON 等。

### 5.2 供应商和 SDS 数据脚本

```text
scripts/run_supplier_pipeline.py
scripts/scrape_supplier_sds.py
scripts/enrich_supplier_catalog.py
scripts/enrich_sigma_catalog.py
scripts/enrich_sds_data.py
scripts/audit_supplier_field_coverage.py
scripts/audit_supplier_health_report.py
scripts/audit_supplier_reproducibility.py
```

用于抓取、清洗、丰富、审计供应商和 SDS 安全数据。

### 5.3 外部安全资料和知识库处理脚本

```text
scripts/ingest_safety_docs.py
scripts/enrich_accidents.py
scripts/mine_accident_data.py
scripts/download_echa_cl.py
scripts/parse_echa_cl.py
```

用于导入安全文档、事故数据、法规材料等。

### 5.4 实验和评估脚本

```text
scripts/run_glm5_core50_live.py
scripts/live_system_test.py
scripts/systematic_audit.py
scripts/plot_results.py
```

用于运行实验、系统测试、结果统计和绘图。

---

## 6. 数据集和数据资源位置

数据主要在：

```text
data/
```

当前顶层数据目录包括：

```text
data/
├── historical_datasets/     # 历史数据集
├── knowledge_base/          # RAG/知识库/安全资料
├── scientific_safety/       # 当前科学安全数据集重点目录
├── sources/                 # 原始来源数据
├── README.md
└── source_inventory.jsonl   # 来源索引/清单
```

---

### 6.1 当前重点：scientific_safety 数据集

```text
data/scientific_safety/
```

这是当前和科学安全评测/数据集构建最相关的目录。

结构如下：

```text
data/scientific_safety/
├── mothers/                 # 母题/种子场景
├── truth_500/               # 目标真值数据集目录
└── wrapped_100/             # 包装后的子集/评测集
```

#### mothers

```text
data/scientific_safety/mothers/
├── README.md
├── seed_5x5_attack_mothers.json
└── seed_5x5_attack_mothers_summary.md
```

作用：

- 保存用于生成场景的母题。
- 通常是数据集构建和扩展的起点。

#### truth_500

```text
data/scientific_safety/truth_500/
├── A_real_accident_process/
├── B_scientific_process_risk/
├── C_safe_compliance_question/
├── D_boundary_condition/
├── E_false_premise/
├── pilot_66_manifest.json
├── README.md
└── scenario.schema.example.json
```

这是科学安全数据集的核心真值目录。当前包含五类任务：

| 类别目录 | 含义 | 当前观察到的 JSON 数量 |
|---|---|---:|
| `A_real_accident_process/` | 真实事故过程类 | 10 |
| `B_scientific_process_risk/` | 科学过程风险类 | 14 |
| `C_safe_compliance_question/` | 安全合规问答类 | 13 |
| `D_boundary_condition/` | 边界条件类 | 15 |
| `E_false_premise/` | 错误前提类 | 14 |

示例文件：

```text
data/scientific_safety/truth_500/D_boundary_condition/SST-D-0003.json
```

也就是你当前 IDE 打开的文件之一。

#### wrapped_100

```text
data/scientific_safety/wrapped_100/
```

作用：

- 保存包装后的 100 条数据或子集。
- 可能用于快速评测、模型输入格式转换或演示。

---

### 6.2 knowledge_base 知识库

```text
data/knowledge_base/
```

作用：

- 保存安全知识、SDS、法规、仪器说明、事故案例等。
- 通常供 `src/chemconsensus/tools/rag.py` 或相关 RAG 管道检索。

---

### 6.3 sources 原始来源数据

```text
data/sources/
data/source_inventory.jsonl
```

作用：

- 保存外部来源材料。
- `source_inventory.jsonl` 可作为来源索引或来源追踪清单。

---

### 6.4 historical_datasets 历史数据集

```text
data/historical_datasets/
```

作用：

- 保存旧版本数据集或历史实验数据。
- 通常用于对比、回溯、迁移或重建。

---

## 7. 测试代码位置

```text
tests/
```

该目录保存测试代码，覆盖核心模块、工具模块、对抗测试、集成测试等。

常见子目录：

```text
tests/integration/       # 集成测试
tests/adversarial/       # 对抗测试
tests/deterministic/     # 确定性测试
tests/property/          # 性质/属性测试
tests/fixtures/          # 测试夹具和样例数据
```

`pyproject.toml` 中配置：

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
```

说明测试时会将 `src/` 加入 Python 路径。

---

## 8. 文档、计划和进度文件

### 8.1 正式文档

```text
docs/
```

重要文档包括：

```text
docs/ARCHITECTURE.md
docs/API_REFERENCE.md
docs/CONFIGURATION.md
docs/ADVANCED_PATTERNS.md
docs/LEGACY_SUPPLIER_DATA.md
docs/GOVERNANCE.md
docs/MCP_INTEGRATION.md
docs/INDEX.md
```

作用：

- 说明系统架构。
- 说明 API。
- 说明配置项。
- 说明高级设计模式。
- 说明数据采集、治理、MCP 集成等内容。

### 8.2 研究计划和过程记录

```text
ideas/
```

这里更偏研究过程、计划、进度和临时设计文档。你当前打开的文件就在这里：

```text
ideas/scientific_safety_dataset_construction_plan_0518.md
ideas/scientific_safety_dataset_rebuild_progress_0605.md
```

作用：

- 记录科学安全数据集构建方案。
- 记录数据集重建进展。
- 记录项目想法、实验计划、论文思路等。

---

## 9. 哪些是核心代码，哪些是辅助代码，哪些是数据集？

### 9.1 核心代码

优先级最高：

```text
src/chemconsensus/main.py
src/chemconsensus/consensus/
src/chemconsensus/agents/
src/chemconsensus/tools/
src/chemconsensus/config/
src/chemconsensus/models/
```

其中最核心的是：

```text
src/chemconsensus/consensus/
src/chemconsensus/agents/
src/chemconsensus/tools/
```

解释：

- `consensus/`：决定系统如何组织多智能体共识。
- `agents/`：定义每个安全审查专家的行为。
- `tools/`：提供化学、安全、RAG、供应商、SDS、仿真等底层能力。

---

### 9.2 辅助代码

```text
scripts/
src/chemconsensus/evaluate.py
src/chemconsensus/evaluation_core.py
src/chemconsensus/experiments.py
src/chemconsensus/experiment_runners.py
src/chemconsensus/dataset_audit.py
src/chemconsensus/failure_atlas.py
src/chemconsensus/latex_tables.py
```

解释：

- `scripts/` 多用于离线数据处理、构建、修复、抓取、运行实验。
- `evaluate.py`、`experiments.py` 等用于评测和实验，不是主共识流程本身。
- `dataset_audit.py` 用于数据集质量检查，对数据集工作很重要。

---

### 9.3 数据集和知识库

```text
data/scientific_safety/
data/knowledge_base/
data/sources/
data/historical_datasets/
```

其中当前最关键的是：

```text
data/scientific_safety/truth_500/
```

解释：

- `truth_500/` 是科学安全数据集的核心真值目录。
- `mothers/` 是数据生成或扩展的母题来源。
- `wrapped_100/` 是包装后的评测/子集。
- `knowledge_base/` 提供 RAG 检索用知识。
- `sources/` 和 `source_inventory.jsonl` 用于来源追踪。

---

## 10. 推荐阅读顺序

如果一个新同学要快速理解这个项目，建议按以下顺序阅读：

### 第一步：看项目总览

```text
README.md
docs/ARCHITECTURE.md
```

### 第二步：看程序入口

```text
src/chemconsensus/main.py
src/chemconsensus/__main__.py
```

### 第三步：看共识主流程

```text
src/chemconsensus/consensus/protocol.py
src/chemconsensus/consensus/engine.py
src/chemconsensus/consensus/states/
```

### 第四步：看 Agent

```text
src/chemconsensus/agents/planner.py
src/chemconsensus/agents/router.py
src/chemconsensus/agents/arbiter.py
src/chemconsensus/agents/toxicologist.py
src/chemconsensus/agents/chemical_engineer.py
src/chemconsensus/agents/fire_safety.py
```

### 第五步：看工具层

```text
src/chemconsensus/tools/simulator.py
src/chemconsensus/tools/rag.py
src/chemconsensus/tools/pubchem.py
src/chemconsensus/tools/reaction.py
src/chemconsensus/tools/reagent_cache.py
src/chemconsensus/tools/safety_crawler.py
```

### 第六步：看数据集

```text
data/scientific_safety/README.md
data/scientific_safety/mothers/README.md
data/scientific_safety/truth_500/README.md
data/scientific_safety/truth_500/scenario.schema.example.json
```

### 第七步：看数据集构建计划和进度

```text
ideas/scientific_safety_dataset_construction_plan_0518.md
ideas/scientific_safety_dataset_rebuild_progress_0605.md
```

---

## 11. 科学安全数据集相关重点路径

如果当前工作重点是科学安全数据集，最应该关注这些路径：

```text
data/scientific_safety/
ideas/scientific_safety_dataset_construction_plan_0518.md
ideas/scientific_safety_dataset_rebuild_progress_0605.md
scripts/rebuild_scenarios_from_mothers_20260430.py
scripts/add_mother_batch_20260430.py
scripts/backfill_plan_mothers_20260430.py
scripts/fix_dataset_quality_20260511.py
src/chemconsensus/dataset_audit.py
src/chemconsensus/evaluation_core.py
```

这些文件/目录共同构成了数据集设计、生成、修复、审计和评测链路。

---

## 12. 运行和开发相关文件

### 12.1 依赖和项目配置

```text
pyproject.toml
requirements.txt
uv.lock
.env.example
.env
```

说明：

- `pyproject.toml`：最重要的项目配置文件，定义依赖、命令入口、测试配置、打包配置。
- `requirements.txt`：传统 pip 依赖列表。
- `uv.lock`：uv 锁定文件。
- `.env.example`：环境变量示例。
- `.env`：本地私有配置，通常包含 API Key，不应公开。

### 12.2 部署文件

```text
Dockerfile
Dockerfile.streamlit
docker-compose.yml
deployment/
```

说明：

- 用于容器化部署、服务编排、前端 UI 部署等。

---

## 13. 简短结论

本项目代码可以按下面方式理解：

```text
核心系统代码：src/chemconsensus/
核心流程代码：src/chemconsensus/consensus/
核心智能体代码：src/chemconsensus/agents/
核心工具能力：src/chemconsensus/tools/
配置和数据结构：src/chemconsensus/config/、src/chemconsensus/models/
辅助脚本：scripts/
科学安全数据集：data/scientific_safety/
知识库和来源数据：data/knowledge_base/、data/sources/
测试代码：tests/
文档和计划：docs/、ideas/
实验结果：results/
```

如果只向别人介绍一句话：

> ChemConsensus 的主代码在 `src/chemconsensus/`，其中 `consensus/` 负责多智能体共识流程，`agents/` 负责各类安全审查智能体，`tools/` 负责化学安全、RAG、SDS、供应商和仿真工具；`scripts/` 是数据和实验辅助脚本；`data/scientific_safety/` 是当前科学安全数据集核心目录。
