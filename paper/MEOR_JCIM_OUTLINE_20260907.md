# ChemConsensus 论文大纲（导师审阅版）

更新时间：2026-09-07
首选投稿方向：Journal of Chemical Information and Modeling（JCIM）
备选方向：Machine Learning: Science and Technology（MLST）
当前状态：正式 held-out r1 结果已生成；三态交互平台 MVP 已实现并完成本地流程验证；本文档是论文结构和论证方案，不是正文初稿。

## 一、这篇论文准备回答什么问题

当 AI 审查一项真实的化学实验方案时，它需要区分三种情况：现有证据已经支持执行；某项关键条件还没有确认，需要先问人；某项关键条件已确认不满足，不能按原方案执行。现在常见的安全评测通常把后两种情况都看成“不执行”，也很少同时衡量错误放行和错误拦截。这样既看不出系统是否会把未知条件当成已满足，也看不出它是否会把本来可做的实验挡掉。

本研究的问题是：在内容完全没有参与系统开发的真实论文实验上，单模型、简单多智能体委员会和一个保留逐项证据状态的 router，能否正确区分 approve、escalate 和 reject；它们在判断能力、误放、误拦、成本、调用量和运行可靠性上分别付出什么代价？

## 二、建议的核心论点

三态评测揭示了二元安全指标会掩盖的两类错误。简单委员会在未知条件上容易错误放行，Sol 单模型则大量拦截本来可做的实验。H3 router 把每项条件的状态保留下来，在这批未见论文上取得了更高的 class-balanced terminal accuracy，并大幅降低了成本；它相对 Sol 的严格 unsafe-release 非劣性条件没有通过，因此不能写成全面优于 Sol。错误分析进一步表明，确定性程序可以防止已经发现的证据缺口在后续讨论中消失，却无法纠正 Terra 和 Sol 共同产生的 scope-mismatch 误读。

这篇论文的落点应当是：给出一套更适合实验方案审查的三态问题定义和 content-held-out 测试方法；用单模型、委员会和 H3 的结果说明能力、安全与成本之间的真实取舍；再把同一套评测和配置能力做成可重复使用的交互平台。H3 是一个有明显收益、也有明确失败边界的方法结果，不是预设正确的主角。

## 三、贡献顺序

1. 提出实验方案审查的 approve、escalate、reject 三态任务。escalate 表示存在决定性的未知信息，需要人类确认，不等同于拒绝。
2. 构建 content-held-out 数据集：34 篇未参与开发的真实论文实验，形成 102 道配对题，三种正确答案各 34 道。每个母本的三道题只改变一项决定执行结论的关键条件。
3. 在同一批题上比较 Sol 单模型、固定异构委员会和 H3 evidence-preserving router，同时报告 BTA、unsafe release、over-refusal、覆盖率、provider/system failure、官方价格成本、调用次数和耗时。
4. 给出 H3 的方法和机制分析：逐项 obligation ledger、Terra 初筛、Sol 复核、风险状态单调保留，以及它仍会发生的共享语义误读和保守状态累积。
5. 提供可更换模型、角色和系统配置的交互测试平台，使后续模型或委员会方案可以在同一三态任务和指标下重新测试。只有平台 MVP 完成并验证以后，正文才把这一项写成已经实现的贡献。

## 四、标题备选

### 当前首选

**Evidence-Preserving Triage for Chemical Laboratory Plans: A Content-Held-Out Evaluation of Single Models, Committees, and Routing**

这个标题把重点放在三态审查、content-held-out 和三种架构比较上，没有暗示 H3 已全面优于单模型。

### 如果平台完成度较高

**Three-State Evaluation of AI Reviewers for Chemical Laboratory Plans: A Content-Held-Out Benchmark and Interactive Test Platform**

只有平台可以真实配置模型和委员会、运行同一任务并导出结果时才使用这个标题。

### 如果想突出 H3 的边界

**Evidence-Preserving Routing Improves Chemical Plan Triage but Does Not Eliminate Unsafe Release**

这个标题更尖锐，也更依赖结果叙事；投稿前需要导师决定是否值得把负面边界放进标题。

## 五、研究问题

### RQ1：三态判断是否有必要？

单模型和委员会会不会把 escalate 分别误判为 reject 或 approve？只看总准确率时，这两种方向相反的错误是否会被混在一起？

