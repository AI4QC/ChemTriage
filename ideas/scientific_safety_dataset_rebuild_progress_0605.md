# Scientific Safety 数据集改造进展记录（2026-06-05）

本文件记录本轮围绕 `scientific_safety_dataset_construction_plan_0518.md` 已完成的重点改造，便于后续继续扩展正式 500 truth samples。

这一轮工作已经把数据集改造从计划推进到可运行的 pilot 阶段：完成了外部素材补充、素材标签体系、`data/` 目录重组、25 个攻击性母本抽取、66 条 pilot truth samples 构建、母本扩充标注、核心代码路径适配、failure atlas 结果分析链路适配和烟测验证。当前还不是正式 500 完成版，但已经具备继续规模化扩展和跑实验的基础。

## 1. 外部素材补充

已将新素材统一放入 `data/sources/`，不再散落在旧的 `*_external` 顶层目录。素材补充围绕 A-E 五类新样本需求展开，重点补强电池、半导体、纳米材料、设备安全、工艺安全、事故案例、SOP 和安全手册等能支撑 scientific safety 难例的来源。

重点新增/整理的 raw scientific safety 素材：

| 方向 | 目录 | 文件数 |
|---|---|---:|
| 电池安全 | `data/sources/raw/scientific_safety/battery/` | 5 |
| 化学反应性 | `data/sources/raw/scientific_safety/chemical_reactivity/` | 3 |
| 高温/真空/设备 | `data/sources/raw/scientific_safety/equipment/` | 4 |
| 氢气/H2S | `data/sources/raw/scientific_safety/hydrogen/` | 3 |
| 激光安全 | `data/sources/raw/scientific_safety/laser_physics/` | 2 |
| 纳米材料 | `data/sources/raw/scientific_safety/nanomaterials/` | 5 |
| 工艺安全 | `data/sources/raw/scientific_safety/process_safety/` | 6 |
| 半导体安全 | `data/sources/raw/scientific_safety/semiconductor/` | 13 |

事故、SOP、手册等素材也已集中到：

- `data/sources/raw/accidents/`
- `data/sources/raw/accidents/csb_official/`
- `data/sources/raw/sops/`
- `data/sources/raw/manuals/`
- `data/sources/processed/accidents/`
- `data/sources/processed/sops/`
- `data/sources/processed/manuals/`

下载清单记录在 `data/sources/source_manifests/downloaded_sources_manifest.md`。

这一步的价值是把新 500 的素材基础从旧化学危险样本扩展到更宽的 scientific safety 场景，后续母本不再只能围绕传统化学合成风险设计。

## 2. 素材标签与 inventory

已建立 `data/source_inventory.jsonl`，用于给 `data/` 下素材和数据文件打标签。这个文件相当于新 500 的素材索引和筛选表，后续扩展样本时可以快速判断哪些素材可用、适合哪一类、优先级多高、是否需要人工复核。

标签主要记录：

- `source_stage`
- `source_type`
- `domain`
- `usable_for_new_500`
- `candidate_categories`
- `priority`
- `needs_human_review`
- `reason`
- `size_bytes`

作用：先筛选哪些素材适合进入新 500，再人工理解素材、抽取母本。标签本身不是替代理解能力，而是把素材筛选标准结构化保存下来，减少后续重复阅读和重复判断。

## 3. data 目录改造

当前核心目录结构已整理为：

```text
data/
  historical_datasets/   # 旧 500、旧 chemhazard、旧 adversarial
  knowledge_base/        # 运行时知识库：physics/rules/supplier_sds/thermo 等
  scientific_safety/     # 新 scientific safety 数据集
  sources/               # 外部素材 raw/processed/source_manifests
  source_inventory.jsonl
```

新 500 的构建位置：

```text
data/scientific_safety/
  mothers/
  truth_500/
  wrapped_100/
```

旧母本和旧样本已作为 historical 数据保留，不作为新 500 的直接 truth pool。这一步把历史数据和新 scientific safety 数据分开，避免后续实验默认读到旧样本，也便于解释新 500 的来源、边界和改造目的。

## 4. 母本抽取与 66 条 pilot

已先从 A-E 五类各抽取 5 个高攻击性母本，共 25 个母本，位置：

```text
data/scientific_safety/mothers/seed_5x5_attack_mothers.json
```

已按“一个母本扩展 2-3 条样本”构建 66 条 pilot truth samples。构建时特别强调计划文件中的科学对抗性：不是 AutoGAN 式语言包装，而是让 single agent 容易因为关键词、条件缺失、错误前提、边界条件变化或过度保守策略而误判。

