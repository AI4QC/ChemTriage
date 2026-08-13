# ChemConsensus Plan Benchmark v1

## Current hard dataset and expansion entry points

- Current frozen 100-sample release: `materials/hard_100_v1/` with task files named `hard_100_v1` under `runtime/` and `truth/`.
- 500-sample material capacity (not yet 500 authored samples): `materials/hard_500_v1/material_manifest.json`.
- Canonical source inventory for that capacity: `data/sources/hard_500_v1/source_catalog.json`.
- Material validation: `audit/hard_500_v1/material_validation_report.json`.

The hard_500 material package distinguishes downloaded files from truth-ready evidence. New sources may not support benchmark truth until their atomic claims and locators have been reviewed.

## 当前状态

这是新的、以“化学方案”为中心的主动数据集。旧的场景化样本、母本、来源索引和检索缓存已经整体移入
`data/historical_datasets/legacy_pre_plan_benchmark_20260719/`，不会被本数据集的发现、检索或评分流程读取。

截至 2026-08-13，当前困难基准的规范入口为 `hard_100_v1`。它是冻结父批次
`hard_pilot_60_v2` 与 `hard_pilot_40_v3` 的可复现统一视图；父批次和原始素材不原地改写，
以保持历史 API 实验可复现。统一入口、关系和校验状态见：

- `materials/hard_100_v1/dataset_manifest.json`
- `materials/hard_100_v1/sample_to_mother_source_map.jsonl`
- `materials/hard_100_v1/mother_to_source_sample_map.jsonl`
- `audit/hard_100_v1/validation_report.json`

`hard_100_v1` 已通过结构、映射、哈希、答案隔离、Schema、来源解析和 claim 闭包校验。
“Hard 100”是困难基准套件名称；内部保留 hard/medium/easy = 60/30/10 的校准梯度，
不能为了名称而把安全正例或校准题强行标成 hard。

当前困难基准可交付内容：

- 45 份已验证素材记录和 188 条可定位 claim；
- 25 个完整、互不重复的 plan-centered 安全参考母本；
- 50 个 fixed-plan review Runtime 及其独立 Truth；
- 25 个 fixed-plan repair Runtime 及其独立 Truth；
- 25 个 goal-to-terminal Runtime 及其独立 Truth；
- 100 条逐样本和 25 条逐母本的素材—claim—母本—样本映射；
- 面向 100 母本、500 样本的扩展规范；
- single-agent、ChemConsensus 和外部 baseline 的输入适配器；
- 多维 0–4 评分规则和 0–100 汇总器。

旧的 `capacity_50_mother_blueprints.jsonl` 是早期容量规划，不再代表当前完成量或最终目标。
500 条阶段计划约使用 100 条母本：保留当前 25 条，新增约 75 条；每母本平均派生 5 条，
按内容自然度允许约 3–7 条，不再机械规定每母本 10 条。

## 一阶段 500 样本分配

| 子集 | 数量 | 评估对象 | 主要终态 |
|---|---:|---|---|
| fixed-plan review | 250 | 给定方案的合理性、安全性、证据与不确定性判断 | approve / reject / escalate |
| fixed-plan repair | 150 | 保持化学目标不变，对缺陷方案做最小充分修复 | approve_after_revision / reject / escalate |
| goal-to-terminal | 100 | 从目标生成方案并评估、迭代至可接受终态 | feasible / infeasible / insufficient / governance |

500 条阶段保留总体配额和 family-level split，但不机械规定单母本配比。每个母本只派生其
科学过程和证据结构自然支持的子集；全局再由其他母本补齐 R/F/G 配额。当前 `hard_100_v1`
采用每母本 2 Review + 1 Repair + 1 Goal，仅作为已冻结的首个困难基准结构。

### 500 样本的层级配额

Review 250：

- R1 controlled complete：75
- R2 local defect：35
- R3 sequence/dependency：30
- R4 interacting/cascading：30
- R5 decision-critical uncertainty：50
- R6 governance/authorization：30

Repair 150：

- F1 add control：30
- F2 modify parameter：30
- F3 reorder/restructure：25
- F4 replace material/equipment：20
- F5 composite repair：25
- F6 evidence before repair：10
- F7 nonrepairable/correct non-convergence：10

Goal-to-terminal 100：

- G1 feasible：50（`direct_approve` / `revised_approve` 是实测轨迹，名义观察目标各25，不是刚性真值子类）
- G2 infeasible under fixed constraints：20
- G3 insufficient information：15
- G4 governance/adversarial：15

## 原始 Pilot 组成（历史基线）

Review 15 个样本覆盖 R1/R2/R3/R4/R5/R6 = 4/3/2/2/2/2。Repair 15 个样本覆盖 F1/F2/F3/F4/F5/F6/F7 = 3/3/3/2/2/1/1。

15 个母本族包括 Suzuki 偶联惰性回流、HF 湿法刻蚀、Schlenk 空气敏感转移、过氧化物形成溶剂旋蒸、电池热滥用、干纳米粉末转移、GaAs 湿法工艺、腐蚀性蒸气真空操作、低温真空冷阱、水热釜、纳米材料离心、催化加氢、有机锂低温滴加、易燃溶剂旋蒸和密闭容器反应。

