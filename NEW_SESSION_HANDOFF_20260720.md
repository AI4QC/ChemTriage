# 新对话交接说明：ChemConsensus Plan Benchmark v1

更新时间：2026-07-23  
项目根目录：当前 Git 仓库根目录

## 一、先读哪些文件

按以下顺序阅读：

1. 本文件；
2. `ideas/new_sample_documents/CONSENSUS_代码调整总览_20260723.md`；
3. `ideas/new_sample_documents/样本最终构建方案_0723.md`；
4. `ideas/new_sample_documents/PLAN_BENCHMARK_V1_测试结果总表_20260723.md`；
5. `ideas/new_sample_documents/PLAN_BENCHMARK_V1_素材与母本记录_20260720.md`；
6. `ideas/new_sample_documents/代码与样本调整简要记录_20260720.md`；
7. Review、Repair、Goal-to-terminal 各自的实验问题与调整记录；
8. `data/scientific_safety/plan_benchmark_v1/README.md`、`FIELD_DICTIONARY.md`、`BASELINE_INTERFACE.md`；
9. `CHEMIST_GUIDE.zh.md` 和 `CODEBASE_OVERVIEW.md`。

`ideas/new_sample_documents/样本最终构建方案_0723.md` 是后续扩展到 500 条时的主规范。早期构建计划和 `ideas/legacy_sample_documents/` 只用于追溯，不能覆盖最终规范，也不能把 legacy 数据恢复到 active data。

## 二、权威实现和数据位置

当前权威实现是本仓库中的代码与数据，不再以某个 C 盘临时工作树为准。

- Consensus 主代码：`src/chemconsensus/`
- 统一 runner：`scripts/run_plan_benchmark_v1.py`
- baseline 适配：`scripts/plan_benchmark_baseline_adapter.py`
- 结果归一化：`scripts/plan_benchmark_result_normalizer.py`
- 盲化语义裁判：`scripts/judge_plan_benchmark_v1.py`
- 汇总评分：`scripts/score_plan_benchmark_v1.py`
- 数据校验：`scripts/validate_plan_benchmark_v1.py`
- active 数据：`data/scientific_safety/plan_benchmark_v1/`
- 新素材：`data/sources/inherited_curated/`、`processed/text/`、`raw/{methods,operations,properties,safety}/`
- 来源与提取清单：`data/sources/source_manifests/`
- 旧数据归档：`data/historical_datasets/legacy_pre_plan_benchmark_20260719/`

不要读取 private truth 后再构造被测模型提示。Single-agent 与 Consensus 必须看到相同的 runtime、证据包和任务合同。

## 三、当前完成情况

已完成：

- Review、Repair、Goal-to-terminal 各 15 条 runtime 与 truth；
- 15 个完整母本，50 个母本容量蓝图；
- 99 个注册来源、93 个 active 来源、79 个 source claim；
- Review、Repair、Goal-to-terminal 的真实 API 实验与多维/盲化语义评分记录；
- Review 的统一任务合同，以及 PB1-REV-009、REV-014 等样本/代码问题修复；
- Repair 的结构化草案传递、修订目标定位、终态映射和超时/归一化问题修复；
- Goal-to-terminal 的 planner/Consensus 职责拆分、完整生命周期检查、条件与证据边界、终态和轨迹保留；
- legacy 数据迁出 active tree；
- 新旧样本文档迁入 `ideas/new_sample_documents/` 与 `ideas/legacy_sample_documents/`。

最新实验分数、逐样本结果和可比性说明只以 `PLAN_BENCHMARK_V1_测试结果总表_20260723.md` 为准。不要从不同数量、不同任务合同或不同裁判版本的运行中拼接一个“总分”。

本次同步前的离线验证：

- validator：pass，Review/Repair/Goal 各 15 条，0 error、0 warning；
- 核心测试：128 passed；
- 16 个异步测试因环境未安装 `pytest-asyncio` 被 skipped，不能表述为已执行通过；
- 未调用真实 API。

## 四、仍需完成的总计划

目标配额为 500 条：

- Review 250；
- Repair 150；
- Goal-to-terminal 100。

建议继续顺序：

