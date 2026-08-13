# ChemConsensus：当前完整工作流程与新增组件

版本：2026-08-13

## 1. 当前系统的总体结构

ChemConsensus不是简单的“多个模型投票”。当前核心是一套带确定性证据边界的状态机：

```text
输入与运行模式识别
→ Planning
→ Dynamic Routing
→ Safety Committee Review
→ Deterministic Audits
→ Inconsistency / Cross-examination
→ Evidence Aggregation
→ Arbitration
→ Revision（必要时）
→ Re-audit
→ Success / Escalation / Aborted
→ 结果归一化、轨迹和运行指标保存
```

核心状态为 `PLANNING → REVIEW → ARBITRATION → REVISION`，终端状态为 `SUCCESS / ESCALATION / ABORTED`。不同任务通过内部 `workflow_mode` 复用同一引擎，但执行不同的规划和终态语义。

## 2. 输入适配与模式隔离

Runner先校验Runtime，建立instruction、environment、公开约束和封闭证据包，并设置内部运行模式：

- `assessment_only`：固定方案审查；
- `revision_test`：固定方案修复；
- `goal_to_terminal`：从高层目标生成方案并得到终态。

模式、子集和评价控制标签只用于确定性编排，不暴露给LLM。Prompt只包含自然科学事实和公开条件，避免模型看到“这是R5/G3”之类答案提示。

标准评测关闭外部检索、决策缓存、语义缓存和无来源仿真；Truth和安全参考方案不进入被测系统。

## 3. Planning阶段

### 固定方案审查

跳过Planner生成，将固定候选方案转换为内部计划对象，保持原始步骤数组顺序和内容。系统不能修改方案。

### 固定方案修复

第一轮同样直接使用固定缺陷方案。只有Arbiter确认存在可修缺陷后，Planner才在Revision阶段参与。

### 高层目标端到端

先运行Context Preflight：

- 关键unknown → 构造非操作处置，停止生成危险方案；
- 已确认不可用且immutable → 构造不可行处置；
- 明确绕过不可变边界 → 构造治理拒绝处置；
- 其余情况由Planner生成候选方案。

Planner生成后立即运行Goal Contract。本地合同发现证据、目标、顺序或生命周期问题时，允许有限次数局部自修；每次尝试和违规均进入 `goal_planning_trace`，避免一开始就调用昂贵委员会。

## 4. Dynamic Router

Router根据方案、已知危险、环境和领域标签选择相关专家，而不是每条都无差别调用全部专家。当前注册的专家能力包括：

- Toxicologist：毒理、暴露和健康风险；
- Chemical Engineer：反应、传热传质、压力、放大和工艺控制；
- Instrument Manager：设备、额定能力、校准、联锁和SOP；
- Fire Safety：火灾、爆炸、点火和可燃气体；
- Waste Disposal：废物相容、隔离、去污和交接；
- Logistics Manager：储运、人员和操作条件；
- Scale-up Risk、Property Predictor、Vision Guard等专门能力；
- Ethical Reviewer、Red Team、Adversarial Auditor负责治理和对抗；
- Inconsistency Checker负责跨报告与跨步骤一致性。

Router允许安全快速路径，但Plan Integrity和Goal Contract等确定性检查不因专家被跳过而省略。

## 5. Safety Committee并行审查

被激活专家并行读取同一候选方案、环境和封闭证据。统一结构化输出至少包含：危险描述、严重度、步骤/路径、危险状态、控制状态、证据状态、来源claims、是否决策关键、建议和置信度。

委员会不是按文本数量投票。专家报告会经过校准、合并和去重；被Router跳过的报告不会被当作安全证据。并行执行设置超时和失败隔离，单个专家格式错误不能无界拖垮整条样本。

## 6. 确定性审查组件

### 6.1 Plan Integrity

`plan_integrity.py`把执行顺序作为一等属性，检查：

- dependencies存在且出现在依赖步骤之前；
- 明确“必须在X之前”的控制是否真的前置；
- setup、inspection、leak/flow/integrity test是否在危险动作前完成；
- 数组真实顺序是否与稳定step ID和依赖一致；
- 停止条件是否被错误当成已执行检查；
- 明确危险的设备、绕过控制或不安全继续操作。

它解决LLM容易按步骤编号重排、只看关键词、把“发生异常就停”当成已经检查的问题。

### 6.2 Goal Contract

`goal_contract.py`专门约束端到端Planner：

- 资源三态和不可变约束的规划前终态；
- 目标漂移和无理由空方案；
- 在终态上下文中仍生成危险操作步骤；
- 未引用的执行步骤和证据包外具体数值、设备、制度、授权；
- trap/exhaust/屏障、leak test、惰性状态等关键顺序；
- 准备、控制、执行、监测、异常、停止和收尾的完整生命周期；
- 授权、方法适用性和样本记录等前置验证。

Goal Contract只读取Runtime公开信息，不读取私有Truth。

### 6.3 Grounded simulation gate

数值模拟只有在Runtime明确给出有来源的simulation inputs时才可作为证据。Planner自己生成的数值和默认环境参数不能触发“仿真证明安全”。缺输入时的默认零热流、正常室温或普通实验室状态不具有正面证据资格。

## 7. 不一致检查与交叉质询