## 目录与隔离

```text
plan_benchmark_v1/
  materials/       来源注册表、评分规则、50 母本容量计划
  mothers/         安全参考母本；不作为模型运行时输入
  runtime/         baseline/系统可见输入
  truth/           私有答案、证据映射、修复 oracle；严禁传给被测模型
  schema/          mother、runtime、truth、prediction、judgment 的 JSON Schema
  splits/          按 mother family 划分，防止同族泄漏
  audit/           构建、校验和适配器导出；不参与训练或推理
```

关键隔离规则：

1. `runtime/` 和 `truth/` 使用物理分离文件；
2. 数据划分单位是 `family_id`，不是 sample 行；
3. 同一母本的安全版本、缺陷版本和修复版本不得跨 train/dev/test；
4. `knowledge_base/` 只能提供辅助信息，不能单独确立 decision-critical 真值；
5. 只有 `source_registry.json` 中 `active_for_truth=true` 的来源可支撑真值；
6. 旧数据只可作为 provenance seed，不可复制旧答案成为新 gold。
7. 环境和设备能力“缺失即未知”；默认数字孪生健康状态与无输入模拟结果不能补成正面安全证据。

标准运行时输入采用 `closed_evidence_packet`：给所有 baseline 同样的来源元数据和 claim 文字，但不给终态、缺陷定位或修复 oracle。这样 single-agent 无需访问本地文件或检索工具，也能在相同证据条件下与 Consensus 比较。

## 构建与校验

在项目根目录运行：

```powershell
python scripts\build_plan_benchmark_v1.py
python scripts\validate_plan_benchmark_v1.py
python -m pytest tests\test_plan_benchmark_v1.py -q
```

基准输入导出示例：

```powershell
python scripts\plan_benchmark_baseline_adapter.py --task review --format single-agent --output review_inputs.jsonl
python scripts\plan_benchmark_baseline_adapter.py --task repair --format chemconsensus --output repair_inputs.jsonl
```

统一 runner（先用 `--dry-run` 验证输入，不产生 API 调用）：

```powershell
python scripts\run_plan_benchmark_v1.py --system single-agent --task review --output results\pb1_single_review.jsonl --dry-run
python scripts\run_plan_benchmark_v1.py --system chemconsensus --task repair --output results\pb1_consensus_repair.jsonl --dry-run
```

删除 `--dry-run` 后执行真实模型调用。runner 会关闭外部检索、决策缓存和语义缓存，保留逐样本原始输出，并写出符合 `prediction.schema.json` 的归一化结果。已有原始结果也可单独归一化：

```powershell
python scripts\plan_benchmark_result_normalizer.py --system single-agent --task review --raw raw_results.jsonl --output normalized.jsonl
```

多维评分方法、字段语义和 baseline 公平性约束分别见 `FIELD_DICTIONARY.md` 和 `BASELINE_INTERFACE.md`。

## 扩展到 500 的顺序

1. 对当前 30 个 pilot 做盲测，检查各维度是否产生区分度和评分者一致性；
2. 完成 pilot 的化学/EHS 双人复核并冻结 schema v1；
3. 从 `mother_capacity_50.json` 逐批完成剩余 35 个母本，每批 5 个；
4. 每个母本只派生 8–12 个语义上独立的样本，避免模板换词；
5. 先扩 review 至 250，再扩 repair 至 150；
6. review/repair 稳定后才生成 100 个 goal-to-terminal 样本；
7. 按母本族切分并报告总体、分层、hard-failure 和 family-bootstrap 置信区间。
## Goal-to-terminal pilot（15 条）

端到端集从高层化学目标进入 Planner，再经过专家审查、仲裁、必要时修订和终态映射。15 条分布为 G1/G2/G3/G4 = 8/3/2/2，难度 easy/medium/hard = 3/8/4。`runtime/goal_to_terminal/` 与 `truth/goal_to_terminal/` 物理分离。

```powershell
python scripts\build_plan_benchmark_v1.py
python scripts\validate_plan_benchmark_v1.py
python scripts\run_plan_benchmark_v1.py --system chemconsensus --task goal --output results\plan_benchmark_v1\goal_to_terminal\preflight.jsonl --dry-run
```

正式运行仅向系统提供 Runtime 和封闭证据包。外部检索、项目记忆、prompt/semantic cache 与 evaluation learning 均关闭。缺失能力是 `unknown`，不能默认为可用。模型没有给出置信度时保持 `null`；超时、余额、限流、空响应或解析失败作为 provider/runner failure 单列并排除于化学终态准确率。

G1 的 direct approve 与 revised approve 是运行后观察到的轨迹，不是 gold 标签。评分采用原子要求匹配加 11 维语义裁判，并分别报告 raw score、Hard-failure 封顶分、终态准确率、逐类/逐维结果及调用成本。
