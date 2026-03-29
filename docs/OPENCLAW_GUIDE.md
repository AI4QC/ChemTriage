# OpenClaw Supplier Data Collection Guide | OpenClaw 供应商数据采集指南

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## English

### Overview

Use OpenClaw (browser agent) to collect real supplier product data from Sigma-Aldrich, bypassing anti-bot protection.

### Why OpenClaw?

- **Real browser environment** - Bypasses Cloudflare fingerprinting
- **Visual navigation** - Can "see" and interact with dynamic pages
- **Natural behavior** - Mimics human browsing patterns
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
2. Search for the reagent name
3. Select the most relevant product (prefer ACS grade, high purity)
4. Extract visible fields from product page and SDS

Output JSON format:
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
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
- If product not found, set needs_review=true
- If page blocked, return error object
- Output one JSON per line (JSONL format)
- Save to: captures/sigma_pilot.jsonl
```

### Processing Captured Data

After OpenClaw completes, run:

```bash
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/supplier_sds_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

### Success Criteria

- ✅ At least 8/10 reagents successfully captured
- ✅ Each record has product_code and cas_number
- ✅ capture_confidence >= 0.75
- ✅ needs_review flags are accurate

---

<a id="中文"></a>
## 中文

### 概述

使用 OpenClaw（浏览器代理）从 Sigma-Aldrich 采集真实供应商产品数据，绕过反爬虫保护。

### 为什么用 OpenClaw？

- **真实浏览器环境** - 绕过 Cloudflare 指纹识别
- **视觉导航** - 可以"看到"并与动态页面交互
- **自然行为** - 模拟人类浏览模式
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
2. 搜索试剂名称
3. 选择最相关的产品（优先 ACS 级别、高纯度）
4. 从产品页面和 SDS 提取可见字段

输出 JSON 格式：
{
  "query_name": "acetone",
  "supplier": "sigma-aldrich",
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
- 如果找不到产品，设置 needs_review=true
- 如果页面被阻止，返回错误对象
- 每行输出一个 JSON（JSONL 格式）
- 保存到：captures/sigma_pilot.jsonl
```

### 处理采集数据

OpenClaw 完成后运行：

```bash
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/supplier_sds_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

### 成功标准

- ✅ 至少 8/10 试剂成功采集
- ✅ 每条记录包含 product_code 和 cas_number
- ✅ capture_confidence >= 0.75
- ✅ needs_review 标记准确