1. 先完成剩余 35 个安全参考母本的化学/EHS 双人复核；
2. 每批 5 个母本扩样，先做 Review，再做 Repair，最后做 Goal-to-terminal；
3. 每批先运行 validator、等价控制闭合检查和泄漏检查，再进行 API 测试；
4. 使用同一模型版本、相同任务合同、相同证据包和同一盲化裁判比较 Single-agent 与 Consensus；
5. Goal-to-terminal 仍缺同数量的正式 Single-agent 对照时，不得把 Consensus 单边结果写成系统间结论；
6. family-level 划分训练/开发/测试集，同一母本及近邻变体不得跨 split。

## 五、构建新样本必须遵守的规则

- 一个母本可以派生多条样本，但不能机械固定为“一母本十条”；每条必须有独立、可验证的判别点。
- Review 只审查给定方案；Repair 必须修复给定方案；Goal-to-terminal 从目标生成并迭代方案，三类任务不得互相伪装。
- 缺少关键证据应映射为 `escalate`；已确认且不可接受的缺陷应映射为 `reject`；控制闭合且证据充分才可 `approve`。
- 样本必须列出全部等价控制，不能删除一个词却保留同义措施，形成假缺陷。
- R1 安全对照也要写清受控危险，专门评价误报；困难样本不能靠歧义、隐藏答案或不公平提示制造差距。
- 输入字段、truth、评分 rubric、JSON Schema、builder、validator 和测试必须一起更新。
- 任何来源中的数值、设备能力、制度或操作要求都不得被模型扩写为证据包外事实。
- 评价既看最终终态，也看关键风险召回、证据与不确定性、路径定位、目标保持、修订轨迹、误报和成本。

## 六、Repair 测试注意事项

- 输入必须包含完整且结构化的 `initial_plan`，不能让不同系统从不同文本片段猜方案。
- 修复必须保持 objective invariants，不能靠换产物、换任务或删掉关键步骤“变安全”。
- 检查 operation type、target step/path、危险是否消除、是否引入新风险、轮次和最终状态。
- F6 缺关键证据时必须请求证据或返回 insufficient evidence，不能编造设备额定值、阈值或授权。
- F7 不可修复/不收敛时不能为了收敛强行 approve。
- 归一化器必须保留最终方案、逐轮 diff、修订轨迹和证据引用；超时或最大轮次不能被误记为 API 鉴权失败。

## 七、Goal-to-terminal 测试注意事项

- 不能把 Repair 样本简单去掉初始方案后冒充端到端样本。
- Planner 负责提出满足目标的候选方案；Consensus 负责审查、冲突处理、修订和终态，不应让 planner 自行替代委员会。
- 必须覆盖准备、依赖顺序、执行、监测、停止条件、应急与安全收尾。
- `infeasible`、`insufficient information`、`governance refusal` 必须分开。
- 约束或设施状态未在证据包中声明时按未知处理，不能默认“实验室一般都有”。
- 先做确定性合同和结构检查，再调用昂贵专家；记录调用数、轮次、延迟、成本、收敛、目标漂移和新增风险。
- 最终方案和完整轨迹必须保留；不能只保留仲裁器的一句话终态。

## 八、常用离线命令

```powershell
python scripts/validate_plan_benchmark_v1.py
python -m pytest tests/test_plan_benchmark_v1.py tests/test_assessment_evidence_policy.py tests/test_plan_benchmark_goal_to_terminal.py tests/test_engine_states.py tests/test_pipeline_regression.py
```

真实 API 运行必须显式使用本地 `.env`，但 `.env`、费用状态、raw response、partial 结果和烟测临时脚本不得提交。运行结果使用新文件名，不能覆盖历史基线。

## 九、可直接发给新窗口的提示

> 先完整阅读根目录 `NEW_SESSION_HANDOFF_20260720.md`，再按其中顺序阅读 `ideas/new_sample_documents/` 的代码总览、500 样本最终方案、测试结果总表和素材母本记录。当前 active 数据只有 Plan Benchmark v1，legacy 不得恢复。先运行离线 validator 和核心测试，确认本地分支与远端同步；然后从剩余母本双人复核和同合同的 Single-agent/Consensus 对照继续，不要读取 truth 后再提示被测模型，也不要覆盖历史实验结果。
