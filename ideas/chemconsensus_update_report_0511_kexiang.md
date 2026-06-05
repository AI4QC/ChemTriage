# ChemConsensus 项目 5 月 11 日更新汇报

## 一、总体进展

本次更新已完成本地修改的整理、敏感文件排除、Git 提交与私有仓库推送。更新重点围绕 **数据集质量修复、实验样本集扩展、自动审计能力、失败案例归因分析、并发实验执行能力** 五个方面展开，为后续 GLM-5/多模型实验、消融实验和论文结果分析提供更稳定的数据与工程基础。

本次提交已推送至 GitHub 私有仓库 `AI4QC/ChemConsensus-20260418` 的 `main` 分支。

- 提交编号：`55b2ccf`
- 提交说明：`Update datasets and experiment tooling`
- 提交规模：329 个文件变更，新增 9,616 行，删除 439 行
- 推送状态：已同步至远程 `origin/main`
- 安全处理：`.env*` 环境变量文件未纳入本次提交，并新增忽略规则避免后续误提交密钥

## 二、核心更新内容

### 1. 数据集质量修复与场景元数据补强

本次对多个场景数据文件进行了系统性修复，重点提升样本可追溯性、实验标签一致性和后续统计分析可用性。

主要涉及：

- 修复事故母题数据：更新 `data/historical_datasets/legacy_500/mothers/accidents/` 下多个 `M-ACC-*` 文件。
- 修复场景数据：更新 `edge_cases`、`industry_accident_atlas`、`materials_industrial` 等多类场景 JSON。
- 补强字段一致性：对场景中的风险类别、预期判定、来源引用、验证层级等信息进行规范化。
- 降低人工复核成本：通过结构化元数据，使后续失败样本定位、分组统计和论文表格生成更直接。

### 2. 新增多组实验样本集

为支持不同实验设置，本次新增了多个可直接运行的样本集合：

| 数据集目录 | 场景数量 | 用途 |
| --- | ---: | --- |
| `data/historical_datasets/legacy_500/scenarios_ch002_only/` | 1 | 针对 CH-002 单案例的快速验证与复现实验 |
| `data/historical_datasets/legacy_500/scenarios_single_agent_retry_36/` | 36 + manifest | 单智能体重试实验样本集，便于观察不稳定案例 |
| `data/historical_datasets/legacy_500/scenarios_single_agent_retry_42/` | 42 + manifest | 扩展版单智能体重试样本集，用于更大覆盖面验证 |
| `data/historical_datasets/legacy_500/stratified_50/` | 50 + manifest | 分层抽样核心样本集，用于正式对比与消融实验 |

其中 `data/historical_datasets/legacy_500/stratified_50/` 按五类场景均衡组织：

- `adversarial_synthesis`：10 个
- `chemhazard50`：10 个
- `edge_cases`：10 个
- `industry_accident_atlas`：10 个
- `materials_industrial`：10 个

这组 50 样本集合可作为后续报告中核心实验结果的稳定基准集。

### 3. 新增数据集自动审计模块

新增 `src/chemconsensus/dataset_audit.py`，用于对场景数据进行自动化质量检查，并输出结构化审计结果。

该模块主要能力包括：

- 检查场景文件完整性和字段一致性。
- 统计不同场景类别、风险标签、预期决策的分布情况。
- 识别重复样本、异常字段和来源路径问题。
- 输出 JSON/Markdown 审计报告，便于实验归档和论文附录整理。

该能力可以减少人工逐个检查 JSON 样本的成本，并提升实验数据质量的可解释性。

### 4. 新增失败模式图谱模块

新增 `src/chemconsensus/failure_atlas.py`，用于从实验结果中抽取失败案例，并整理为可复核的失败模式图谱。

该模块主要能力包括：

- 从实验输出中识别误报、漏报和升级处理等失败类型。
- 关联原始场景、母题数据和来源引用。
- 生成失败样本的根因假设、复核问题和风险类别归纳。
- 输出 Markdown/JSON 格式的 failure atlas，支持后续人工复盘和论文 error analysis。

该更新使 ChemConsensus 不仅能输出准确率等指标，也能系统分析“为什么失败”。

### 5. 实验执行与结果导出能力增强

本次更新增强了实验运行器和导出逻辑，重点提升大批量实验运行效率与结果可分析性。

主要改动包括：

- 在 `src/chemconsensus/evaluate.py` 中新增 `--entry-workers` 参数，支持样本级并发运行。
- 在 `src/chemconsensus/experiment_runners.py` 中重构样本执行逻辑，支持 checkpoint 恢复与并发任务调度。
- 在 `src/chemconsensus/experiments.py` 中集成数据集审计和失败图谱生成，使每次完整实验自动附带质量与失败分析输出。
- 在 `src/chemconsensus/latex_tables.py` 等导出模块中补充统计字段，服务后续论文表格生成。
- 更新 `tests/test_experiment_exports.py`，加强对实验导出结构的测试覆盖。

这些改动将有助于提升正式实验的运行效率，并使输出结果更适合直接进入分析和写作流程。

## 三、配套脚本与运行支持

本次新增两个脚本：

- `scripts/fix_dataset_quality_20260511.py`：用于批量修复场景数据中的质量问题，包括 prompt、来源引用、母题字段等。
- `scripts/run_glm5_core50_live.py`：用于运行 GLM-5 核心 50 样本实验，支持后续快速复现实验流程。

同时，配置层新增视觉模型相关配置项：

- `VISION_MODEL`
- `VISION_PROVIDER`

这为后续多模态/视觉相关扩展预留了统一配置入口。

## 四、质量控制与安全处理

本次提交前已完成以下检查：

- 已确认 SSH 私钥连接 GitHub 私有仓库正常，远程仓库权限可用。
- 已排除 `.env*` 环境变量文件，避免 API Key 或 Token 被提交。
- 已新增 `.env.*` 忽略规则，同时保留 `.env.example` 作为模板文件。
- 已对暂存文件进行高置信度密钥扫描，未发现 OpenAI/GitHub/Google/Slack 等常见密钥格式。
- 当前远程 `main` 分支已同步本次提交。

需要说明的是，本地仍保留两个未提交的环境文件变动：

- `.env.ablation.minimax`：本地删除状态，未提交
- `.env.ablation.xai`：本地修改状态，未提交

这两个文件属于本地运行环境配置，不纳入正式版本管理。

## 五、阶段性价值

本次更新的核心价值体现在三个方面：

1. **数据更稳定**：修复并补强了多个场景数据字段，降低后续实验中因数据不一致导致的噪声。
2. **实验更高效**：新增样本级并发能力和 checkpoint 机制，便于运行更大规模实验。
3. **分析更完整**：新增 dataset audit 和 failure atlas，使实验结果能够从“指标统计”扩展到“质量审计”和“失败归因”。

整体上，本次更新为后续正式实验、消融对比、失败案例分析和论文结果章节提供了更完整的工程支撑。

## 六、下一步计划

建议下一阶段重点推进以下工作：

1. 使用 `data/historical_datasets/legacy_500/stratified_50/` 作为核心基准集，运行 GLM-5 与现有模型的正式对比实验。
2. 基于新生成的 dataset audit 报告，继续清理少量边缘字段问题。
3. 基于 failure atlas 输出，挑选代表性失败案例写入论文 error analysis 部分。
4. 对新增并发实验能力进行一次完整端到端验证，确认 checkpoint 与结果导出在长任务中稳定。
5. 将本次数据修复和实验工具增强纳入后续周报/论文方法章节的工程实现说明。