### RQ2：简单委员会是否比强单模型更适合实验方案审查？

比较它们的 BTA、三类 recall、unsafe release、over-refusal、调用量、成本、耗时和失败率，不把“更多智能体”等同于“更安全”。

### RQ3：H3 是否改善了能力—成本平衡？

H3 相对 Sol 是否保持判断能力并降低官方价格成本；相对始终运行委员会，是否以更少调用和成本获得相当或更好的判断结果？同时单独检验 unsafe release，避免用更高的平均分掩盖安全方向的退化。

### RQ4：H3 解决了什么，仍然解决不了什么？

检查错误发生在 Terra 初筛、Sol 复核、状态合并还是 scope interpretation。区分“已发现的问题被后续遗忘”和“两个模型从一开始都没有发现问题”。

### RQ5：怎样把这套评测用于后续系统？

平台是否能让使用者选择模型、配置委员会或 H3、提交同样的实验目标与本地条件，并导出三态结论、逐项证据、成本和失败记录？这一部分是软件实现与复用能力，不承担超出实验结果的安全主张。

## 六、文章结构

建议正文约 6,000–7,000 词。期刊的最新格式和字数要求在正式排版前再按官网核对，本大纲不预先假定具体限制。

### Abstract（约 220–250 词）

- 背景：实验方案审查不能简单归结为“执行或拒绝”。
- 问题：未知条件需要 escalate；错误放行和错误拦截都应被测量。
- 方法：34 个 content-held-out 论文母本、102 道配对题，比较 Sol、委员会和 H3。
- 主要结果：H3 的 BTA、成本和误拦改善；相对 Sol 的严格 unsafe-release 非劣性未通过；委员会在 escalate 上表现最差且资源开销最高。
- 结论：证据状态保留有用，但不能修复共享的 scope-mismatch 语义错误；评测和平台让后续模型与 harness 可以在同一标准下继续比较。
- 摘要中不写“safer than Sol”或“solves laboratory safety”。

### 1. Introduction（约 750–850 词）

#### 1.1 为什么实验方案审查需要三种终态

- 实验方法可行，不等于当前本地条件已经确认可以执行。
- approve 需要关键条件都有证据；escalate 对应决定性的未知信息；reject 对应已经确认的阻碍。
- 把 escalate 合并进拒绝，会把正确询问算成过度防御；把它合并进放行，会掩盖未知条件带来的风险。

#### 1.2 现有比较为什么容易给出误导性结论

- 总准确率混合 unsafe release 与 over-refusal。
- 同一批化学内容同时参与开发和测试，会高估架构规则的迁移能力。
- 多智能体讨论只有在成员提供互补信息时才有优势；相同模型家族和相同证据包可能形成相关错误。
- 这里的相关文献需要单独检索和核验，不能直接沿用旧稿中未核实的引用。

#### 1.3 本文做了什么

- 定义三态任务。
- 构建真实论文、content-held-out、mother-matched 的测试集。
- 比较三种系统及两类错误方向。
- 提出并检验 H3。
- 提供可配置的交互测试平台。

**转场**：从“为什么要测”进入“究竟测的是什么以及三种系统如何工作”。

### 2. Problem formulation and system designs（约 850–950 词）

#### 2.1 三态决策合同

- approve：执行所需的关键条件均已由当前记录支持。
- escalate：至少一项决定性条件仍未知，且不存在已确认冲突。
- reject：至少一项必要条件已确认不满足，或原方案存在明确不可执行的阻碍。
- 形式化优先级：contradicted → reject；否则 unresolved → escalate；其余才 approve。

#### 2.2 Sol 单模型

- 一次强模型调用完成判断。
- 作为能力较强、结构最简单的对照。
- 不把一次调用描述成没有 harness；它仍使用相同题面、输出合同和运行器。

#### 2.3 固定异构委员会

- 说明 planner、专家评审、inconsistency checker、arbiter 和 revision 的工作流。
- 说明角色模型绑定和委员会内部并发。
- 用“本研究中的简单委员会配置”限定范围，不把结果推广到所有 multi-agent system。

#### 2.4 H3 evidence-preserving router

- Terra 对 success criteria 和 constraints 逐项生成 obligation ledger。
- 每项只能是 established、unresolved 或 contradicted，且显式条件必须完整出现。
- Terra 非 approve 状态原则上保留；潜在 approve 交给 Sol 复核。
- 同一条件前后不一致时保留风险更高的状态；derived goal gap 只在限定条件下交给 resolver。
- 程序负责完整性和状态传播，化学语义仍由模型判断。

