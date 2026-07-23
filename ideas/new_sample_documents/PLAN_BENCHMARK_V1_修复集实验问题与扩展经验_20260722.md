# Plan Benchmark v1 修复集实验问题、解决方式与扩展经验

日期：2026-07-22  
范围：`fixed_plan_repair` pilot 15 的 Consensus 真实 API 调试与化学审查。

## 一、记录口径

- 最终保留 14 条有效 Consensus 结果；用户决定不再重跑 `PB1-FIX-015`，所以它是“未完成”，不是模型答错。
- 14 条结果来自迭代调试过程中的不同代码时点，不是同一锁定版本的一次性正式跑批，只能作为探索性基线。
- 修复集尚未运行 single-agent，也尚未用盲化裁判评分，因此当前不能做修复集的 single-agent/Consensus 公平比较，也没有正式语义总分。
- 实际测试和最新代码位于：`.`。
- 本文和14条规范化结果已保存到 D 盘项目；D 盘源码与上述 C 盘工作副本的关键文件哈希不同，继续开发前必须先审查并同步/合并代码，不能只看本文就假定 D 盘代码已包含全部修复。

## 二、样本设计中暴露的问题

| 问题 | 实验表现 | 根因 | 解决方式 | 扩展样本时的硬约束 |
|---|---|---|---|---|
| 资源状态含糊 | `FIX-012/014/015` 中缺失资源一度被误判为不可修复或未知证据 | 缺字段、`false`、`unknown` 和 immutable 混用 | 明确区分“已知不可用但可采购/配置”“未知需取证”“不可变约束” | 所有决策关键 facility/equipment 字段必须显式使用三态语义；不得用缺字段代替 `false` |
| 安全母本本身不完整 | `FIX-013` 出现与目标 mutation 无关的监测、停止条件和自动化要求 | safe reference 没有完整编码必要控制 | 补齐母本的监测、停止条件和真实执行控制；可选自动化不得升级成硬要求 | 母本入库前必须通过“零 decision-critical 缺陷”审计；一个非 composite 样本只允许一个目标缺陷 |
| mutation 语义不彻底 | `FIX-013` 的通用 workup/quench 措辞一度仍可被理解为包含安全淬灭，导致直接 approve | 只删字段，没有确认所有同义表达和等价控制都被删除 | mutation 后做语义删除审计，确保动作、controls、global controls、context 中无残余等价控制 | mutation manifest 必须列出所有实际改动路径，并检查同义词、前置步骤和全局控制 |
| “验证计划”被当成“执行操作” | `FIX-013` 的 S1 “verify quench sequence”被速率规则误认为实际 quench | 规则只按关键词匹配，没有区分 verify 与 execute | 执行规则排除 verify/inspect/check/review 等前缀，只在实际执行步骤上要求速率控制 | 样本必须分别标注 verification step 与 execution step；truth 的控制应落到真实执行步骤 |
| 复合修复没有拆清义务 | `FIX-015` 更换了额定容器和 fill limit，却漏掉制造商关闭程序，仍被第二轮批准 | “额定容器”“装料上限”“关闭程序”“物理屏障”被聚合成一个宽泛问题 | 将强制义务拆成可独立验证的规则，并逐项检查最终计划 | F5 composite 每个子缺陷都要有独立 acceptance criterion、claim、target path 和最终状态检查 |
| 顺序安全只看关键词 | `FIX-011` 先后出现“启动后再调平”“只称量配平但未对称装载”等部分修复 | `balance`、`start` 同时出现不等于顺序正确；质量配平也不等于转子对称装载 | 校验首次旋转之前必须同时完成质量配平和对称/对置装载 | 顺序样本必须用事件序列验收，不能用关键词集合验收；检查词在动作中的相对位置 |
| 真值路径过窄或表示不一致 | `add` 覆盖已有 `false` 字段、父对象替换与子字段替换、插入步骤后路径漂移 | JSON Patch 语义、评分表示和数组索引混在一起 | 已有 context 标量的 `add` 规范为 `replace`；步骤定位使用稳定 `step_id`；评分允许语义等价的父/子路径覆盖 | truth 同时记录 required semantics 与可接受路径集合；不要只用一个绝对数组下标代表语义目标 |
| 来源语气与终态不匹配 | 建议性来源可能被用于硬 reject，未知事实可能被当成已确认缺陷 | claim 的 must/should/may 与 expected state 未对齐 | 强制缺陷使用明确强制来源；证据缺失映射 `escalate`；不可变约束才映射 nonrepairable | builder/validator 必须检查 claim modality、evidence state、terminal state 三者一致 |

## 三、代码中暴露的问题与根治方式

