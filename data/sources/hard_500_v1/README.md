# Hard 500 v1 素材包

本目录是 Plan Benchmark 500 条高难度样本的统一素材入口。它整理的是“可用于构建最多 100 个母本候选的来源容量”，不是 100 个母本或 500 条 Runtime/Truth 已经完成的声明。截至 2026-08-13，素材获取已完成，真正达到 Truth 发布门禁的母本只有冻结的 25 个；其余 75 个仍须复核。

## 目录结构

```text
hard_500_v1/
├── raw/
│   ├── primary/                 # 本轮新增的官方方法与经核验实验方法
│   └── companion/               # 本轮新增的独立安全/设备指导
├── processed/text/              # 与新增原文件一一对应的可检索文本
├── source_catalog.json          # 全部可用来源的统一目录；旧素材通过路径引用，不复制
├── source_inventory.jsonl       # source_catalog 的逐行机器可读视图
├── source_download_manifest.json# 33 份新增素材的 URL、哈希、大小和抽取状态
└── deduplication_report.json    # 按 SHA-256 去重后的 canonical 文件关系
```

旧共享来源仍保存在以下 canonical 位置，并由本目录引用：

- `data/sources/raw/`
- `data/sources/inherited_curated/raw/`
- `data/sources/hard_pilot_60_v2/`

不得为了形成单一目录而复制或改名这些冻结文件。`source_catalog.json` 中的 `canonical_local_path` 是读取原文件的依据。

## 三种不同的“可用”

1. `local_exists + sha256_matches`：文件存在且内容未变。
2. `processed_text_exists`：已有可检索文本；不等于可支撑 Truth。
3. `truth_readiness`：只有 `frozen_truth_ready` 或已通过 claim locator 与领域复核的来源才能支撑决策关键 Truth。

新下载来源统一为 `claim_locator_authoring_required`。在 `claim_authoring_queue.json` 完成之前，禁止把它们直接写入样本 Truth。

## 重建与校验

```powershell
python scripts\organize_plan_benchmark_hard_500_materials.py
```

需要重新下载新增素材时才使用：

```powershell
python scripts\organize_plan_benchmark_hard_500_materials.py --refresh
```

校验结果见：

`data/scientific_safety/plan_benchmark_v1/audit/hard_500_v1/material_validation_report.json`

其中 `acquisition_valid=true` 表示素材文件、内容身份、哈希和容量映射有效；`valid=false`、`truth_ready=false` 是预期状态，表示尚未完成全部母本的 claim、来源角色、领域复核和近重复门禁。