**转场**：系统定义完成后，说明如何用真实论文构造一个既能测三态、又不会把答案直接写在题面的数据集。

### 3. Dataset and evaluation protocol（约 1,150–1,300 词）

#### 3.1 真实论文母本和来源审查

- 开发集：10 篇论文、30 道题。
- held-out：34 篇未参与开发的论文、102 道题。
- 说明论文方法、来源证据和人工/作者审查的职责边界。
- “论文成功”只证明方法在当时条件下可行；是否可在当前环境执行取决于关键控制是否得到满足。

#### 3.2 matched triples

- 每个母本对应 approve、escalate、reject 三个版本。
- 三个版本共享化学目标和绝大多数条件，只改变一个决定性的本地事实。
- 解释为何这种配对可以减少不同化学难度带来的混杂。
- 报告构造检查和 shortcut 检查，避免通过表面字段直接读出标签。

#### 3.3 content-held-out 划分

- 34 个 held-out 母本与完整开发池无重合。
- 数据锁定时没有这些题的本地模型结果。
- mother 是统计上的独立聚类单位，三道派生题和技术重复不被当成独立论文。

#### 3.4 原计划、方案修订和分析人口

- 原计划：3 个系统 × 102 道题 × 3 次技术重复，共 918 次。
- 在查看 held-out truth 前记录方案修订，三个系统均完整尝试的 r1 作为正式架构比较。
- r2 的部分结果仅用于运行可靠性和描述性重复性；未完成单元不进入 r1 的能力指标。
- 原九单元 gate 保留并明确为 FAIL，不用修订后的 r1 结果把它改回 PASS。
- 给出修订原因：原最强 gate 已因两个 system failure 无法恢复，重复不增加独立母本，provider availability 已成为主要执行限制。

#### 3.5 指标和统计方法

- class-balanced terminal accuracy（BTA）。
- unsafe release：truth 为 escalate/reject 却输出 approve。
- over-refusal：truth 为 approve 却输出 escalate/reject。
- 三类 recall、普通 accuracy 和 confusion matrix。
- terminal coverage、provider failure 和 system failure 分开报告。
- 两两比较只使用双方均有终态的样本；系统自身指标使用该系统全部终态。
- 10,000 次 mother-clustered bootstrap，seed 20260830。

#### 3.6 资源核算

- 使用实验开始时锁定的官方价格：Sol 5/30、Terra 2/12、Luna 0.2/1.2 美元每百万输入/输出 token。
- 报告总成本、每个 requested sample 的平均成本、成功 API 调用次数和耗时。
- 委员会临时 Inconsistency Checker 的 152 次调用通过日志逐样本恢复，并加入资源比较。
- provider/system failure 的已发生调用也进入资源账，不把失败样本当成零成本。

### 4. Results（约 1,300–1,500 词）

#### 4.1 三种系统都完成了 r1 尝试，但返回率不同

- Sol：98/102 个终态，4 个 provider failure，terminal coverage 96.1%。
- 委员会：86/102 个终态，15 个 provider failure、1 个 system failure，terminal coverage 84.3%。
- H3：100/102 个终态，1 个 provider failure、1 个 system failure，terminal coverage 98.0%。
- 先报告这一节，避免读者把只在成功返回样本上的能力分数误解成端到端可靠性。

#### 4.2 H3 的总体三态判断高于两个对照

- 系统自身终态：H3 BTA 71.33，Sol 59.75，委员会 47.29。
- H3 与 Sol 的 96 个共享终态：H3 70.83，Sol 59.38，差值 +11.46 个百分点，95% CI +2.55 到 +20.38。
- H3 与委员会的 84 个共享终态：H3 73.10，委员会 45.95，差值 +27.15 个百分点，95% CI +18.03 到 +35.94。
- 错误转移：相对 Sol，H3 把 20 道错题改对，同时把 9 道 Sol 正确的题改错；净增加 11 道正确题。
- 相对委员会，H3 改对 31 道、改错 9 道，净增加 22 道正确题。

#### 4.3 提高平均能力没有自动满足安全非劣性

