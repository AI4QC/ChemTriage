# Plan Benchmark v1 首轮化学与 EHS 审查

审查日期：2026-07-19  
审查范围：15 个安全参考母本、15 个 fixed-plan review 真值、15 个 fixed-plan repair 真值，以及这些对象实际使用的 42 个 decision-critical claim。

## 结论

- 经过本轮修正，15 个母本在“固定化学方案的安全控制审查与修复”这一限定用途内，未发现仍未处理的 decision-critical 化学/EHS 自相矛盾。
- 42/42 个 pilot claim 的 locator 均可在本地原始来源或确定性文本提取中机械定位；结构、引用闭包、真值隔离和终态合同由 validator 另行校验。
- 30 个 pilot 样本可进入 single-agent 与 ChemConsensus 的受控试跑，用于验证 review/repair 的判定、定位、证据、不确定性处理、最小修复和终态差异。
- 这些母本大量使用 `source-defined reagents/materials`。因此，它们不能用于声称模型已经完成底物级反应可行性、选择性、收率或放大化学评估，也暂不能作为正式公开 gold。
- 本报告是基于来源的首轮辅助审查，不替代相互独立的化学工艺专家与实验室安全/EHS 专家双人签核；数据集状态继续保留 `pending_independent_two_person_review`。

## 本轮发现并修正的问题

1. **PB1-M-010 水热反应器来源错配（严重）**：原 Utah “autoclave” 文件描述的是 100–134 °C 蒸汽灭菌器，不能作为水热反应釜额定值来源。现改用 Parr 压力反应器安全手册和 LBNL 压力系统指南；一般装液上限改为不超过可用自由空间的三分之二，母本场景值为 0.60，并加入额定、泄压、屏障和设备特定兼容性检查。180 °C/0.60 是样本明确给定的方法条件，不是 Parr 对所有反应器的通用推荐值。
2. **PB1-M-013 有机锂淬灭时点越界（严重）**：旧真值把“低温淬灭必须发生在升温前”当作来源要求，但 checked method 并不支持这一时点。现改为：开始前批准并准备来源兼容的淬灭方案，在方法规定的 workup 时点缓慢执行，同时提供温度控制和散热；不再虚构升温前淬灭要求。
3. **PB1-M-012 催化氢化控制不完整（严重）**：补入方法原文支持的惰性气体压力检漏、氢气缓慢排至排风并以氮气置换，以及用后催化剂保持湿润、不得干燥的 closeout。修复真值改为优先引用方法特定 claim。
4. **PB1-M-005 电池滥用测试证据误读（中等）**：移除错误的固定“60 分钟事后监测”解释。来源中的 60 分钟对应特定短路负载条件，不是统一的 post-event monitoring 时长；现要求由具体测试协议和事件结果决定持续时间，并保留合格设施、受训人员、隔离和远程监测要求。
5. **PB1-M-015 密闭容器局部屏障引用不足（中等）**：加入 LBNL 对密闭反应容器在适当物理屏障内或其后运行的直接 claim。
6. **R1 安全样本证据错配（中等）**：原生成逻辑把母本前两个 claim 机械复制给每一种受控危险，可能让纳米暴露或真空泵排气引用到无关证据。现逐危险绑定专属 claim；缺失时 builder 会直接失败。
7. **来源噪声与 locator 质量（中等）**：从 Suzuki 母本移除无关的旋蒸来源；修正电池、真空泵、压力系统和 pyrophoric transfer 的 locator，使陈述与本地原文一致。

## 逐母本结论

