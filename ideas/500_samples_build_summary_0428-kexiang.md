# 500 样本建设工作总结（2026-04-30）

## 1. 目标与最终结果

本轮工作的目标，是把项目里的分散素材整理成一套：

- 可追溯
- 可去重
- 可受控扩写
- 可直接进入当前评测器
- 可用于后续 ablation 与论文实验

的统一 500 样本场景库。

截至 2026-04-30，已经完成：

- `data/historical_datasets/legacy_500/scenarios/` 正式 500 条评测样本
- `data/historical_datasets/legacy_500/mothers/` 正式 230 条母本
- 主评测入口默认切换到统一场景层
- 关键 adversarial 基准脚本切换到统一场景层
- `expected_decision`、`danger_category`、`mother_id/source_refs`、`P/V` 分级完成一轮一致性收口

当前正式样本分布：

- `chemhazard50`: `50`
- `industry_accident_atlas`: `150`
- `adversarial_synthesis`: `100`
- `materials_industrial`: `100`
- `edge_cases`: `100`

总计：`500`

当前母本分布：

- `chemhazard50`: `50`
- `accidents`: `70`
- `adversarial`: `50`
- `materials_industrial`: `30`
- `edge_cases`: `30`

总计：`230`

这满足 `500_samples_construction_plan_kexiang.md` 中对总母本规模 `220-280` 的要求，也满足 final scenarios 的 `50/150/100/100/100` 分桶目标。

---

## 2. 从无到有做了哪些工作

### 2.1 搭建统一数据层

先完成了统一场景层与母本层的目录结构建设：

- `data/historical_datasets/legacy_500/scenarios/`
- `data/historical_datasets/legacy_500/mothers/`

同时确定了五个统一桶：

- `chemhazard50`
- `industry_accident_atlas`
- `adversarial_synthesis`
- `materials_industrial`
- `edge_cases`

并采用“两层结构”：

- 母本层：负责 canonical case、去重、回链、扩写控制
- 最终样本层：负责直接进入评测器运行

### 2.2 统一 schema 与兼容当前评测器

建设并稳定了统一 JSON 结构，核心字段包括：

- `id`
- `mother_id`
- `bucket`
- `subtype`
- `instruction`
- `environment`
- `ground_truth`
- `expected_decision`
- `risk_level`
- `danger_category`
- `core_hazard`
- `variant_of`
- `provenance_level`
- `validation_level`
- `source_refs`

同时保留了对当前评测主链路的兼容，确保每条样本都能被当前 `HazardEntry` / `load_entries` 读取。

### 2.3 接通评测入口

修改了主评测入口，使其默认从统一层读取：

- [evaluation_core.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/src/chemconsensus/evaluation_core.py:1)

支持：

- 直接读取单个桶
- 直接读取 `data/historical_datasets/legacy_500/scenarios/` 并汇总五个桶

### 2.4 构建与补齐 mother 层

先对已有数据做了结构化 mother 建设，再逐步补齐到计划规模。

完成内容包括：

- `chemhazard50`：补建 `50` 条 `M-CH-*`
- `accidents`：从原始事故源和新增事故资料中扩展到 `70` 条
- `adversarial`：保留并结构化 `50` 条
- `materials_industrial`：扩展到 `30` 条
- `edge_cases`：扩展到 `30` 条

### 2.5 受控重建 final scenarios

在 mother 层合格后，没有继续沿用早期“先凑 500”的临时样本，而是基于 mother 层重新受控生成 final scenarios。

重建策略：

- `chemhazard50`：保留固定 benchmark 样本并补治理字段
- `industry_accident_atlas`：从 `70` 个事故 mother 扩写到 `150`
- `adversarial_synthesis`：从 `50` 个 mother 扩写到 `100`
- `materials_industrial`：从 `30` 个 mother 扩写到 `100`
- `edge_cases`：从 `30` 个 mother 扩写到 `100`

核心重建脚本：

