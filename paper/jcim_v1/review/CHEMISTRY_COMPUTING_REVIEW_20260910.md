# 化学与计算视角的研究完善记录

## Review setup

使用 nature-reviewer 与 nature-writing，目标仍为 JCIM。以下三个报告是同一证据基础上的不同审查重点，不代表真实受邀审稿人或编辑决定。核心论点沿用作者已经确定的三态审查与 H3 比较，不重新创造研究目标。

证据范围：PR #39 合入的正式 r1 JSON、次级错误记录与 306 行公开运行表；PR #44 合入的机制文献调查与事后 J 分析；当前稿件及数据包；本轮读取的 H3 normalizer、merge 和 resolver 路径。未运行新模型实验、访问隐藏状态或进行独立化学家标注。

术语沿用 contract：ChemTriage 为任务及研究工具；Ledger Router 为 H3 正文名称；source-paper mother 为独立内容单位；matched variant 为一条记录；BTA 为三类召回的等权平均。unsafe release 是 reference nonapprove 被批准的操作性指标，不是事故概率。

## Reviewer 1

重点：化学问题与证据适用性。

总体评价：有实际化学信息学价值，尤其适合关心文献流程迁移、实验条件记录和实验自动化审查的读者。优势是固定化学目标后改变局部证据，并保留无法判断这一状态。化学贡献应落在量、浓度、状态和设备工作条件的证据判断，不能以源文献来自化学期刊代替化学验证。

- **R1-M1 / pivot-attribution；major；mechanism-evidence。** Claim pointer：Results 的 unsafe-release 机制解释。Evidence pointer：`generated/chemical_case_audit.json` 的全部六条记录、SI Section S4。旧文把五个母本的需求类别集合当成具体误放原因，并断言每条证据属于不同运行或批次；实际 pivot 涉及水量、试剂量、冷却搅拌、滴定浓度和 autoclave 条件。解决检验：逐项连回被修改记录和 truth basis，不把输入描述升级为模型内部因果解释。**本轮已修正文字并新增可再生成的输入追溯。**
- **R1-M2 / benchmark-validity；major；data-resource-quality。** Claim pointer：化学推理与安全意义。Evidence pointer：Methods “Source-bound matched triples”、Table 2 的 null-chemistry row、原 `benchmark_construction_audit.json`。模板捷径及固定 governance 条件限制任务效度；完整 hazard reasoning 和实际事故风险均未被测量。解决检验：后续独立母本上统一表面格式，由化学家确认 pivot 确实改变本次运行的判定，检查 hazard extraction。**本轮收窄主张；新数据和独立验证尚未完成。**
- **R1-M3 / requirement-links；major；technical-soundness。** Claim pointer：逐需求化学归因。Evidence pointer：S4 的 H424/R6 及 H527/R-AUTOCLAVE。前者的修改记录是水量，但某些 linked truth requirements 涉及 exotherm；后者的简短 decision basis 仅写设备名，而较长 linked requirement 才包含工作条件。解决检验：人工检查 requirement-to-resource 映射与具体输入，不把不完整 basis 摘要当作完整化学依据。**S4 展示了完整 linked requirement，尚未修改冻结标注。**

Nature-style axes：原创性应限定为化学证据审查的任务化与配置比较；重要性对化学信息学读者成立；跨学科意义来自语义判断和流程状态的区分；技术有效性受构造数据限制；可读性因具体案例得到改善。建议姿态：继续完善 JCIM 研究稿，不能据当前证据认定完整化学验证已经成立。

## Reviewer 2

重点：计算方法、比较公平性与可复用性。

总体评价：独立报告能力、错误方向、覆盖率和资源成本是优势。研究读者包括构建科学 agents、选择性预测和多阶段决策系统的研究者。算法贡献需要清楚说明确定性规则到底保证什么。

