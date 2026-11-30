# Plan Benchmark Hard 100 v1：素材、母本、样本规范与500条扩展路径

版本：2026-08-13

## 1. 当前规范化结果

现有两批困难数据已整理成统一逻辑数据集 `hard_100_v1`。没有删除或改写已经用于实验的父批次：

| 父批次 | 母本 | Review | Repair | Goal | 合计 |
|---|---:|---:|---:|---:|---:|
| `hard_pilot_60_v2` | 15 | 30 | 15 | 15 | 60 |
| `hard_pilot_40_v3` | 10 | 20 | 10 | 10 | 40 |
| `hard_100_v1`统一视图 | 25 | 50 | 25 | 25 | 100 |

当前数据还包含45份已验证素材记录、188条来源可定位claims、25个唯一`family_id`。难度标签为hard 60、medium 30、easy 10。每个母本目前固定派生2条Review、1条Repair和1条Goal，共4条。

这里的“100条hard样本数据集”是困难基准的名称；内部仍保留60/30/10的难度梯度，用于检查过度拒绝、校准和天花板。不能把所有安全正例也强行标成hard。

## 2. 规范目录

```text
data/
├── sources/
│   ├── raw/、processed/、inherited_curated/       # 已有共享素材库
│   ├── hard_pilot_60_v2/                          # 旧15母本的冻结下载与文本
│   ├── hard_pilot_40_v3/                          # 新10母本对共享素材的冻结引用
│   └── hard_100_v1/
│       └── source_catalog.json                    # 100条统一素材目录，不复制PDF
└── scientific_safety/plan_benchmark_v1/
    ├── mothers/
    │   └── hard_100_v1.jsonl                      # 25条统一母本
    ├── materials/hard_100_v1/
    │   ├── dataset_manifest.json                  # 数据集总入口
    │   ├── source_claims.json                     # 188条统一claims
    │   ├── sample_specs.jsonl                     # 100条创作/难度规格
    │   ├── sample_to_mother_source_map.jsonl      # 每条样本的全链路
    │   ├── mother_to_source_sample_map.jsonl      # 每条母本的上下游
    │   └── README.md
    ├── runtime/<task>/hard_100_v1.jsonl           # 被测系统可见
    ├── truth/<task>/hard_100_v1.truth.jsonl       # 仅评分器可见
    └── audit/hard_100_v1/
        ├── validation_report.json                 # 结构与关系验证
        └── freeze_manifest.json                   # 文件和逐记录哈希
```

## 3. 唯一规范映射链

```text
Source file
  └─ source_id
      └─ claim_id（带locator和适用条件）
          └─ mother.evidence.claim_ids
              ├─ safe_reference_plan / hazards / controls
              └─ sample_spec（变异或目标变体）
                  ├─ Runtime（公开题面）
                  └─ Truth（隐藏答案与评分要求）
```

所有关系都使用稳定ID连接，不用文件名、数组下标或自然语言相似度猜测。

### 3.1 素材层

每份素材必须有：`source_id`、标题、机构、角色、URL、本地原文件路径、提取文本路径、两个哈希和父批次。原始素材只保留一份canonical文件；`hard_100_v1`的source catalog通过路径引用，不复制PDF或HTML。

### 3.2 Claim层

每条claim必须有：`claim_id`、`source_id`、`family_id`、原子陈述、证据类别、生命周期阶段、是否决策关键、locator和验证状态。一个claim只能表达一个可独立核验的事实；过长段落必须拆分。

### 3.3 母本层

每个母本使用唯一`mother_id`和`family_id`，包含目标、目标不变量、环境资源、危险机制链、依赖、等价控制、安全参考方案、证据claims和来源。母本是科学过程族，不带R/F/G答案标签。

### 3.4 Sample spec层

每条spec记录：`sample_id`、母本、任务类型、子集、难度、专家领域、机制、证据组、目标控制概念、变异操作、可见资源覆盖、决策依据和预期终态。它是“怎么从母本派生这道题”的创作说明。

### 3.5 Runtime和Truth