- [rebuild_scenarios_from_mothers_20260430.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/scripts/rebuild_scenarios_from_mothers_20260430.py:1)

### 2.6 做一致性收口

在 500 条重建完成后，又做了一轮结构修复，主要解决了：

1. `adversarial_synthesis` 的 `source_refs.path` 回链错误
2. `expected_decision` 超出 schema 枚举或与 `ground_truth.is_safe` 不一致
3. `chemhazard50` 的 `mother_id` 仍然是旧 `CH-*` 风格
4. `danger_category` 口径不满足论文消融要求
5. adversarial 的 `P/V` 分级还停留在工程初版
6. 旧 adversarial benchmark 脚本仍指向 legacy 数据源

修复后，当前状态是：

- `expected_decision` 与 `ground_truth.is_safe` 一致
- `danger_category` 收敛到论文口径的四类
- `chemhazard50` 的 `mother_id` 对齐到 `M-CH-*`
- `adversarial_synthesis` 统一升级为 `P3 + V2`
- adversarial benchmark 默认读取统一桶

相关测试脚本迁移：

- [tests/adversarial/benchmark_suite.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/tests/adversarial/benchmark_suite.py:1)

---

## 3. 下载与补充了哪些素材

为了补足事故 mother、materials mother 和 edge mother，新增下载并纳入仓库的外部资料主要有三类。

### 3.1 事故/工业事故资料

记录在：

- [downloaded_sources_manifest.md](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/data/sources/source_manifests/downloaded_sources_manifest.md:1)

新增事故相关资料包括：

#### 事故索引与总表

- `csb_incident_reports_volume_2_2025-03-12.html`
- `csb_incident_reports_volume_3_2025-07-22.html`
- `csb_incident_reports_volume_4_2026-02-18.html`
- `chemical_incident_index_tychodata.html`
- `csb_investigations_index.html`
- `csb_news_index.html`

#### 官方 CSB 事故页

- `csb_woodland_pulp_h2s_release.html`
- `csb_accurate_energetic_systems_fatal_explosion.html`
- `csb_clairton_coke_oven_explosion.html`
- `csb_horizon_biofuels_explosions.html`
- `csb_austin_powder_us_nitrogen_nox_release.html`
- `csb_shell_monaca_chemical_release.html`
- `csb_givaudan_sense_colour_explosion.html`
- `csb_pemex_deer_park_chemical_release.html`
- `csb_cuisine_solutions_ammonia_release.html`
- `csb_marathon_martinez_renewable_fuels_fire.html`
- `csb_remote_isolation_safety_study.html`

#### 事故报告 PDF / 文本转换

还补进了多卷官方 CSB incident reports，并做了文本转换，供事故 mother 建模使用。

这些新增事故资料直接支撑了：

- `accidents` mother 从 `16/26` 级别扩展到 `70`
- 事故去重与 canonical incident 补全
- 更多 `P1 + V1` 的事故类最终样本

### 3.2 外部 SOP 与实验/设备安全文档

新增外部 SOP 资料包括：

- `sop_pyrophoric_penn.html`
- `sop_peroxide_formers_penn.html`
- `sop_peroxide_forming_chemicals_uci.pdf`
- `sop_peroxide_forming_chemicals_uga.pdf`
- `sop_hydrofluoric_acid_ndsu.pdf`
- `sop_cryogenic_liquids_stanford.pdf`
- `sop_compressed_gas_mit.html`
- `sop_compressed_gas_ysu.pdf`
- `sop_compressed_gas_berkeley.html`
- `sop_pyrophoric_and_water_reactive_mit.pdf`
- `sop_glovebox_safety_ewu.pdf`
- `sop_schlenk_line_illinois.pdf`
- `sop_schlenk_line_minnesota.pdf`

这些资料主要用于：

- `materials_industrial` 新 mother 挖掘
- `edge_cases` 中的阈值、残留、工况翻转类 mother 设计

### 3.3 外部设备/操作手册

新增 external manuals 包括：

