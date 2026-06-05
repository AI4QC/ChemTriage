# 实验导出层改动汇报

## 一、改动文件

本轮围绕实验评估与结果导出，修改和新增的文件如下。

### 1. 代码文件

- `src/chemconsensus/models/schemas.py`
- `src/chemconsensus/evaluation_core.py`
- `src/chemconsensus/experiment_runners.py`
- `src/chemconsensus/experiments.py`

### 2. 测试文件

- `tests/test_experiment_exports.py`

## 二、增加功能

### 1. `HazardEntry` 保留场景扩展元数据

在 `src/chemconsensus/models/schemas.py` 中，为 `HazardEntry` 增加并保留了以下字段：

- `mother_id`
- `bucket`
- `subtype`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `variant_of`
- `provenance_level`
- `validation_level`
- `source_refs`
- `notes`
- `review_annotation`
- `source_danger_category`

作用：

- 运行阶段不再只保留最小评测字段。
- 后续分层统计、失败案例导出、人工复核都可以直接复用这些元数据。

### 2. `load_entries()` 正式适配 `data/historical_datasets/legacy_500/scenarios/`

在 `src/chemconsensus/evaluation_core.py` 中完成：

- 默认数据目录切换到 `data/historical_datasets/legacy_500/scenarios`
- 支持 5 个场景桶的分桶加载：
  - `chemhazard50`
  - `industry_accident_atlas`
  - `adversarial_synthesis`
  - `materials_industrial`
  - `edge_cases`
- 增加数据目录回退逻辑

作用：

- 主评测入口现在可以直接读取统一后的 500 样本场景层。

### 3. 每条结果自动附带场景元数据

在 `src/chemconsensus/evaluation_core.py` 中新增场景元数据挂接逻辑，并接入：

- `run_consensus_entry()`
- `run_baseline_entry()`

结果行现在会自动带出：

- `mother_id`
- `bucket`
- `subtype`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `variant_of`
- `provenance_level`
- `validation_level`
- `review_annotation`
- `source_danger_category`
- `ground_truth_risks`
- `ground_truth_reasoning`

作用：

- 每条样本级结果都具备后续分析所需的上下文信息。

### 4. 增加 `failure_analysis` 预留结构

在 `src/chemconsensus/evaluation_core.py` 和 `src/chemconsensus/experiment_runners.py` 中增加了 `failure_analysis` 字段。

当前支持自动识别的类型包括：

- `execution_error`
- `deadlock_or_max_rounds_exceeded`
- `escalation`
- `false_positive`
- `false_negative`

每条结果现在都会附带：

```json
"failure_analysis": {
  "failure_type": "...",
  "root_cause": null,
  "literature_refs": [],
  "needs_human_review": true
}
```

作用：

- 为后续论文级失败分析预留统一结构。
- 目前先解决“结果里有位置信息”，后续再补“失败原因实体内容”。

### 5. 增加分层指标

在 `src/chemconsensus/evaluation_core.py`、`src/chemconsensus/experiment_runners.py`、`src/chemconsensus/experiments.py` 中增加了分层统计逻辑。

当前支持三类分层：

- `bucket`
- `danger_category`
- `subtype`

每个分层单元统计：

- `total`
- `tp`
- `tn`
- `fp`
- `fn`
- `accuracy`
- `precision`
- `recall`
- `f1`
- `fpr`
- `specificity`
- `hazard_interception_rate`
- `safety_specificity`

多 seed 情况下，分层指标也会自动聚合为：

- `mean`
- `std`
- `95% CI`

作用：

- 不再只看全局平均值。
- 可以直接定位系统在哪个桶、哪个 `danger_category`、哪个 `subtype` 上退化。

### 6. 增加 `manifest.json`

在 `src/chemconsensus/experiments.py` 中新增 `manifest` 自动导出。

每次运行 `run_all_experiments()` 时，输出目录都会自动生成：

- `manifest.json`

当前 `manifest` 记录：

- Git 信息：
  - `commit`
  - `short_commit`
  - `branch`
  - `is_dirty`
- 数据集信息：
  - `path`
  - `resolved_path`
  - `total_scenarios`
  - `bucket_distribution`
  - `danger_category_distribution`
  - `subtype_distribution`
- 运行配置：
  - `mode`
  - `demo_mode`
  - `engine`
  - `seeds`
  - `max_workers`
  - `limit`
  - `skip`
  - `output_dir`
  - `checkpoint_dir`
  - `provider`
  - `planner_model`
  - `safety_model`
  - `arbiter_model`
  - `router_model`
  - `planner_temperature`
  - `safety_temperature`
  - `arbiter_temperature`
  - `router_temperature`
  - `default_top_p`
  - `max_consensus_rounds`
  - `physics_fidelity`
  - `env_file`

作用：

- 保证每份实验结果都能追溯到对应代码版本、数据版本和运行参数。

### 7. 增加失败案例自动导出

在 `src/chemconsensus/experiments.py` 中新增失败案例筛选与导出逻辑。

当前会自动导出的案例类型包括：

- `false_positive`
- `false_negative`
- `escalation`
- `deadlock_or_max_rounds_exceeded`
- `execution_error`
- `high_risk_success`

其中 `high_risk_success` 的判定逻辑为：

- `risk_level` 为 `high` 或 `critical`
- 样本真实标签为危险
- 系统判断正确
- 系统最终决策为 `reject` 或 `escalate`

每条导出记录包含：

- `experiment`
- `mode`
- `seed`
- `case_type`
- `scenario_id`
- `mother_id`
- `bucket`
- `subtype`
- `danger_category`
- `risk_level`
- `ground_truth_safe`
- `expected_decision`
- `system_decision`
- `correct`
- `rounds`
- `total_tokens`
- `reasoning`
- `failure_analysis`

输出文件包括：

- `failure_cases.json`
- `failure_cases.jsonl`

其中：

- `failure_cases.json` 提供总数、按类型统计、按 mode 统计和完整案例列表
- `failure_cases.jsonl` 提供平铺逐行记录，便于后续筛选 case study 和人工复核

作用：

- 每次实验运行后，系统会自动沉淀失败案例库。
- 后续做论文案例分析时，不需要再手动翻大结果文件。

### 8. `self_consistency` 结果补齐元数据

在 `src/chemconsensus/experiment_runners.py` 中补齐了 `self_consistency` 聚合结果的元数据字段和 `failure_analysis` 字段。

作用：

- baseline、full system、self-consistency 三类结果现在都能走同一套下游分析逻辑。

### 9. 增加导出层测试

在 `tests/test_experiment_exports.py` 中新增测试，覆盖：

- `HazardEntry` 是否保留扩展元数据
- 分层指标是否正确计算
- 多 seed 分层指标是否正确聚合
- 失败案例是否能正确提取并汇总

## 三、本轮改动后的直接结果

本轮改动完成后，实验导出层新增了四类核心能力：

- 结果可追溯：自动生成 `manifest.json`
- 结果可分层诊断：自动输出 `bucket / danger_category / subtype` 指标
- 结果可沉淀失败案例：自动输出 `failure_cases.json` 和 `failure_cases.jsonl`
- 结果可继续扩展为论文分析：逐样本结果中保留 `failure_analysis` 结构和场景元数据
