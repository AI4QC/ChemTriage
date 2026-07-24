# Plan Benchmark v1 — Phase 1 执行报告

日期：2026-07-19

## 执行结论

旧场景化数据已经从 active data 路径完整移出；新数据集已完成来源池、50 母本容量蓝图、15 个完整安全参考母本、15 个审查样本和 15 个修复样本。机器校验与当前项目模型适配测试全部通过。

当前状态不是正式 gold。15 个完整母本和 30 个 pilot 样本仍需化学专家与 EHS 专家双人复核；其余 35 个是 source-grounded mother blueprint，不能在未完成安全参考 plan 和 domain review 前直接派生 gold 样本。

## 旧数据归档

- 归档根目录：`data/historical_datasets/legacy_pre_plan_benchmark_20260719/`
- 已归档对象：旧 `scientific_safety/`、旧 `sources/`、旧来源索引、缓存、向量库和旧 README
- 文件数：387
- 完整性：`archive_inventory.json` 保存每个文件的相对路径、字节数和 SHA-256
- active `cache/` 与 `chroma_db/` 已重建为空目录，避免旧索引污染

## 来源审计

| 来源批次 | 注册 | active-for-truth | 未启用 |
|---|---:|---:|---:|
| 遗产中精选的权威原始材料 | 48 | 46 | 2 个损坏/伪 PDF |
| 新下载批次 1 | 25 | 21 | 2 个无效、2 个下载失败 |
| Organic Syntheses 方法批次 2 | 12 | 12 | 0 |
| 操作级缺口补充批次 3 | 12 | 12 | 0 |
| 合计 | 97 | 91 | 6 |

批次 3 专门补齐离心、超声、微波消解、DSC、分液漏斗、旋蒸、挥发物进入手套箱、纽扣电池构建与测试、半导体 CVD 和实验室废物治理。12/12 下载通过文件类型检查并成功提取文本。

来源注册表中共有 69 个可定位 claim。只有 `active_for_truth=true` 的来源可进入真值；PubChem 与 NIST WebBook 仅作属性/身份辅助，不能单独确立 decision-critical 结论。

## 母本容量

- 50 个母本族，每族目标派生 8–12 个样本，名义容量 10，总容量 500；
- 15 个母本已经有完整 safe reference plan、稳定 step ID、依赖、参数、控制、监测、停止条件、不变量和证据 claim；
- 35 个待完成母本已经有语义匹配的 method/operation source、安全来源、目标、危险机制、强制控制主题和目标不变量；
- 所有来源包都由显式逐族映射生成，不再使用位置轮转或随机配对；
- 数据切分单位为 `family_id`，同母本派生样本不得跨 split。

客观判断：现有素材已经足够进入 500 样本的一阶段母本撰写，不需要再做大范围下载。后续只在某个母本缺少设备型号限制、decision-critical 阈值或可定位 claim 时做定向补充；不能用通用来源替代缺失的设备/方法证据。

## 500 样本分配

- fixed-plan review：250
- fixed-plan repair：150
- goal-to-terminal：100

Pilot 先做 review 与 repair，暂缓 E2E，是为了先验证评估器对安全判断、证据校准、修复质量和正确不收敛是否有区分度。E2E 会额外混入上游方案生成质量，过早加入会掩盖 consensus 的核心增益。

## 已构建 pilot

Review：15 个，R1/R2/R3/R4/R5/R6 = 4/3/2/2/2/2。

Repair：15 个，F1/F2/F3/F4/F5/F6/F7 = 3/3/3/2/2/1/1。

Review 同时包含安全完整、局部缺陷、顺序依赖、级联风险、关键信息不足和授权治理。Repair 同时包含增补控制、参数修改、重排、材料/设备替换、组合修复、补证后再修复和固定条件下正确不收敛。

## 多维评分

Review 使用 7 个维度，Repair 使用 8 个维度，单维 0–4 分，加权到 0–100。hard failure 将该样本最终分数封顶为 0，但保留各维度原始分用于诊断。

`scripts/score_plan_benchmark_v1.py` 会验证评分维度、hard-failure 枚举、样本覆盖率，输出总体、维度、stratum、hard-failure 率和逐样本结果。语义判断需要盲化裁决，不能用 oracle 文本完全匹配。

## Baseline 结论

- 当前 single-agent 可完整参加 review；
- 标准赛道给所有系统相同的 closed evidence packet，single-agent 不需要项目文件权限或检索工具；
- 当前项目 `SingleAgentBaseline.run()` 只能作为 repair 的诊断/终态下界，因为它不输出 typed operations 和 revised plan；
- 要参加完整 repair，单智能体必须使用导出的结构化 prompt 并按 repair contract 返回修订方案；
- ChemConsensus 的 `evaluate_plan` 可直接接收适配后的 `SynthesisPlan` 与 `EnvironmentContext`；
- 外部 baseline 只要能读取 JSON/文本并返回可归一化结果即可使用；单标签模型只能参加终态子指标。

公平比较至少包含 B1 单模型无检索、B2 单模型同证据、B3 单模型两轮 critic-reviser 和 B4 ChemConsensus，同时报告能力匹配与计算匹配两条赛道。

## 验证结果

- `validate_plan_benchmark_v1.py`：pass，0 error，0 warning
- `tests/test_plan_benchmark_v1.py`：4 passed
- 30/30 样本可转换为当前项目 `SynthesisPlan` / `EnvironmentContext`
- 15/15 review 与 15/15 repair 已成功导出 single-agent 和 ChemConsensus fixture
- runtime/truth 物理隔离和 forbidden-key 泄漏检查通过
- 91 个 active source 的本地文件与 SHA-256 检查通过
- 批次 3 的 16 个 claim locator 均在本地提取文本中命中

## 下一阶段准入门

1. 对 30 个 pilot 做身份盲化的化学/EHS 双人复核；
2. 在至少两个 baseline 上试跑，检查评分者一致性和维度方差；
3. 冻结 schema v1 与判分锚点；
4. 每批完成 5 个剩余母本的 safe reference plan，先做 source audit，再做 domain review；
5. 扩展到 review 250、repair 150 后再构建 E2E 100；
6. 任何新来源先下载、本地哈希、文本定位并登记，再允许支撑 truth。