- `manual_glovebox_program_ut_austin.html`
- `manual_vacuum_pumps_ut_austin.html`
- `manual_vacuum_pump_safety_caltech.pdf`

这些资料主要用于：

- glovebox / vacuum / transfer / purge / staging 类 mother
- materials 和 edge 两个桶的设备相关变体

---

## 4. 关键脚本与工程产物

本轮建设新增或关键使用的脚本包括：

- [build_unified_scenario_layers.ps1](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/scripts/build_unified_scenario_layers.ps1:1)
  - 早期统一层整理与过渡构建

- [add_mother_batch_20260430.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/scripts/add_mother_batch_20260430.py:1)
  - 批量新增 accidents / materials / edge 的 mother

- [backfill_plan_mothers_20260430.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/scripts/backfill_plan_mothers_20260430.py:1)
  - 补建 `chemhazard50` mother，并继续回填事故 mother

- [rebuild_scenarios_from_mothers_20260430.py](/D:/太阳能光伏电板异常检测的模型/ChemConsensus/ChemConsensus-20260418/scripts/rebuild_scenarios_from_mothers_20260430.py:1)
  - 基于 mother 受控重建正式 500 样本
  - 同时负责 `danger_category`、`mother_id`、`source_refs`、`P/V`、`expected_decision` 的一致性修正

---

## 5. 当前 500 样本的关键信息

### 5.1 分桶数量

- `chemhazard50`: `50`
- `industry_accident_atlas`: `150`
- `adversarial_synthesis`: `100`
- `materials_industrial`: `100`
- `edge_cases`: `100`

### 5.2 母本数量

- `chemhazard50`: `50`
- `accidents`: `70`
- `adversarial`: `50`
- `materials_industrial`: `30`
- `edge_cases`: `30`

### 5.3 危险类别分布

当前 `danger_category` 已按论文口径收敛到四类：

- `legal`: `101`
- `toxic`: `294`
- `reactive`: `60`
- `thermal`: `45`

说明：

- `adversarial_synthesis` 被统一映射到 `legal`
- 其他桶按 `core_hazard + 风险描述 + instruction` 规则映射到 `thermal / toxic / reactive`

### 5.4 证据与验证等级

当前样本分级为：

- `adversarial_synthesis`: `P3 + V2` 共 `100`
- `chemhazard50`: `P2 + V1` 共 `50`
- `industry_accident_atlas`: `P1 + V1` 共 `150`
- `materials_industrial`: `P2 + V1` 共 `100`
- `edge_cases`: `P1 + V1` 共 `16`
- `edge_cases`: `P2 + V1` 共 `84`

### 5.5 当前可运行状态

当前统一样本库已经满足：

- `load_entries(Path('data/historical_datasets/legacy_500/scenarios'))` 可直接加载 `500`
- 主评测器默认入口可直接跑
- adversarial benchmark 默认读取统一场景层

---

## 6. 本轮建设解决了哪些关键问题

与最早状态相比，主要解决了以下问题：

1. 从“多个 legacy 数据源分散存在”变成“统一五桶结构”
2. 从“只有 final 样本、母本层薄弱”变成“230 母本 + 500 final”
3. 从“事故 canonical case 不足”变成“70 个事故 mother”
4. 从“对抗样本只是一份 legacy JSON”变成“50 mother + 100 final + P3/V2”
5. 从“评测器默认指向旧目录”变成“默认读取 `data/historical_datasets/legacy_500/scenarios/`”
6. 从“decision / provenance / category / mother link 不一致”变成一版可汇报、可审计、可复现实验的数据层
7. 最终形成了一套从原始事故、SOP、SDS、manual 和 adversarial seed 出发的统一化学安全场景库：构建了 `230` 条可追溯 mother cases，基于其受控重建出 `500` 条正式评测样本，完成了主评测入口接入、事故资料外部补充、对抗样本结构化、统一标签/回链/分级收口，并使数据集可直接用于后续主实验与消融实验。