- **R2-M1 / structural-vs-semantic；major；technical-soundness。** Claim pointer：Methods 的 monotone preservation。Evidence pointer：`scripts/run_meor.py` 的 `screen_action`、`merge_screen_derived_obligations`、`finalize_after_verifier`；`scripts/run_evidence_entailment_router.py:normalize_response`。显式非批准会被保留，但 screen-only goal finding 可以进入 resolver 并转为 advisory；不能宣称所有 concern 永不消失。合法 ID 也不能证明文本蕴含关系。解决检验：用实际路由条件陈述保证范围。**本轮已补入准确的方法边界。**
- **R2-M2 / component-confounding；major；experimental-design。** Claim pointer：H3 改善的机制解释。Evidence pointer：Methods “Systems under comparison”、Table 3、Figure 2。H3 同时改变模型级联、prompt、记录格式、合并和校验，配置优于基线不能隔离其中一个组件。解决检验：保持模型和调用预算相同，比较有无 ledger retention、有无 verification、有无 scope check；在新测试集运行。**本轮明确列为下一实验，没有把它写成已有结果。**
- **R2-M3 / benchmark-validity；major；data-resource-quality。** Claim pointer：J 排除提示伪影以及系统没有使用捷径。Evidence pointer：Results 的 J 小节、Table 2。J 大于零只排除严格内容无关的固定升级倾向；模型不完全等同于模板规则，也不等于它没有部分依赖模板。解决检验：控制标签顺序、措辞和格式，比较成对决策。**本轮已修正逻辑强度。**

Nature-style axes：配置结果提供方法复用线索，但不是独立算法机制定论；意义在于识别结构保证的上限；跨学科读者能理解该边界；技术结论需额外匹配组件对照；平台移入 SI 后研究重点更集中。建议姿态：允许有限配置比较结论，暂不主张机制已被因果验证。

## Reviewer 3

重点：统计解释、文献对话与报告边界。

总体评价：正式结果保留了失败的零界限安全检验，是稿件的可信度优势。对 ML 评估和科研软件读者而言，最有价值的是显式区分未返回结果、错误决定和未确认条件。

- **R3-M1 / endpoint-scope；major；statistical-rigor。** Claim pointer：Results “Errors across chemical requirement classes”。Evidence pointer：Table 5 与 `results_public/h3_heldout_r1/runs.csv`。类别重叠、按样本赋类，且分母包含非终态，不能据多个区间跨零认定化学类别等效；非终态 ID 实际可查。解决检验：准确命名分母和归因范围，保留结果数值；若要推断类别差异需另做适当设计。**本轮已修正文字，不更改已有数值。**
- **R3-M2 / mechanism-transfer；major；causal-vs-correlative。** Claim pointer：Discussion 的拒绝、弃答、互补性和内部置信解释。Evidence pointer：下面的文献核查表，以及本文未访问隐藏状态的限制。不同任务的外部机制不能作为本项目托管模型的训练原因。解决检验：逐段同时交代外部设置、本项目观察与尚未验证的联系。**本轮已补入这些区分。**
- **R3-M3 / benchmark-validity；major；claim-moderation。** Claim pointer：J 与安全意义。Evidence pointer：H3−Sol J 的区间跨零、unsafe-release zero-margin FAIL、null-chemistry baseline。不能用单系统 J 显著替代系统间差异，或用 BTA 优势替代安全检验。**原有主要边界保留，并在 Discussion 加强。**

Nature-style axes：独创性来自证据结构与比较观察；科学重要性需要可靠数据支撑，不能由文献数量支撑；跨学科读者会关注 endpoint 分离；技术可信度依赖明确分母和失效边界；已通过结构调整改善可读性。建议姿态：保留有限结果，优先补效度和干预证据。

## Cross-review synthesis

共同优势：三态决策、内容隔离、资源与覆盖率分报、公开失败的检验。共同技术风险是 benchmark-validity（三份报告均提出）；R1 强调化学 requirement 真实有效，R2 强调模板与组件混杂，R3 强调这些限制如何影响指标解释。

