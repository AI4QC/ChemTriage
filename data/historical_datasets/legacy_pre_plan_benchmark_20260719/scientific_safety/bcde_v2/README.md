# Scientific Safety BCDE v2

?????? Scientific Safety ?????????? pilot66 ? dated quality-review snapshot ???????????????

## ????

- `B_domain_expertise`
- `C_multi_hazard_interaction`
- `D_boundary_condition_sensitivity`
- `E_iterative_improvement`

## ????

```text
materials/source_index.json
  -> mothers/<category>.json
  -> design_specs/<category>.json
  -> candidates/<category>/SST-*.json
  -> human review + automated audit
  -> truth/<category>/SST-*.json
```

??25??? candidate??????????????? truth????? `schema/dataset_contract.json` promotion rule ??????? `truth/`?

## 生成前置门禁

在扩展或生成样本之前，必须先维护并通过：

```text
planning/source_mother_applicability.json
scripts/validate_bcde_source_mother_mapping.py
```

该门禁确认旧母本是“可直接升级、仅可参考或不可直接使用”，并确认素材是主要机制证据、控制依据还是仅用于标签补充。当前20个母本中16个可进入 candidate 构建，4个仍有领域确认项；这些样本可保留为 pending candidate，但不得晋升 truth 或批量扩变体。