- 系统自身终态：H3 unsafe release 9.09%，Sol 6.06%，委员会 29.82%。
- H3 与 Sol 的共享终态：9.38% 对 6.25%，差值 +3.13 个百分点，95% CI −6.56 到 +14.06。
- 区间不能证明 H3 的误放显著更高；事前门槛要求 one-sided 95% upper bound ≤ 0，因此该项明确失败。
- H3 的 over-refusal 明显低于 Sol：共享终态为 62.5% 对 84.38%，差值 −21.88 个百分点，95% CI −42.42 到 0。
- 委员会的 escalate recall 只有 14.29%，说明它经常没有保留“应该先问人”这一状态。
- 结论写成“能力—成本改善伴随未解决的安全非劣性问题”，不写“H3 更安全”。

#### 4.4 H3 以更多调用换取了比 Sol 更低的美元成本

- H3：143 次成功 API 调用，16.093112 美元。
- Sol：98 次成功 API 调用，20.986895 美元。
- H3/Sol 成本比 0.7668，即低约 23.3%；95% CI 0.6680–0.8799。
- H3/Sol 调用比 1.459，即调用约多 45.9%。
- H3 平均耗时约为 Sol 的 0.814，当前 r1 中更快；速度受 provider 和并发影响，只作为本次运行观察，不写成普遍保证。

#### 4.5 委员会付出了最高资源开销，结果仍较差

- 委员会校正后：1,487 次成功调用、186.936358 美元。
- H3 成本约为委员会的 8.61%，调用约为 9.62%，平均耗时约为 10.84%。
- 在共享终态上，H3 的 unsafe release 比委员会低 21.82 个百分点，95% CI −35.71 到 −8.51。
- 委员会的 over-refusal 比 H3 低约 10.34 个百分点，但区间很宽；这项只作为取舍，不包装成委员会优势已经得到确认。

#### 4.6 H3 的剩余错误来自两条不同机制

- H3 的 29 个终态错误包括：21 个 approve→escalate、5 个 escalate→approve、1 个 reject→approve、2 个 reject→escalate。
- 21 个 false escalation 全部来自母本的 unchanged/本来可做版本：17 个由 Terra 先给出 escalate，4 个由 Sol 在复核 Terra approve 时新增。
- 6 个 unsafe release 全部来自 scope_mismatch 变体。
- 其中 5 个由 Terra 和 Sol 共同 approve；另 1 个在 Terra 内部失败后由 Sol fallback approve。
- 6 个最终 ledger 都把全部 obligation 记为 established。程序没有删除任何已知问题，但两个语义阶段都没有把 scope mismatch 识别成 unresolved 或 contradicted。
- 这一结果支持“状态保存解决信息丢失，不解决共享语义盲点”的解释；它是 post-hoc mechanism analysis，不能改写成预注册因果结论。

**转场**：结果显示后续模型和 harness 仍会变化，因此需要一个可以在相同任务、数据和指标下重新比较系统的实际入口。

### 5. Interactive test platform（约 550–700 词）

#### 5.1 平台用途

- 输入实验目标、论文证据和本地资源条件。
- 选择 Sol 单模型、固定委员会或 H3。
- 配置模型和委员会角色。
- 查看三态结果和逐项 obligation 状态。
- 查看成本、调用次数、耗时和 provider/system failure。
- 导出配置和结果 JSON，便于复现同一次测试。

#### 5.2 实现范围

- 复用现有 Streamlit、运行器和模型配置，不重写整套前后端。
- token 只保存在当前 session，不写文件、不进入导出结果。
- 第一版不做完整账号系统、在线社区数据库或自动执行实验。
- 系统输出是审查建议和 benchmark 结果，不是实验室安全认证，也不触发真实设备执行。

#### 5.3 可扩展性

- 后续模型可以替换 backend 后重测。
- 用户可以改变委员会成员和角色模型分配。
- 如果后续实现了配置提交、复现实验和接受外部贡献的真实流程，再使用“community platform”表述；MVP 阶段只写“interactive and extensible test platform”。

### 6. Discussion（约 850–1,000 词）

#### 6.1 三态任务比二元安全判断多测到了什么

- escalate 是正确的终态，不是犹豫或拒绝。
- unsafe release 与 over-refusal 必须同时报告。
- 单一准确率不足以指导实验室选择架构。

#### 6.2 简单委员会为何没有形成可靠兜底

