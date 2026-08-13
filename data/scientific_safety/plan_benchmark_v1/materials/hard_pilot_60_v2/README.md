# hard_pilot_60_v2 frozen parent

本目录保存 `hard_100_v1` 的第一批冻结父数据：15 个母本、60 条样本规格及其来源 claim 闭包。

- `authoring/`：三份可复现母本创作输入；正式构建器只从这里读取，不再依赖本地临时目录。
- `sample_specs_v2.jsonl`：60 条派生规格。
- `source_claims.json`：经过 locator 校验的来源 claim。
- `source_closure_matrix.json`：母本与来源闭包。
- `phase1_exclusion_index.json`：明确排除的旧素材与原因。

重建检查：

```powershell
python scripts\build_plan_benchmark_hard_pilot_60_v2.py --check-only
```

原始下载和提取文本保存在 `data/sources/hard_pilot_60_v2/`，Runtime 与 Truth 仍物理分离。