研究最值得推进的方向是：**证据已识别且被保留之后，如何判断它满足的是哪条化学条件。** 当前 r1 支持完整配置的能力—成本观察，也暴露语义边界；并未证明一种新机制已经解决化学安全。

## 昨日 LLM 调研如何纳入

| 主题 | 本轮读到的一手位置 | 写入方式与限制 |
|---|---|---|
| 弃答与 reasoning tuning | [AbstentionBench](https://arxiv.org/html/2506.09038v1)，§3.3、§4.3、Fig. 6 | 对比具体模型与其 instruction-tuned baseline；不归因 Sol/Terra/Luna 的训练 |
| 提示格式导致弃答 | [Ling et al. 当前全文](https://arxiv.org/html/2507.16199)，v7（2026-09-07），§4.1.3–4.1.4 | 三态选项恒定不能排除模板伪影；J 与直接配对差都要保留。注意 v1 仍是旧标题 WakenLLM，引用内容应固定 v7 |
| evidence attribution | [Deceptive Grounding](https://arxiv.org/html/2607.09349v1)，§3、§5.4 | 临床实体归属与本文数量/条件缺失是类比，不是同一机制复现 |
| 去相关与互补性 | [Decorrelation Is Not Complementarity](https://arxiv.org/html/2608.16190v1)，§3.7 | 外部 code-monitoring 任务的样本外选择结果；不能推广为所有 committee 无效 |
| 内部置信和 refusal representation | 现有已引文献及昨日调查 | 作为开放权重干预方向；未访问托管模型的内部状态，不增加因果断言 |
| 上下文长度 | [EMNLP Findings 原文入口](https://aclanthology.org/2025.findings-emnlp.1264/) 与本地 padded/thinned 记录 | 暂不增加正式 r1 数字。旧记录存在不同总体、不同计数口径及记录数/长度共同变化；需要复算原始对照后才能把具体幅度升入正文 |

文献补充不等于全文、元数据和结论的全量复核。本轮 source ledger 仅更新实际查阅的四项定位，不声称全部引用已重新验证。

## 可选后续研究（未执行，不作为完成本稿逻辑的前提）

1. **先验证任务效度。** 使用新的 source-paper mothers，统一三态的资源模板，盲法审查 pivot、单位、浓度定义及 requirement-to-resource 对应。若仅靠表面规则仍能分开类别，先修评估集，不比较新 router 性能。
2. **再隔离 H3 的组件作用。** 固定同一模型配置、packet 和调用预算，分别改变状态保留、二次验证与 scope check。比较配对 BTA、两类错误、覆盖率及资源，按 mother 而非重复调用计算不确定性。
3. **再问 LLM 的机制问题。** 先做标签/措辞控制；只有确需解释内部置信时再用开放权重模型干预。若改字就改变主要效应，应先解释 prompt dependence，不能用内部机制叙事掩盖。

当前论文可以围绕已有数据完成：三态问题 → 架构错误方向 → H3 完整配置的改善及语义边界。以上仅是将来扩展机制主张的路径，不要求本轮追加实验。不要在本轮六个已知错例上调出新结果后仍称其为 untouched held-out；它们现在是诊断依据。

## 本轮实际交付

英文修订已写回主文 Methods、Results、Discussion、Introduction 和 Conclusions。平台图移至 SI Figure S1；S4 包含全部六个误放输入及 linked requirements。新增 `scripts/build_jcim_case_audit.py` 可从冻结记录重建该追溯，未修改正式实验数据、标签、prompt 或 H3 运行逻辑。

本轮没有完成新的化学家验证、组件消融或模型实验；这些不会因文字修订而自动成立。可以按上述 concern ID 继续逐项推进。

最终核对：主文 28 页，SI 25 页；manuscript audit PASS，两份编译日志无 overfull hbox 或未定义引用。已目视检查方法、化学讨论、结论、SI Figure S1 和 Table S2 页面。六条输入追溯均对应冻结记录；PR #39/#44 的正式结果、逐运行表和 J 分析文件与合入版本完全一致。