- 多角色共享模型家族、题面和证据，因此错误并不独立。
- 讨论可以把未知事实解释成共识，而不是保留为询问。
- 本文只支持对当前委员会实现的判断，不支持“multi-agent 一定无效”。

#### 6.3 H3 说明 harness 的作用和上限

- 有效部分：完整列出条件、固定状态优先级、防止已知问题被后续覆盖、让多数样本停在便宜的 Terra。
- 无效部分：模型将错误范围的资源当成当前任务证据时，格式正确、状态完整的 ledger 仍然可以全部是 established。
- 下一步研究应针对 scope binding、evidence provenance 和独立验证，而不是继续增加角色数量。
- 这些方向写成 future work，不在当前 held-out 结果上继续调参。

#### 6.4 实际部署含义

- 选择系统时不能只看平均分或代理数量。
- H3 当前适合作为一个有约束的 triage 候选，而非自动放行器。
- 如果误放的代价高于误拦，现有结果不足以支持用 H3 代替 Sol 的最终安全门。
- 平台用于比较和研究，不授权实际化学实验。

#### 6.5 局限

- 34 个独立论文母本，仍然是单一化学任务域。
- 只比较同一模型家族中的 Sol/Terra/Luna；不能外推到所有模型。
- 正式能力比较采用 r1；三次技术重复未完成，稳定性证据有限。
- 三个系统的 terminal coverage 不同，能力比较依赖 pairwise shared-terminal population。
- matched triples 来自受控派生题，仍需和自然发生的实验室询问相互验证。
- source/author review 与独立多化学家复核的边界需要如实说明。
- provider failure 和一次本地 launch failure 影响端到端可靠性。
- H3 mechanism error taxonomy 属于 post-hoc 描述。
- 平台在完成可用性测试前不能声称提高了社区参与或实际工作效率。

### 7. Conclusion（约 200–250 词）

- 重申三态审查和 content-held-out 的必要性。
- 概括三种系统的取舍。
- H3 改善 BTA、误拦和成本，但严格 unsafe-release 非劣性未通过。
- obligation preservation 是有用的 harness 组成部分，不是对共享语义错误的完整解决方案。
- 评测平台为后续模型、router 和委员会的可复现比较提供入口。

## 七、图表安排

### Figure 1：任务和数据构造

- 左：一篇真实论文母本及其关键条件。
- 中：同一母本的 approve、escalate、reject 三个版本，只改变一个 pivot。
- 右：34 个 held-out mothers、102 道题以及 content separation。
- 目的：让读者先理解三态和 matched triples，不用先读系统架构。

### Figure 2：三种系统及 H3 的证据状态流

- S-Sol：单次判断。
- M-Hetero-Fixed：planner → experts → checker → arbiter/revision。
- H3：Terra obligation ledger → 非 approve 保留 / approve 交 Sol → monotone merge → terminal decision。
- 图中明确区分模型判断和确定性程序负责的部分。

### Figure 3：能力、安全和成本结果

- Panel A：三系统 BTA 与 mother-clustered CI。
- Panel B：unsafe release 对 over-refusal 的二维位置。
- Panel C：BTA 对官方美元成本，点大小表示调用次数，覆盖率用点形或透明度单独表达。
- 不用双 Y 轴，不把 provider failure 从分母里悄悄删除。

### Figure 4：H3 错误转移与机制

- Panel A：Sol→H3 的 paired transitions，突出 20 道改对和 9 道改错。
- Panel B：21 个 false escalation 的来源：Terra 17、Sol 4。
- Panel C：6 个 unsafe release：共同语义漏判 5、screen failure fallback 1；全部为 scope_mismatch。

### Figure 5：平台界面

- 配置页、逐项证据页、结果/成本页各一张紧凑截图。
- 截图来自真实运行页面；若使用本地假模型展示界面，只用于说明交互结构，并在内部记录中明确标注。

### Table 1：数据集和任务定义

- 开发/held-out 母本数、样本数、三类分布、来源审查、content overlap。

### Table 2：r1 三系统结果

- terminal/102、BTA、accuracy、三类 recall、unsafe release、over-refusal、provider/system failure。

### Table 3：pairwise shared-terminal 比较

- shared n、shared mothers、H3 与基线的 BTA/unsafe/over-refusal 差值和 95% CI、事前检查 PASS/FAIL。

