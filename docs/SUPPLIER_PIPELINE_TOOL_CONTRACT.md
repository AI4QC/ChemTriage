# Supplier Pipeline Tool Contract | 供应商爬虫工具契约

This document defines the stable machine-friendly output produced by:

```bash
PYTHONPATH=src python3 scripts/run_supplier_pipeline.py <reagent> --format tool
```

本文件定义了统一供应商爬虫工具的稳定输出格式。上层 router agent、crawler agent 或批处理工作流应优先消费这个契约，而不是直接解析底层 `pipeline_status` 细节。

---

## Purpose | 目的

The tool contract exists to make supplier crawling usable as a higher-level tool.

Goals:

- return a stable JSON shape
- summarize multi-supplier outcomes without exposing every internal pipeline detail
- identify the best supplier hit directly
- provide an automation-friendly recommended action and exit code

---

## Command | 命令

```bash
PYTHONPATH=src python3 scripts/run_supplier_pipeline.py ethanol --format tool
```

Strict automation mode:

```bash
PYTHONPATH=src python3 scripts/run_supplier_pipeline.py ethanol --format tool --strict-exit
```

`--strict-exit` makes the CLI exit with `summary.suggested_exit_code`.

---

## Top-Level Shape | 顶层结构

```json
{
  "contract_version": "supplier_pipeline_tool_v1",
  "reagent": "ethanol",
  "requested_suppliers": ["sigma", "fisher", "tci", "acros", "alfa"],
  "summary": {},
  "best_hit": {},
  "supplier_results": []
}
```

---

## Summary Fields | 汇总字段

`summary` contains the automation-facing decision fields.

`summary` 里最重要的是给自动化系统直接决策用的字段。

- `overall_status`
  - `covered`: at least one usable hit and no unresolved supplier failures
  - `mixed`: at least one usable hit, but some suppliers are still unresolved
  - `blocked_only`: no hits, but all outcomes are policy-blocked
  - `blocked_mixed`: blocked outcomes plus unresolved misses/errors
  - `unresolved`: no hits and no blocked resolutions
  - `error`: at least one supplier produced an internal error
- `recommended_action`
  - `use_best_hit`
  - `use_blocked_suggestions`
  - `inspect_unresolved_suppliers`
  - `inspect_errors`
  - `inspect_empty_result`
- `suggested_exit_code`
  - `0`: successful resolved outcome
  - `2`: unresolved supplier work remains
  - `3`: internal/tooling error
  - `1`: empty or unexpected state
- `total_suppliers`
- `resolved_suppliers`
- `unresolved_suppliers`
- `hit_suppliers`
- `blocked_suppliers`
- `miss_suppliers`
- `error_suppliers`
- `complete_hits`
- `partial_hits`
- `sparse_hits`
- `replayable_hits`
- `resolution_rate`

---

## Best Hit | 最佳命中

`best_hit` is selected from `supplier_results` using this preference order:

1. higher completeness (`complete > partial > sparse`)
2. non-review product over review-required product
3. replayable hit over non-replayable hit
4. hit with product code over hit without product code
5. earlier supplier in the requested supplier list

`best_hit` should be treated as the default downstream supplier record unless your workflow has supplier-specific preferences.

---

## Per-Supplier Result | 单供应商结果

Each item in `supplier_results` has this stable shape:

```json
{
  "supplier": "sigma-aldrich",
  "status": "hit",
  "resolution": "covered",
  "pipeline_status": "parsed_complete",
  "discovery_status": "registry_hit",
  "fetch_source": "snapshot",
  "completeness": "complete",
  "review_required": false,
  "product_title": "Ethyl alcohol, Pure, 200 proof, ACS reagent, >=99.5%",
  "product_code": "459844",
  "product_url": "https://...",
  "snapshot_path": "data/cache/...",
  "replayable": true,
  "target_policy_classification": null,
  "target_policy_reason": null,
  "suggested_targets": []
}
```

Field meanings:

- `status`
  - `hit`
  - `blocked`
  - `miss`
  - `error`
- `resolution`
  - `covered`
  - `blocked`
  - `unresolved`
- `completeness`
  - `complete`
  - `partial`
  - `sparse`
  - `null` for non-hit results
- `review_required`
  - whether the matched product should be treated as review-required
- `replayable`
  - true when the record can be reconstructed from product URL + raw snapshot

Important:

- Upper layers should use `status`, `resolution`, `completeness`, and `review_required`.
- Upper layers should not make routing decisions from raw `pipeline_status` unless they are explicitly debugging crawler internals.

---

## Blocked Targets | 被策略拦截的目标

Some targets are intentionally blocked rather than treated as ordinary misses.

Examples:

- `diazomethane` -> `target_unavailable`
- `potassium trifluoroborate` -> `target_overbroad`

For these cases:

- `status = blocked`
- `resolution = blocked`
- `suggested_targets` contains narrower or safer alternatives

This is a resolved outcome, not a crawler failure.

---

## Example Artifact | 示例产物

A real generated example is published at:

- [supplier_pipeline_tool_example_ethanol.json](/Users/nagato/workspace/ChemConsensus/results/supplier_pipeline_tool_example_ethanol.json)

This file is generated from the current repository state and demonstrates:

- multi-supplier `hit/miss` mix
- `best_hit`
- replayable snapshot-backed hits
- review-required supplier records

---

## Guidance For Agents | 给 Agent 的使用建议

Recommended usage pattern:

1. call the tool contract
2. if `summary.recommended_action = use_best_hit`, consume `best_hit`
3. if `summary.recommended_action = use_blocked_suggestions`, surface `suggested_targets`
4. if `summary.recommended_action = inspect_unresolved_suppliers`, inspect only unresolved suppliers
5. only fall back to raw pipeline internals when debugging

推荐做法：

1. 先调用 tool contract
2. 如果 `recommended_action = use_best_hit`，直接消费 `best_hit`
3. 如果是 `use_blocked_suggestions`，转而提示更具体或更安全的替代目标
4. 如果是 `inspect_unresolved_suppliers`，只继续追未解决的 supplier
5. 只有在调试 crawler 本身时才看底层 `pipeline_status`