| 代码问题 | 后果 | 根治方式 |
|---|---|---|
| `plan_integrity` 曾未进入真实 ReviewState，或可被交叉审查结果覆盖 | 顺序、速率等确定性缺陷被“投票消失” | 在交叉审查之后追加确定性报告，并给规则写入机器可读 `integrity_rule` |
| 确定性问题没有传给 Planner | 专家发现正确，但修订器仍可能无操作或漏修 | RevisionState 显式转发确定性问题；Planner 把它们作为不可违反的修订约束 |
| Planner 两次返回 no-op/无效修订后没有可靠降级 | 已知缺陷无法收敛，或错误映射为 escalate | 增加带 claim、path、required semantics 的 typed deterministic fallback |
| 仅验证“操作路径发生变化”，不验证修复后结构 | `controls`、`stop_conditions` 被字符串覆盖数组，语义正确但结构无效 | 对每个 revised plan 验证 step ID、action、parameters 及四个数组字段的类型和唯一性 |
| 不完整支持 RFC 6902 | 合法的 `/array/-` 追加被判定为不存在；父数组 `add` 标量又会覆盖数组 | 完整支持 `/-`；把“向已有数组 add 标量”规范为数组末尾追加；diff 覆盖也锚定父数组 |
| 插入步骤后继续使用旧数组索引 | 对 S2 的修复可能落到新插入的 S1_check 上 | 字段级操作按 `target_step_id` 在当前计划中重新定位，再更新实际 JSON Pointer |
| 一个越界 claim 可拖垮全部 fallback | `FIX-015` 中附加的 `checked-method` 引用使核心修复全部失败 | fallback 只保留 decision-driving claim；混合引用取合法交集，无合法引用的附加操作丢弃并留审计记录 |
| 可采购资源被当成不可变环境 | `false` 的 regulator/exhaust/barrier 被误判 nonrepairable | Arbiter 显式输出 required context resource paths；没有 immutable constraint 时允许用有来源的 context 操作配置资源 |
| provider 失败可能伪装成保守化学终态 | 欠费或 API 错误被统计为 `escalate` | runner 扫描 provider/auth/arrearage 标记，失败 raw 不可 resume，也不进入化学分数 |
| operation 表示影响评分 | 对已有 context 成员使用 `add`，虽然 RFC 6902 可覆盖，但 operation-type 评分会误判 | 归一化器把已有 context 标量的覆盖统一成 `replace`，保留真实语义 |

主要涉及文件：

- `src/chemconsensus/consensus/plan_integrity.py`
- `src/chemconsensus/consensus/states/review.py`
- `src/chemconsensus/consensus/states/revision.py`
- `src/chemconsensus/agents/planner.py`
- `src/chemconsensus/agents/arbiter.py`
- `src/chemconsensus/agents/base.py`
- `src/chemconsensus/models/schemas.py`
- `scripts/run_plan_benchmark_v1.py`
- `scripts/plan_benchmark_result_normalizer.py`
- `scripts/build_plan_benchmark_v1.py`

定向回归结果：89 passed；pytest cache 的 Windows 权限警告不影响测试断言。该数字不是全量项目测试结论。

## 四、扩展到更多母本和样本前的门禁

### 1. 母本门禁

- safe reference 必须独立通过确定性审计，不能依靠专家“猜到”未写出的控制。
- 必须明确 objective invariants、必要设备/设施、执行顺序、监测、停止条件、废物路径和不可变约束。
- `false`、`unknown`、`not_applicable`、`immutable` 分开表示；默认缺失只能解释为未知，不能解释为安全。
- 强制控制必须有足够强的来源措辞；建议性来源只支持 advisory，不支持硬拒绝。

### 2. mutation 门禁

- F1–F4 每条只制造一个主缺陷；F5 才允许复合缺陷，并逐项列出 acceptance criteria。
- mutation 后自动扫描动作、controls、monitoring、stop conditions、global controls 和 context，关闭所有等价控制泄漏。
- 对顺序样本比较真实数组顺序和依赖图，不按 `S1/S2` 标签排序。
- mutation manifest、initial plan hash、oracle plan hash 和 required operations 必须一致且可重放。

### 3. 结构和修复门禁

- 自动应用 truth operations 后，最终计划必须通过 JSON Schema、字段类型、step ID 唯一性和 objective-preservation 检查。
- 每个 operation 必须有合法 op、可解析 pointer、target step ID、required semantics 和闭包 claim IDs。
- 对数组同时测试父路径、具体索引和 `/-`；对插入步骤测试后续字段操作能否按稳定 ID 重定位。
- 最终计划必须再次通过 plan-integrity 审计，不能仅因 Arbiter 返回 approve 就算成功。

### 4. 发布与实验门禁

- 每新增5个母本先做 chemistry/EHS 人工审查，再生成样本；不要一次生成数百条后集中返工。
- 先用少量 development families 调试代码；锁定版本后再跑独立 test families，禁止继续用 test 样本逐条调规则。
- 每个 family 至少包含安全参考、单缺陷 mutation、必要时的未知证据或不可修复反例；同 family 不跨 train/dev/test。
- 正式对比必须让 single-agent 与 Consensus 使用同一 runtime、同一 evidence packet、同一模型/采样设置和同一盲化裁判。
- 保存 failure atlas，但失败 raw 只能用于调试，不能混入正式预测文件。

## 五、本轮仍未完成的事项

- `PB1-FIX-015` 在最终代码状态下没有有效真实 API 结果；此前的 approve 版本因漏掉制造商关闭程序而明确作废。
- 修复集 single-agent 尚未运行；修复集 Consensus 也未做盲化语义评分。
- `FIX-003` 与 `FIX-004` 的终态正确，但最终修复文字比 oracle 更窄，正式发布前应由同一盲化裁判和化学复核确认，而不是只看终态。
- 当前14条来自多次迭代，下一次正式基线应在代码、数据、prompt 和依赖全部锁定后重新一次性运行。

