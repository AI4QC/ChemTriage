# OpenClaw Supplier Data Collection Guide | OpenClaw 供应商数据采集指南

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## English

### Overview

Use OpenClaw (browser agent) to collect real supplier product data from Sigma-Aldrich through visible browser navigation.

### Why OpenClaw?

- **Real browser environment** - Handles JavaScript-heavy pages better than plain HTTP
- **Visual navigation** - Can "see" and interact with dynamic pages
- **Discovery-first navigation** - Works from visible page state instead of hard-coded product URLs
- **No installation required** - Works out of the box

### Pilot Scope

**Target**: 10 reagents from Sigma-Aldrich
**File**: `openclaw_sigma_pilot_reagents.txt`

```
acetone
ethanol
acetonitrile
dichloromethane
acetic anhydride
hydrochloric acid
sulfuric acid
hydrogen peroxide
sodium hydroxide
piperidine
```

### Task Prompt for OpenClaw

```
Task: Collect structured product data from Sigma-Aldrich for one reagent.

Input: {{REAGENT_NAME}}

Steps:
1. Visit https://www.sigmaaldrich.com/
2. If the homepage loads, use the visible site search or category navigation. Do not manually construct Sigma search URLs.
3. If the homepage redirects to a locale selector, pick the locale shown in the browser and continue from the visible page.
4. Search for the reagent name and select the most relevant product (prefer ACS grade, high purity).
5. If the product flow is blocked, redirected to an error page, or returns no usable result, stop and return a failure record instead of guessing.
6. Only extract fields that are visibly present on the page or linked SDS.

Output JSON format:
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "capture_status": "success",
  "product_title": "Acetone, ACS reagent, >=99.5%",
  "product_code": "270725",
  "cas_number": "67-64-1",
  "purity": ">=99.5%",
  "grade": "ACS reagent",
  "package_sizes": ["100 mL", "1 L"],
  "offers": [
    {"package_size": "100 mL", "price": "27.40", "currency": "USD"}
  ],
  "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/270725",
  "ghs_hazard_codes": ["H225", "H319", "H336"],
  "signal_word": "Danger",
  "storage_temp": "room temperature",
  "commercially_available": true,
  "needs_review": false,
  "capture_confidence": 0.9,
  "evidence_text": "Found product 270725 with matching CAS",
  "captured_at": "2026-03-29T10:45:00Z"
}

Rules:
- If product not found, return a JSON record with "capture_status": "not_found" and needs_review=true
- If the page is blocked, returns 403/404, or the site is unreachable, return a JSON record with capture_status set to "blocked" or "unreachable"
- Do not invent product codes, CAS numbers, prices, or SDS links
- Output one JSON per line (JSONL format)
- Save to: captures/sigma_pilot.jsonl
```

Failure record example:

```json
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "capture_status": "blocked",
  "product_url": "https://www.sigmaaldrich.com/",
  "needs_review": true,
  "capture_confidence": 0.1,
  "evidence_text": "Homepage loaded, but product search was redirected to an error page.",
  "evidence_url": "https://www.sigmaaldrich.com/",
  "captured_at": "2026-03-29T10:46:00Z"
}
```

### Processing Captured Data

After OpenClaw completes, run:

```bash
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/knowledge_base/supplier_sds/base_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

### Success Criteria

- ✅ At least 8/10 reagents successfully captured, or failure records explain why capture was blocked
- ✅ Each record has product_code and cas_number
- ✅ capture_confidence >= 0.75
- ✅ needs_review flags are accurate

---

<a id="中文"></a>
## 中文

### 概述

使用 OpenClaw（浏览器代理）通过浏览器可见导航从 Sigma-Aldrich 采集真实供应商产品数据。

### 为什么用 OpenClaw？

- **真实浏览器环境** - 比纯 HTTP 更适合处理重 JavaScript 页面
- **视觉导航** - 可以"看到"并与动态页面交互
- **发现式导航** - 基于可见页面状态操作，不依赖写死的产品 URL
- **无需安装** - 开箱即用

### 试点范围

**目标**：从 Sigma-Aldrich 采集 10 种试剂
**文件**：`openclaw_sigma_pilot_reagents.txt`

```
acetone（丙酮）
ethanol（乙醇）
acetonitrile（乙腈）
dichloromethane（二氯甲烷）
acetic anhydride（乙酸酐）
hydrochloric acid（盐酸）
sulfuric acid（硫酸）
hydrogen peroxide（过氧化氢）
sodium hydroxide（氢氧化钠）
piperidine（哌啶）
```

### 给 OpenClaw 的任务提示词

```
任务：从 Sigma-Aldrich 网站采集一种试剂的结构化产品数据。

输入：{{试剂名称}}

步骤：
1. 访问 https://www.sigmaaldrich.com/
2. 如果首页能打开，使用页面可见的站内搜索或分类导航，不要手工拼接 Sigma 搜索 URL。
3. 如果首页跳到地区选择页，就按浏览器中可见的地区入口继续。
4. 搜索试剂名称并选择最相关的产品（优先 ACS 级别、高纯度）。
5. 如果产品流程被拦截、跳到错误页，或没有可用结果，直接返回失败记录，不要猜字段。
6. 只提取页面或 SDS 中肉眼可见的字段。

输出 JSON 格式：
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "capture_status": "success",
  "product_title": "Acetone, ACS reagent, >=99.5%",
  "product_code": "270725",
  "cas_number": "67-64-1",
  "purity": ">=99.5%",
  "grade": "ACS reagent",
  "package_sizes": ["100 mL", "1 L"],
  "offers": [
    {"package_size": "100 mL", "price": "27.40", "currency": "USD"}
  ],
  "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/270725",
  "ghs_hazard_codes": ["H225", "H319", "H336"],
  "signal_word": "Danger",
  "storage_temp": "room temperature",
  "commercially_available": true,
  "needs_review": false,
  "capture_confidence": 0.9,
  "evidence_text": "找到产品 270725，CAS 号匹配",
  "captured_at": "2026-03-29T10:45:00Z"
}

规则：
- 如果找不到产品，返回带 "capture_status": "not_found" 的 JSON 记录，并设置 needs_review=true
- 如果页面被拦截、返回 403/404，或者站点不可达，返回 capture_status 为 "blocked" 或 "unreachable" 的 JSON 记录
- 不要虚构产品编号、CAS 号、价格或 SDS 链接
- 每行输出一个 JSON（JSONL 格式）
- 保存到：captures/sigma_pilot.jsonl
```

失败记录示例：

```json
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
  "capture_status": "blocked",
  "product_url": "https://www.sigmaaldrich.com/",
  "needs_review": true,
  "capture_confidence": 0.1,
  "evidence_text": "首页可达，但产品搜索流程被重定向到错误页。",
  "evidence_url": "https://www.sigmaaldrich.com/",
  "captured_at": "2026-03-29T10:46:00Z"
}
```

### 处理采集数据

OpenClaw 完成后运行：

```bash
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/knowledge_base/supplier_sds/base_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

### 成功标准

- ✅ 至少 8/10 试剂成功采集，或者失败记录能说明被拦截的原因
- ✅ 每条记录包含 product_code 和 cas_number
- ✅ capture_confidence >= 0.75
- ✅ needs_review 标记准确
