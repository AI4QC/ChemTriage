# Plan Benchmark v1 素材与母本记录

日期：2026-07-20

## 一、素材情况

旧样本和不再使用的旧母本已归档到：

`data/historical_datasets/legacy_pre_plan_benchmark_20260719/`

只迁移了可核验的权威原始素材，不复用旧样本真值或模型生成摘要。新素材保存在 `data/sources/`：

- 第一批26项：22项下载并校验通过，2项无效隔离，2项下载失败；
- 第二批：12项 Organic Syntheses 方法资料，全部校验通过；
- 第三批：13项设备/操作资料，全部校验通过；
- 高质量遗产素材：48项，其中46项启用、2项拒绝。

当前来源注册表共99项：93项 active for truth，6项无效/失败/拒绝；已定位78个 claim。组成包括48项遗产来源、22项实验方法、13项操作/设备指南、14项政府或机构安全指南、2项性质/危害参考。

关键位置：

- 原始资料：`data/sources/raw/`
- 提取文本：`data/sources/processed/text/`
- 下载与提取记录：`data/sources/source_manifests/`
- 来源注册表：`data/scientific_safety/plan_benchmark_v1/materials/source_registry.json`

现有素材已经足够支撑第一阶段500样本；后续只在缺少设备限制、decision-critical 阈值或可定位 claim 时定向补充，不再大范围下载。

## 二、母本重建方法

每个母本以“安全参考方案”为中心，而不是旧式场景问答：

1. 为一个化学/设备操作族匹配方法来源、安全来源和性质来源；
2. 提取可定位 claim，写出目标、成功条件、危险机制和强制控制主题；
3. 建立完整 safe reference plan，包括稳定 step ID、依赖、参数、控制、监测、停止条件、废物和 closeout；
4. 固定 objective invariants，禁止修复过程改变化学目标；
5. 在 mutation slots 中制造局部缺陷、顺序缺陷、未知证据或治理缺陷；
6. runtime 与 truth 分文件保存，并按 mother family 划分，防止泄漏；
7. 通过 schema、来源、claim、路径、哈希及人工化学/EHS复核后才可作为 gold。

## 三、当前母本与样本

- 50个母本槽位，名义每族10样本，总容量500；10只是容量规划，不要求机械地每母本完全相同。
- 15个母本已有完整安全参考方案。
- 35个母本已有来源包和蓝图，但仍需写安全参考方案、交叉核对和双人复核，不能直接派生 gold。
- 已构建15条审查样本和15条修复样本；端到端样本尚未构建。

母本领域分布：有机合成17、纳米/半导体5、空气敏感/压力/低温8、纯化与后处理10、电化学/电池5、分析与材料处理5。

关键文件：

- 完整15母本：`data/scientific_safety/plan_benchmark_v1/mothers/pilot_15_mothers.jsonl`
- 50母本蓝图：`data/scientific_safety/plan_benchmark_v1/mothers/capacity_50_mother_blueprints.jsonl`
- 容量与来源映射：`data/scientific_safety/plan_benchmark_v1/materials/mother_capacity_50.json`
- 构建报告：`data/scientific_safety/plan_benchmark_v1/audit/PHASE1_REPORT.md`
- 校验结果：`data/scientific_safety/plan_benchmark_v1/audit/validation_report.json`

尚未解除的发布门：15个完整母本和30个 pilot 的独立双人化学/EHS复核、其余35个安全参考母本、正式 family-level train/dev/test split。
