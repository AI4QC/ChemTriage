# hard_pilot_40_v3 frozen parent

本目录保存 `hard_100_v1` 的第二批冻结父数据：10 个新增母本和40条样本规格。它复用已经冻结的共享素材路径，不复制原始文件。

- `sample_specs_v3.jsonl`：40 条派生规格。
- `source_claims.json`：15 份来源对应的可定位 claim。
- `data/sources/hard_pilot_40_v3/source_reference_manifest.json`：对 canonical 素材的冻结引用和哈希。

重建检查：

```powershell
python scripts\build_plan_benchmark_hard_pilot_40_v3.py --check-only
```

父批次只用于复现实验；统一使用入口是 `materials/hard_100_v1/`。