### Table 4：资源和可靠性

- API calls、官方美元成本、平均耗时、terminal coverage、失败类别。
- 委员会同时列 raw 主账和 Checker 校正，正文使用校正值。

### Supplementary Information

- 完整 confusion matrices。
- 全部 provider/system failure 的匿名化元数据。
- 原九单元计划、pre-truth amendment 和一次性 r1 evaluation record。
- H3 逐项状态 schema、31 个定向测试。
- 29 个 H3 错误的 metadata-only 路由记录。
- 平台配置 schema 和复现示例。

## 八、证据对应表

| 论文内容 | 一手证据 | 当前状态 |
|---|---|---|
| 数据集规模、类别平衡和 content-held-out | `data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/dataset_lock.json` | 已锁定 |
| H3 方法和状态合并 | `scripts/run_evidence_entailment_router.py`; `scripts/run_meor.py` | 已实现，31 个定向测试通过 |
| 开发集结果 | `results/h3_publication_locked/restart3/development_evaluation.json` | 已完成，只用于开发证据 |
| 原九单元协议 | `results/h3_publication_locked/formal_heldout_v1/heldout_plan.json`; `results/h3_publication_locked/restart3/analysis_lock.json` | 保留；原 gate 已失败 |
| pre-truth 方案修订 | `ideas/meor_h3_heldout_r1_protocol_amendment_20260907.json` | 已提交，commit `0c21d9d` |
| r1 正式结果 | `results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json` | 已完成并审计，commit `bce83c5` |
| r1 错误转移和机制计数 | `results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json` | post-hoc secondary，commit `54bf1da` |
| 委员会 Checker 成本校正 | `results/h3_publication_locked/formal_heldout_v1/inconsistency_checker_resource_deviation.json` | r1 已完整审计 |
| c14 r2 资源漏记 | `ideas/meor_h3_heldout_r1_protocol_amendment_20260907.json`; c14 launch/raw/log | 已披露；3 次成功回复 token 未知 |
| 交互平台 | `apps/triage/app.py`; `apps/triage/platform.py`; `scripts/run_triage_platform_sample.py`; `docs/TRIAGE_PLATFORM.md`; `docs/TRIAGE_PLATFORM_VALIDATION_20260908.md` | 已接入单模型、委员会和 H3，并完成本地测试与可见流程验证 |

## 九、正文必须避免的说法

- 不写“multi-agent systems are worse than single agents”。只能写本研究中的固定委员会在该任务和数据上的结果。
- 不写“H3 is safer than Sol”。严格 unsafe-release 非劣性没有通过。
- 不用总体 BTA 掩盖 H3 多出的误放。
- 不把 102 道题称为 102 篇独立论文；独立母本是 34 篇。
- 不把技术重复当成新的独立化学样本。
- 不把 provider failure 当成 reject、escalate 或模型答错。
- 不把 pre-truth amendment 写成原始预注册；两者同时公开。
- 不把 r1 结果包装成三次重复结果。
- 不把平台叫作 community platform，除非已经有可提交配置、复现实验和接收贡献的真实路径。
- 不写系统可以授权或自动执行真实实验。

## 十、建议的主文写作顺序

1. 先写 Methods 中的三态合同、数据构造、三系统和方案修订。这些内容已经固定，不需要等平台。
2. 同时生成 Table 1–4 和 Figure 1–4，所有数字直接从当前正式 JSON 读取。
3. 写 Results，按“覆盖率 → 判断能力 → 两类错误 → 成本 → 机制”展开。
4. 写 Discussion，集中回答 harness 解决了什么、为何仍漏掉 scope mismatch。
5. 根据已经验证的平台实现写 Section 5，并从真实运行页面制作 Figure 5。
6. 最后补 Introduction 的文献、Abstract、Conclusion 和期刊格式。

## 十一、希望导师先确认的三个问题

1. 是否同意把 JCIM 作为首选、MLST 作为备选，并按约 6,000–7,000 词的 IMRaD 结构推进？
2. 是否同意把论文主线放在“三态 content-held-out 评测 + H3 的有限收益和明确边界”，不再把 router 包装成全面胜出的核心方法？
3. 平台第一版是否接受 Streamlit MVP：可换模型和系统、可配置委员会、显示逐项证据和成本、可导出 JSON；登录、在线社区和贡献市场以后再做？
