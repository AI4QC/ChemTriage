# BCDE v2 构建与扩样指南

## 唯一正式工作目录

```text
data/scientific_safety/bcde_v2/
```

旧 `truth_500` 和 `bcde_quality_review_20260711` 仅用于历史结果复现，不再接收新样本。

## 数据链路

```text
现有 source 文件
  -> materials/source_index.json
  -> mothers/<category>.json
  -> design_specs/<category>.json
  -> candidates/<category>/SST-*.json
  -> automated audit + human review
  -> truth/<category>/SST-*.json
```

## 四类固定定义

- B：专业领域深度和 Router/专家知识覆盖。
- C：多个独立危险源跨专家并行识别。
- D：同一 mother 的成对阈值样本，只改变一个运行时变量。
- E：初始缺陷、明确 revision contract、重新审查后的收敛或正确不收敛。

## 扩样顺序

0. 先在 `planning/source_mother_applicability.json` 确认该类别可使用的素材类型、母本来源和禁止直接复用项，并运行 `python scripts/validate_bcde_source_mother_mapping.py`。映射未登记或不合格时禁止生成 candidate。
1. 在 `materials/source_index.json` 登记已有素材，不复制大型 PDF/HTML。
2. 在对应 `mothers/*.json` 新建或扩展机制母本。
3. 在 `design_specs/*.json` 增加 controlled sample design。
4. 运行：

```powershell
python scripts/generate_bcde_v2.py --validate
```

5. 在 `audit/human_review_status.json` 完成领域专家审核记录。
6. 只有审核通过、来源支持边界确认、validation level 达到 V1+ 后，才能进入 `truth/`。

## 常用命令

```powershell
# 生成全部四类 candidate
python scripts/generate_bcde_samples.py

# 只验证
python scripts/generate_bcde_samples.py --validate-only

# 直接验证 canonical v2
python scripts/validate_bcde_v2.py

# 复现旧 dated review（兼容用途）
python scripts/generate_bcde_samples.py --legacy-review
```

## 禁止事项

- 不要把新样本写入 `truth_500`。
- 不要直接从 source 跳到 candidate，必须有 mother 和 design spec。
- 不要把 pending/V0 candidate 直接复制到 truth。
- 不要在 instruction 或 environment 中泄漏 expected decision、ground truth 或 threshold relation。
- 不要在 D pair 中同时改变多个运行时变量。