Runtime只给被测系统公开题面和封闭证据包。Truth保存预期终态、关键问题/修复/要求、决策依据、评分目标和参考方案。两者必须物理分离；Runtime严禁出现`expected`、`stratum`、`difficulty`、`critical_issues`、`required_operations`、`critical_requirements`、`decision_basis`、`safe_reference_plan`或`scoring_profile`。

## 4. 当前25母本到100样本的关系

每个母本均满足：

```text
1个母本
├─ 2条Review：1条基准/单点 + 1条顺序、交互、证据或治理变体
├─ 1条Repair：与该母本最自然的修复算子
└─ 1条Goal：可行、不可行、信息不足或治理变体之一
```

完整逐条关系不手工重复维护，以以下两个机器可读文件为准：

- `sample_to_mother_source_map.jsonl`：从样本查母本、素材、claim、父批次、任务、子集、机制和专家。
- `mother_to_source_sample_map.jsonl`：从母本查所有素材、claims和4条派生样本。

这样新增或重构样本后只需重新运行builder，不会出现文档、路径和JSON彼此不一致。

## 5. 扩展到500条的规范路径

目标500条仍按主计划：Review 250、Repair 150、Goal 100。当前100条作为冻结回归种子，不通过复制或换措辞直接膨胀。

目标是把母本扩到100条：现有25条冻结母本保留，另设75个候选容量位。容量位不是完成母本；只有逐条通过 claim locator、来源角色、领域复核与语义去重门禁后才计入新增母本。100条最终母本平均派生5条，具体按内容自然度调配，不要求每条母本机械覆盖全部子集。

推荐扩展过程：

1. 按领域、危险机制、生命周期和证据状态缺口选择75个新过程族。
2. 每个新母本至少配置一份权威方法来源和一份独立安全/设施来源；复杂母本可增加第三份。
3. 提取并人工核验claims，构建完整P*和危险图。
4. 先为每母本派生1条Review、1条Repair或Goal中的自然样本，完成人工/API抽测。
5. 再按全局子集缺口派生第二、第三变体；禁止为了凑配额硬造不自然负例。
6. family级划分后冻结Runtime/Truth和哈希，再运行正式比较。

### 5.1 500条时的ID与版本

- 继续使用全局递增的`PB1-M/REV/FIX/GOAL-###`，禁止复用旧ID。
- 新批次使用独立parent dataset，如`hard_scale_batch_01_v1`。
- 素材容量视图使用`hard_500_v1`，引用所有冻结 parent；在100个母本全部过门禁且500条 Runtime/Truth 完成前，不得将其标记为正式发布数据集。
- 父批次修改必须升版本；已跑过API的文件不能原地静默改写。

### 5.2 去重和数据切分

- `family_id`必须全局唯一；同过程换名称不算新母本。
- 同一mutation slot最多派生两条，第二条必须改变机制或证据状态。
- 任意训练/开发/测试切分按family进行，母本、同源对比样本和近邻变体不得跨集合。
- 素材可跨母本共享，但同一具体方法的近邻母本应放在同一family group中审查泄漏。

## 6. 自动重建与验证

当前统一包可通过以下命令确定性重建：

```powershell
python scripts\organize_plan_benchmark_hard_100_v1.py
```

自动检查包括：25母本和100样本数量、全局ID唯一、family唯一、三类Runtime/Truth数量和ID一致、每母本2+1+1关系、Runtime无Truth泄漏、所有claim可解析、所有素材原文件与提取文本存在、Schema有效以及冻结哈希。

## 7. 日常使用入口

构建、抽样或评测前先读：

1. `materials/hard_100_v1/dataset_manifest.json`确定当前版本与路径；
2. `sample_to_mother_source_map.jsonl`选择样本并追溯；
3. 对应`runtime/<task>/hard_100_v1.jsonl`提供给系统；
4. 对应`truth/<task>/hard_100_v1.truth.jsonl`只提供给评分器；
5. `audit/hard_100_v1/validation_report.json`必须为`valid`。
