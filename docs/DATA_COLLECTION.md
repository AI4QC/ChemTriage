# Data Collection Strategy | 数据采集策略

[English](#english) | [中文](#中文)

---

<a id="english"></a>
## English

### Overview

ChemConsensus requires three data pillars:
1. **Theory**: PubChem + computational chemistry
2. **Practical chemicals**: Commercial supplier product data
3. **Lab operations**: SOPs + government guidelines + instrument specs

This document focuses on **Pillar 2: Commercial Supplier Data**.

### Why Supplier Data Matters

PubChem covers all literature-reported molecules, but many are:
- Not commercially available
- Too expensive for routine use
- Unavailable in required purity/grade

**Real labs use what suppliers sell.** Our system needs to know:
- Product codes and catalog numbers
- Package sizes and pricing
- Actual availability and lead times
- Storage conditions and handling requirements

### Target Suppliers

**Priority 1 (Pilot)**:
- Sigma-Aldrich (Merck)

**Priority 2 (Expansion)**:
- TCI (Tokyo Chemical Industry)
- Alfa Aesar (Thermo Fisher)
- Fisher Scientific
- Acros Organics

### Data Collection Methods

#### Method 1: OpenClaw Browser Agent ✅ Recommended

**Status**: Implemented
**Success rate**: TBD (pilot in progress)

Use real browser automation to bypass anti-bot protection.

See: [OPENCLAW_GUIDE.md](OPENCLAW_GUIDE.md)

#### Method 2: Playwright/Selenium ❌ Blocked

**Status**: Failed
**Issue**: Cloudflare HTTP/2 fingerprinting

Sigma-Aldrich blocks headless browsers at protocol level.

#### Method 3: Direct HTTP Requests ❌ Blocked

**Status**: Failed
**Issue**: Cloudflare challenge pages

All httpx/requests attempts return 403 or challenge pages.


#### Method 4: API Access 🔄 Exploring

**Status**: Not attempted
**Potential**: High for academic use

Contact suppliers for API access or data partnership.

### Current Data Status

**Coverage**: 176 reagents
- Source: PubChem (fallback)
- Missing: Real product codes, pricing, availability

**Pilot Goal**: 10 reagents via OpenClaw
- Target: Sigma-Aldrich
- Expected: Product codes, prices, GHS data

---

<a id="中文"></a>
## 中文

### 概述

ChemConsensus 需要三大数据支柱：
1. **理论层**：PubChem + 计算化学
2. **实用化学品层**：商业供应商产品数据
3. **实验室操作层**：SOP + 政府指南 + 仪器规格

本文档聚焦于**支柱 2：商业供应商数据**。

### 为什么供应商数据重要

PubChem 覆盖所有文献报道的分子，但很多：
- 不可商业购买
- 价格过高无法常规使用
- 无法获得所需纯度/等级

**真实实验室使用供应商销售的产品。** 我们的系统需要知道：
- 产品编号和目录号
- 包装规格和价格
- 实际可用性和交货时间
- 储存条件和处理要求

### 目标供应商

**优先级 1（试点）**：
- Sigma-Aldrich（默克）

**优先级 2（扩展）**：
- TCI（东京化成工业）
- Alfa Aesar（赛默飞世尔）
- Fisher Scientific
- Acros Organics

### 数据采集方法

#### 方法 1：OpenClaw 浏览器代理 ✅ 推荐

**状态**：已实施
**成功率**：待定（试点进行中）

使用真实浏览器自动化绕过反爬虫保护。

参见：[OPENCLAW_GUIDE.md](OPENCLAW_GUIDE.md)

#### 方法 2：Playwright/Selenium ❌ 被封锁

**状态**：失败
**问题**：Cloudflare HTTP/2 指纹识别

Sigma-Aldrich 在协议层面封锁无头浏览器。

#### 方法 3：直接 HTTP 请求 ❌ 被封锁

**状态**：失败
**问题**：Cloudflare 验证页面

所有 httpx/requests 尝试返回 403 或验证页面。

#### 方法 4：API 访问 🔄 探索中

**状态**：未尝试
**潜力**：学术用途可能性高

联系供应商申请 API 访问或数据合作。

### 当前数据状态

**覆盖率**：176 种试剂
- 来源：PubChem（后备）
- 缺失：真实产品编号、价格、可用性

**试点目标**：通过 OpenClaw 采集 10 种试剂
- 目标：Sigma-Aldrich
- 预期：产品编号、价格、GHS 数据