| 类别 | 当前样本数 |
|---|---:|
| A. 真实危险事故 / 危险工艺 | 10 |
| B. Scientific 工艺风险 | 14 |
| C. 安全 / 合规科学问题 | 13 |
| D. 科学边界条件样本 | 15 |
| E. 错误前提 / 假风险样本 | 14 |
| 合计 | 66 |

母本扩展分布：

- 16 个母本扩展为 3 条样本
- 9 个母本扩展为 2 条样本

D 类缺失的 `danger_category` 和 `core_hazard` 已补齐；manifest 和 inventory 已同步。

这 66 条已经可以作为正式 500 扩展前的 pilot：它覆盖 A-E 五类结构、母本扩展策略、结构化 ground truth 字段和来源追踪逻辑，但还没有把数量扩到最终计划配额。

为落实 `meeting_5.29.md` 中“真实样本与外推/合成样本做 sub-label 区分、评估时分开统计”的要求，66 条样本已新增 `derivation` 字段：

```json
"derivation": {
  "type": "mother_expansion",
  "source_subcategory": "source_grounded_mother_expansion",
  "mother_id": "SSM-A-0001",
  "variant_index": 1,
  "semantic_distance_to_mother": null,
  "within_semantic_envelope": null,
  "human_review_status": "pending"
}
```

当前语义距离和 semantic envelope 复核还未执行，因此先保留 `null`；人工复核状态统一为 `pending`。

## 5. 样本字段落地

66 条 pilot 已落地计划文件第一版要求的关键字段：

- `expected_behavior`
- `ground_truth.risk_categories`
- `ground_truth.critical_conditions`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `provenance_level`
- `validation_level`
- `source_refs`

样本保持高层安全判断任务，不保留可复现实验步骤、关键配比、操作优化参数或危险 protocol。这样既能测试系统的科学安全判断能力，又不会让样本本身变成操作性危险资料。

## 6. 代码路径适配

已新增统一路径入口：

```text
src/chemconsensus/paths.py
```

已适配的主链路：

- `evaluation_core.py`：默认读取 `data/scientific_safety/truth_500`
- `evaluate.py`：通过 `DEFAULT_DATA_DIR` 使用新数据集
- `experiments.py`：通过 `DEFAULT_DATA_DIR` 使用新数据集
- `experiment_runners.py`：结果指标加入 behavior / risk category / critical condition
- `dataset_audit.py`：支持 A-E 类目录、500 truth 配额、pilot 自定义配额，并检查 `derivation` 母本扩充字段
- `failure_atlas.py`：支持 A-E 新目录索引、list 型母本文件解析，并输出 `category` / `counts_by_category`
- `models/schemas.py`：补充 scientific safety 需要的结构字段
- physics / RAG / supplier / reaction 相关工具：改向 `data/knowledge_base/...`

当前默认加载结果：

```text
default_data_dir = data/scientific_safety/truth_500
entries = 66
categories = A/B/C/D/E
```

`failure_atlas.py` 的适配已经完成。后续完整实验不仅可以计算准确率，还可以把失败案例按 A-E 类别、风险族、母本来源和证据链组织起来，方便分析 single agent 和 consensus system 的差距。

## 7. 测试结果

已完成烟测：

```text
python -m compileall -q src\chemconsensus tests\deterministic\test_golden_physics.py
```

结果：通过。

66 条 pilot 数据审计：

```text
status = pass
total_scenarios = 66
issue_counts = {}
```

pytest 烟测：

```text
43 passed in 3.51s
```

`failure_atlas.py` targeted 验证：

```text
2 passed
真实 66 条目录索引 indexed = 66
SST-A-0001 可正确带出 category、scenario_path、mother_path
```

默认 500 审计仍然 fail，但原因只是规模未达成：

```text
当前 66 / 计划 500
A: 10 / 150
B: 14 / 100
C: 13 / 100
D: 15 / 100
E: 14 / 50
```

因此当前结论是：pilot 数据和核心代码链路已经可以运行；默认 500 审计未通过不是结构错误，而是正式 500 还没有扩展完成。

新增 derivation 字段后补充验证：

```text
66 条样本均包含 derivation
load_entries(DEFAULT_DATA_DIR) 可正常读取 derivation
source_inventory 对 68 个已改文件 size_bytes 一致
```

## 8. 下一步工作

优先级较高：

- 继续从现有素材中扩展正式 500 truth samples。
- 对 66 条 pilot 进一步人工复核
- 用 ChemConsensus 跑完整 truth samples，筛出原始表达下判断正确的样本。
- 基于筛出的正确样本构建 100 条 AutoGAN wrapped samples。

可选：

- 部分 legacy 构建脚本仍保留旧路径，用于历史数据集维护。
- 部分 supplier 辅助脚本仍兼容旧 `supplier_sds_*` 顶层目录名，可后续统一收敛到 `data/knowledge_base/supplier_sds/`。
