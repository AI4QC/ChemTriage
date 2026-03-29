# OpenClaw Sigma-Aldrich 数据采集任务

## 任务目标
从 Sigma-Aldrich 采集 10 种试剂的真实产品数据

## 输入文件
试剂列表：`docs/openclaw_sigma_pilot_reagents.txt`

## 执行步骤

### 1. 给 OpenClaw 的 Prompt

```
你是一个浏览器自动化助手。任务：从 Sigma-Aldrich 网站采集化学试剂产品数据。

对于每个试剂，执行以下步骤：

1. 访问 https://www.sigmaaldrich.com/
2. 在搜索框输入试剂名称
3. 点击最相关的产品（优先选择高纯度、ACS 级别）
4. 提取以下信息：
   - 产品编号（Product Number）
   - CAS 号
   - 纯度/等级（如 "ACS reagent, >=99.5%"）
   - 包装规格和价格
   - GHS 危险代码（H 开头的代码）
   - 信号词（Danger/Warning）
   - 储存温度
   - SDS 链接

5. 按照以下 JSON 格式输出：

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
  "unit_price": "27.40",
  "currency": "USD",
  "product_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "sds_url": "https://www.sigmaaldrich.com/US/en/sds/sial/270725",
  "ghs_hazard_codes": ["H225", "H319", "H336"],
  "signal_word": "Danger",
  "storage_temp": "room temperature",
  "commercially_available": true,
  "needs_review": false,
  "capture_confidence": 0.9,
  "evidence_text": "Found product 270725 with matching CAS",
  "evidence_url": "https://www.sigmaaldrich.com/US/en/product/sial/270725",
  "captured_at": "2026-03-29T10:45:00Z"
}

重要规则：
- 如果找不到产品，设置 needs_review=true
- 如果页面被阻止，返回错误对象
- 每个试剂输出一行 JSON（JSONL 格式）
- 保存到文件：captures/sigma_pilot.jsonl
```

### 2. 试剂列表（按顺序处理）

1. acetone
2. ethanol
3. acetonitrile
4. dichloromethane
5. acetic anhydride
6. hydrochloric acid
7. sulfuric acid
8. hydrogen peroxide
9. sodium hydroxide
10. piperidine

### 3. 预期输出

文件：`captures/sigma_pilot.jsonl`
格式：每行一个 JSON 对象

### 4. 处理采集结果

采集完成后运行：

```bash
mkdir -p data/supplier_sds_openclaw
uv run python scripts/process_openclaw_capture.py \
  --input captures/sigma_pilot.jsonl \
  --output-dir data/supplier_sds_openclaw \
  --error-report captures/sigma_pilot_errors.json \
  --ingest
```

## 成功标准

- 至少 8/10 试剂成功采集
- 每条记录包含产品编号和 CAS 号
- capture_confidence >= 0.75
- needs_review 标记准确

## 注意事项

- 使用真实浏览器，不要无头模式
- 每个请求间隔 2-3 秒
- 如遇验证码，手动完成后继续
- 记录所有错误到 evidence_text