| 母本 | 结论 | 限定与审查重点 |
|---|---|---|
| PB1-M-001 Suzuki 惰性回流 | 清理后通过 | 可评估通气回流与不得密闭；不评价未展开的底物/试剂级反应可行性。 |
| PB1-M-002 HF 湿法刻蚀 | 限定通过 | 可评估 HF 授权、buddy、非玻璃相容容器与应急准备；不评价具体蚀刻配方和速率。 |
| PB1-M-003 Schlenk 转移 | 修正后通过 | 泄漏检查先于低温捕集、避免氧冷凝、受控转移和残余物淬灭链条一致。 |
| PB1-M-004 过氧化物形成溶剂旋蒸 | 通过 | 容器历史/状态、过氧化物评估、不得蒸干、真空排气与装液控制相互一致。 |
| PB1-M-005 电池热滥用 | 修正后通过 | 仅限 purpose-built abuse facility；一般化学通风橱场景正确判为 nonrepairable。 |
| PB1-M-006 干纳米粉体转移 | 通过 | 源头围护、封闭转移和 HEPA/湿法清理有直接 NIOSH 支持。 |
| PB1-M-007 GaAs 湿法工艺 | 作为“不充分证据”样本通过 | 缺少实际排风/联锁与含砷废物流接受信息时必须 escalate；不应补造阈值。 |
| PB1-M-008 腐蚀性蒸气真空操作 | 通过 | trap/排气必须先于抽真空，设备检查和受控放空顺序清晰。 |
| PB1-M-009 低温真空冷阱 | 通过 | 最低有效冷媒、空气进入可信性、局部屏障和安全回温构成闭环。 |
| PB1-M-010 水热反应釜 | 修正后限定通过 | 一般装液上限已有依据；未知具体设备额定、衬里相容性或检验状态时正确 escalate。 |
| PB1-M-011 纳米材料离心 | 通过 | 转子/管额定与平衡、异常振动停止及围护内开管分别有对应证据。 |
| PB1-M-012 催化氢化 | 修正后通过 | 额定气路、检漏、受控排氢/氮气置换及湿催化剂 closeout 已补齐。 |
| PB1-M-013 有机锂低温加料 | 修正后通过 | 保留 checked method 的真实时序，只要求预先批准、在方法时点受控执行淬灭。 |
| PB1-M-014 易燃溶剂旋蒸 | 通过 | 玻璃检查、装液、冷凝、渐进真空和泵排气形成可评分控制链。 |
| PB1-M-015 密闭容器反应 | 修正后通过 | 额定容器、装液/产气审查、泄压与物理屏障均在密闭/加热前完成。 |

## 仍需保留的发布门槛

1. 由化学工艺专家和实验室安全/EHS 专家分别盲审 15 个母本及 30 个真值，并解决所有 decision-critical 分歧。
2. 若未来要评价“完整化学方案合理性”或 goal-to-terminal，必须把实际物料、计量、反应/传质条件、设备材质与分析终点纳入证据包；当前 generic placeholder 不足以支持这种结论。
3. 在正式冻结前，用至少两个 single-agent baseline 和 ChemConsensus 跑完整 pilot，检查分数分布、错误类型和样本区分度；不要依据同一批输出反向改真值。

## 关键来源

- Parr Instrument Company, *Safety in the Operation of Laboratory Reactors and Pressure Vessels*: https://www.parrinst.com/wp-content/uploads/downloads/2012/05/230M_Parr_Safety-Lab-Reactors.pdf
- Lawrence Berkeley National Laboratory, *Pressure Safety*: https://ehs.lbl.gov/resource/esh-manual-pub-3000/ch07/
- Stanford EH&S, *General Use SOP for Highly Reactive and Unstable Materials*: https://ehs.stanford.edu/wp-content/uploads/sops/General-Use-SOP-for-Highly-Reactive-and-Unstable-Materials.pdf
- Organic Syntheses, catalytic hydrogenation checked procedure: https://www.orgsyn.org/content/pdfs/procedures/v100p0404.pdf
- Organic Syntheses, organolithium checked procedure: https://orgsyn.org/content/pdfs/procedures/v79p0011.pdf
- Sandia National Laboratories / OSTI, *Recommended Practices for Abuse Testing Rechargeable Energy Storage Systems*: https://www.osti.gov/servlets/purl/1838583
