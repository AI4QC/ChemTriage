# Legacy: Supplier Product-Data Pipeline | 历史遗留：供应商产品数据管道

> ⚠️ **Legacy / 历史遗留.** This sub-project is **superseded** by the current
> **Plan Benchmark V1** data approach, which builds a vetted **source registry**
> (`data/scientific_safety/plan_benchmark_v1/materials/source_registry.json`)
> from method / safety / property sources rather than scraping commercial
> product pages. This document is kept for reference only; the supplier-scraping
> effort is **not** part of the active execution plan.
>
> ⚠️ **历史遗留。** 该子项目已被当前的 **Plan Benchmark V1** 数据方案取代——
> 后者用方法/安全/性质来源的**来源注册表**而非爬取商业产品页。本文仅作参考；
> 供应商爬取工作**不属于**当前执行计划。

---

## 1. What This Was | 原目标

ChemConsensus originally planned a third data pillar — **commercial supplier
product data** (product codes, pricing, availability) — on top of PubChem
(theory) and SOP/government docs (lab ops). The intent was to know what real
labs can actually buy.

初衷：在 PubChem（理论层）与 SOP/政府指南（实验操作层）之外，补充**商业供应商产品数据**
（产品编号、价格、可用性）第三支柱，以反映真实实验室可采购的试剂。

**Status / 状态:** Largely blocked. Sigma-Aldrich blocks headless browsers and
direct HTTP at the protocol level (Cloudflare). A 176-reagent fallback corpus
was built from PubChem, but real product/pricing data was never reliably
acquired.

状态：基本受阻。Sigma-Aldrich 在协议层封锁无头浏览器与直连 HTTP（Cloudflare）。
基于 PubChem 建了 176 试剂后备语料，但真实产品/价格数据始终未能可靠获取。

---

## 2. Methods Attempted | 尝试过的方法

| Method | Status | Note |
|--------|--------|------|
| OpenClaw browser agent | ⚠ Pilot | Visible-navigation capture; pilot target = 10 Sigma reagents |
| Playwright / Selenium | ❌ Blocked | Cloudflare HTTP/2 fingerprinting |
| Direct HTTP (httpx/requests) | ❌ Blocked | 403 / challenge pages |
| API access | 🔄 Exploring | Contact suppliers for data partnership |
| LLM-assisted parsing | ⚠ Experimental | Rule-based parser stays the default path; LLM only for sparse pages |
| Dynamic crawler plugins (`.md` DSL → runtime adapter) | 🔄 Design | Drop a Markdown skill into `plugins/crawlers/`; SLM extracts JSON with anti-hallucination check |

---

## 3. Pipeline & Tool Contract (reference) | 管道与工具契约（参考）

Pipeline shape: `discover → fetch → parse → score → normalize`, driven by
`SupplierSearchAdapter` dataclasses in `src/chemconsensus/tools/supplier_adapters.py`
and orchestrated by `supplier_pipeline.py`.

命令 / Command:
```bash
PYTHONPATH=src python3 scripts/run_supplier_pipeline.py <reagent> --format tool [--strict-exit]
```

Stable tool contract `supplier_pipeline_tool_v1` returns:
- `summary`: `overall_status` (`covered|mixed|blocked_only|blocked_mixed|unresolved|error`),
  `recommended_action`, `suggested_exit_code`, resolution counts.
- `best_hit`: selected by completeness → non-review → replayable → product code → supplier order.
- `supplier_results[]`: per-supplier `status` (`hit|blocked|miss|error`),
  `resolution`, `completeness` (`complete|partial|sparse`), `review_required`, `replayable`.

Upper layers should consume `status / resolution / completeness / review_required`
and **not** route on raw `pipeline_status` except when debugging the crawler.

**Adding an adapter** (legacy guide): declare a `SupplierSearchAdapter`,
implement `fetch_*` / `parse_*` in a new adapter module, register dispatchers in
`supplier_pipeline.py`, create `data/knowledge_base/supplier_sds/base_<name>/`,
then smoke-test (`run_supplier_pipeline.py --supplier <x> --format tool`) and
audit (`audit_supplier_field_coverage.py`).

**Blocked targets** (resolved, not failures): `diazomethane` →
target_unavailable (suppliers expose generators/surrogates);
`potassium trifluoroborate` → target_overbroad (catalogs list substituted
organotrifluoroborates).

---

## 4. Health Snapshot (as of last run) | 健康快照

- Resolved targets: 176/176 · Name-hint fallback ready: 176/176
- Live smoke: 16/16 passed · Replayable suppliers: 5/5
- Suppliers: acros, alfa, fisher, sigma, tci (all green in last smoke)
- OpenClaw pilot reagents: acetone, ethanol, acetonitrile, dichloromethane,
  acetic anhydride, hydrochloric acid, sulfuric acid, hydrogen peroxide,
  sodium hydroxide, piperidine

---

## 5. Database Improvement Report (2026-03-29, summary) | 数据库改进报告（摘要）

A one-off enrichment pass against the 176-reagent corpus. Kept here because it
documents the same legacy data layer.

- **LD50 coverage**: 81/176 (46%) → 95/176 (54%) via `enrich_sds_data.py --enrich-ld50`.
- **Exposure limits (OSHA PEL)**: 37/176 (21%) → 63/176 (36%) via `enrich_sds_data.py --enrich-osha`.
- **CSB accident cases**: 30/30 structured (`enrich_accidents.py`) with chemical linkage, root-cause taxonomy (7 categories), 3-tier barrier analysis.
- **Commercial supplier data**: still the primary gap — Sigma/TCI/Alfa blocked by anti-scraping. Recommendation: hybrid PubChem + manual/crowdsourced product data.
- Scripts: `enrich_sds_data.py` ✅, `enrich_accidents.py` ✅, `fetch_nist_thermo.py` ⏳, `scrape_tci_alfa.py` ❌, `parse_echa_cl.py` ⏳ (manual ECHA download), `scrape_chemidplus.py` ❌.

---

## 6. Decision: Not in Active Plan | 结论：不在当前计划内

The current execution plan (Plan Benchmark V1) does **not** depend on supplier
product pages. Reagent safety context now comes from the curated source
registry (method sources, safety guides, property references). If real
commercial data is later needed, resume from §3–§4 rather than rebuilding from
scratch.

当前执行计划（Plan Benchmark V1）**不依赖**供应商产品页。试剂安全上下文现来自策展的
来源注册表（方法来源、安全指南、性质参考）。若日后确实需要真实商业数据，从 §3–§4 续接，
而非从头重建。