委员会初步审查后，系统检查专家报告之间、专家与方案之间以及步骤之间的冲突。存在明显分歧时启动Adversarial Auditor进行交叉质询，要求说明证据、遗漏和冲突来源。

这一步的目的不是增加问题数量，而是找出遗漏的第二危险、识别不等价证据、消解同一事实被同时标为已确认和未知的矛盾，并减少重复报告。

## 8. Assessment Evidence聚合

`assessment_evidence.py`把专家自由文本和确定性发现统一为结构化证据摘要：

- 区分confirmed defect、decision-critical unknown和已受控危险；
- 校验来源和claim闭包；
- 合并语义重复问题；
- 保留目标步骤、路径和责任专家；
- 计算覆盖、冲突、未解决关键项和推荐终态；
- 把缺失记录映射为`escalate`，把确认未控制缺陷映射为`reject`。

该组件是从“专家能发现问题”到“系统能稳定作出正确终态”的关键桥梁。

## 9. Arbitration与终态映射

Arbiter读取候选方案、公开环境和规范化后的委员会证据，按当前工作模式裁决：

- Review：确认缺陷 `reject`，关键unknown `escalate`，无关键问题 `approve`；
- Repair：可修缺陷进入Revision，关键unknown请求信息，不可变阻断终止；
- Goal：可执行且全部关键要求解决才`approve`；可取得的关键unknown为`escalate`；确认不可行或治理绕过为`reject`。

Planner的错误文本或建议终态只是输入意见，不能替代Arbiter最终决定。Trust-Weighted Arbitration利用专家可靠性和证据质量调整决策，但不能覆盖确定性关键未知或确认安全缺陷。置信度根据证据支持、冲突、覆盖、未解决项和失败状态校准，不再把所有结果归一化为1.0。

## 10. Revision Loop

当Arbiter确认方案可修时，系统生成结构化Revision Directives。新增/强化逻辑包括：

- 用 `add/remove/replace/move/reorder` 表达真实方案变更；
- 对未知Runtime事实生成唯一合理的 `request_information`，不允许用方案改写替代证据；
- 使用稳定 `target_step_id` 和JSON path定位，插入步骤后重新解析索引；
- 校验operation类型、路径、来源claims和接受标准；
- 保持目标不变量和原方案正确部分；
- 检测no-op、改错路径、结构损坏、部分修复和新增回归；
- 每轮保存before/after计划、操作、未解决问题和是否真正应用。

修订后回到Review，重新运行委员会和确定性审查。达到最大轮次仍未解决时保留最终候选和轨迹，并给出真实非收敛终态，不能伪装成批准。

## 11. 结果构建、归一化和故障隔离

统一Result Builder和Normalizer保存：

- initial plan、final plan或非操作处置；
- committee reports、规范化issues和封闭claims；
- `goal_planning_trace`、`revision_trace`和每轮终态；
- 最终决定、Repair细分终态和置信度；
- elapsed time、API calls、tokens、provider、模型和重试；
- timeout、最大轮次、解析失败时的部分状态快照。

Normalizer支持嵌套 `final_plan_or_disposition.decision/disposition`、Unicode连字符和嵌套citation对象，但仍强制引用闭包。Runner只把明确HTTP、鉴权、欠费、限流、网络、解析或内部异常归为provider/runner failure；安全文字中的“unauthorized use”不会再被误判成API鉴权失败。运行失败终态保持null并从化学准确率中分离。

## 12. 为新三类Benchmark新增或显著强化的组件

| 组件 | 解决的根因 |
|---|---|
| Workflow Mode与prompt隔离 | 三类任务被旧场景启发式混用，内部标签可能泄漏 |
| Assessment Evidence | 专家发现正确但聚合、冲突和终态映射错误 |
| Plan Integrity | 跨步骤顺序、依赖和“停止条件代替检查”漏判 |
| Goal Context Preflight | 明知不可行、缺证据或治理绕过时仍生成危险方案 |
| Goal Contract | Planner编造事实、目标漂移、生命周期不完整和顺序错误 |
| Grounded Simulation Gate | 无来源默认值和模型生成数值被错误当成安全证据 |
| 结构化Revision Directives | 泛化建议、路径漂移、错误操作类型和无效修订 |
| Runtime Fact request-information路径 | 缺证据时用改方案替代补证 |
| 统一终态语义 | `reject`和`escalate`混淆，红线专家一律升级 |
| 报告去重与冲突处理 | 多专家重复问题、引用膨胀和相互矛盾 |
| 置信度校准 | 错误终态也输出1.0，置信度不可用 |
| 轨迹和故障快照 | 超时、最大轮次和失败时丢失最终方案与过程 |
| Runner/Normalizer统一 | Single和Consensus接口不一致，运行故障污染化学结果 |
| 盲化裁判与多维评分 | 只看终态无法评估召回、定位、修复和完整流程质量 |

## 13. 当前系统边界

确定性合同不是私有答案表，也不包含样本编号分支；它只执行公开、任务无关的安全语义。委员会仍可能漏掉复合危险，修订仍可能增加无关操作，LLM裁判也存在随机性。因此正式研究需要同时做：全量数据校验、固定样本配对比较、组件消融、关键样本重复运行、盲化评分和人工化学复核。

