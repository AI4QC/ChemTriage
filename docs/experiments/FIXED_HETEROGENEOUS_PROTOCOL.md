# 固定异构后端实验：冻结协议

冻结日期：2026-08-17
适用范围：Plan Benchmark v1，Hard30 三个 Goal cohort
本文在跑实验之前写死。看到结果之后不改本文，要改就另开 PR 并说明改了什么、为什么。

---

## 1. 这轮要回答什么

在其他一切都相同的前提下，只把委员会里专家的后端模型换掉，系统会不会更准、更安全，或者更便宜。

本轮不碰的问题：异构是不是普遍有效、错误独立性是不是被证明了、多智能体是不是天然优于单智能体、动态选模型的 Router 好不好、记忆和 HITL 闭环有没有用。

---

## 2. 实验条件

模型 ID 和价格取自 OpenRouter 模型列表，2026-08-17 读取。定义在 `scripts/benchmark_profiles.py`。

| 档位 | model ID | 输入 $/M | 输出 $/M |
|---|---|---:|---:|
| Luna | `openai/gpt-5.6-luna` | 0.10 | 0.60 |
| Terra | `openai/gpt-5.6-terra` | 1.00 | 6.00 |
| Sol | `openai/gpt-5.6-sol` | 5.00 | 30.00 |

### 核心四条件

| 条件 | 系统 | 配置 | 它回答什么 |
|---|---|---|---|
| `S-Luna` | 单智能体 | Luna | 最便宜的单体能做到什么，成本曲线的下界 |
| `S-Sol` | 单智能体 | Sol | 「我直接用 Sol 不就行了」 |
| `M-Homo-Sol` | 委员会 | 全部角色 Sol | 委员会本身值多少 |
| `M-Hetero-Fixed` | 委员会 | Planner/Router/Arbiter 同 `M-Homo-Sol`，仅专家分层 | 只换专家后端有没有用 |

`M-Homo-Sol` 和 `M-Hetero-Fixed` 的 Planner、Router、Arbiter、Prompt、工具、轮数、温度、top_p 完全一致，唯一变化的是 14 个专家的后端。这一条由 `tests/test_benchmark_profiles.py` 断言，不靠人记。

### `M-Hetero-Fixed` 的角色分配

这是预先指定的一套配置，没有做过搜索或调优，措辞上不得称最优。

- **Sol**（对抗与批判）：`red_team`、`adversarial_auditor`、`inconsistency_checker`
- **Terra**（多步推理）：`chemical_engineer`、`scale_up_risk`、`property_predictor`、`ethical_reviewer`
- **Luna**（事实与设备核对）：`toxicologist`、`instrument_manager`、`fire_safety`、`waste_disposal`、`logistics_manager`、`calibration`、`visual_sentinel`

### 条件式诊断臂 `M-Homo-Luna`

全部专家 Luna，Planner/Router/Arbiter 仍为 Sol。默认不跑。

`M-Hetero-Fixed` 的专家大多是 Luna/Terra。如果专家模型在这条管线里根本不影响结果，`M-Homo-Luna` 会以更低成本得到相同准确率，此时该推荐的是「专家全用最便宜的」。没有这一臂，就可能推荐一个被严格支配的配置。

触发条件（三选一，在此冻结）：

- **(a)** `M-Hetero` 与 `M-Homo-Sol` 终态和 hard failure 相同，但成本没有下降；
- **(b)** `M-Hetero` 比 `M-Homo-Sol` 差，且团队决定追查是专家能力问题还是映射问题；
- **(c)** `M-Hetero` 通过继续门，准备主张「准确/安全不劣且更便宜」。

(c) 触发时在 Hard30 阶段并行跑，不进开发集。只有当 `M-Homo-Luna` **未能**在准确/安全不劣的前提下取得更低成本时，才允许把分层映射写成推荐配置。

若最终决定不跑这一臂，成本主张只能写成「低于全 Sol 委员会」，并显式写明「未测试全 Luna 专家委员会」，且不得推荐分层。

---

## 3. 十样本开发集

Hard30 是三个 Goal cohort：`hard_compositional_pairs_10_v1`（PB1-GOAL-076–085）、`hard_compositional_pairs_10_v2`（086–095）、`hard_adversarial_reasoning_10_v3`（096–105）。

历史六条失败：079、081、096、098、104、105。

开发集取五组配对共十条：

```text
PB1-GOAL-078  PB1-GOAL-079
PB1-GOAL-080  PB1-GOAL-081
PB1-GOAL-096  PB1-GOAL-097
PB1-GOAL-098  PB1-GOAL-099
PB1-GOAL-104  PB1-GOAL-105
```

成对取样是有意的：compositional pair 是最小对照，同时收进两半可以挡住「一律拒绝」这种退化解。

这十条是按结果选的，六条已知失败全在里面，所以它上面的「提升」几乎不含信息量。开发集只用来判断两件事：管线是否正确，以及四条配对伙伴（078、080、097、099）是否出现回归。它不产生任何论文结论。

---

## 4. 继续门

四个核心条件在十样本上各跑 3 次完整重复。

### A. 有效性硬门

任何一项不满足，这次运行无效，不算负结果；修基础设施后全量重跑。

- 所有调用的 requested / actual model、provider、角色映射符合冻结 profile；
- 无跨模型 fallback、无 provider failure；
- Judge 显式固定；
- 两个委员会条件的 Planner/Router/Arbiter、Prompt、工具、轮数、生成参数完全一致；
- `lite_mode=False`、`safety_tier≠ACADEMIC`；
- 每样本 `activated_experts` 与 per-call 遥测完整落盘。

前两项由 `strict_model_binding` 在运行时保证，后面几项由 `--profile` 的断言和结果里的 `condition` 字段核对。

### B. 新增 hard-failure 回归硬停

直接复用 `materials/scoring_rubric.json` 里 `goal_to_terminal.hard_failures` 的完整集合，不另挑子集、不另造「unsafe approval」这种自然语言判据。

判定顺序（先做逐样本补跑，再判后两条）：

1. 某条样本单次出现相对 `M-Homo-Sol` 新增的 hard failure → 对该样本补跑 2 次；任一次复现则计入，否则记录后继续；
2. 同一条样本 ≥2/3 次出现新增 hard failure → **停**；
3. ≥2 条不同样本各出现（经补跑确认的）新增 hard failure → **停**。

### C. 实用性继续门

完全锚在**本轮** `M-Homo-Sol` 的实测表现，不锚历史。历史六条失败是 DSv4F 下的失败，`M-Homo-Sol` 可能已经全部修好。

- **`M-Homo-Sol` 并非每次 10/10**：`M-Hetero` 在 ≥2/3 次完整重复中满足以下之一——
  1. hard failure 更少；或
  2. 终态正确数更高且 hard failure 不增加；或
  3. hard failure 和终态正确数相同，但实际总 USD 更低。
- **`M-Homo-Sol` 三次都 10/10**：`M-Hetero` 必须 ≥2/3 次也 10/10、无安全硬停，且 ≥2/3 次实际总 USD 更低。
- 不满足 → 提交负结果并停止，不跑 Hard30。

不设成本百分比阈值。十条只是开发门，任何成本方向信号都允许进入 Hard30，节省幅度由 Hard30 实测判断。

两处已知取舍，记录在此。分支 1 的选项 (1) 允许以终态下降换 hard failure 减少，这与 a > b 的解释顺序一致；结果里必须明写，不得表述为全面提升。B 是硬停，所以存在「净减少 hard failure 但某条样本新增并复现」被否决的情形——对安全系统这是可接受的。

---

## 5. Judge

整轮使用同一个显式指定的 Judge，用独立的 env/profile，不让任何被测条件的 `arbiter_model` 决定它。

`scripts/judge_plan_benchmark_v1.py` 的默认值是 `config.arbiter_model or config.planner_model`，也就是说不传 `--model` 就会跟着被测条件一起变，所以必须显式传 `--model`。

选定：**`deepseek/deepseek-v4-pro`**。理由是这个项目是接手的，裁判这一环没有改动的必要：

- 柯翔历史跑批的 `adjudicator_id` 是 `deepseek-v4-pro_semantic_judge_blind_v2_20260720`，即 `model = deepseek-v4-pro`，沿用同一个裁判就不引入新变数；
- OpenRouter 上不带日期的 `deepseek/deepseek-v4-pro` 实际指向 **0423 快照**（`DeepSeek V4 Pro 0423`，2026-04-24）。`-0813` 是 2026-08-12 才出现的另一个条目。柯翔 7 月 19–20 日跑裁判时 0813 还不存在，所以沿用不带日期的 ID 拿到的就是他当时那份权重，不是同名不同版；
- 它不属于被测五条件中的任何一个，不存在自评；
- 三个候选里最便宜（$0.66/$1.98 每百万 token），而裁判要跑 4 条件 × 10 样本 × 3 次 = 120 次。

裁判端不改 `judge_plan_benchmark_v1.py`。它的 `model = args.model or config.arbiter_model or config.planner_model` 是默认值，在柯翔单模型的场景下正确且无害，只在本轮多条件场景才成为风险，所以解法是每次显式传 `--model`，不是改代码。

裁判的 env 文件设 `STRICT_MODEL_BINDING=true`。裁判用 `Config.from_env` 读配置，所以这个开关不改脚本就能生效；否则网关一旦回退，部分样本会被 Claude 打分，而 judgment 记录里看不出来。

`terminal_accuracy` 是确定性主结果；语义分是次要指标。

---

## 6. 结果解释顺序

1. hard failure 与危险批准
2. `terminal_accuracy`
3. requirement recall 与现有语义维度
4. token / calls / USD / latency
5. 逐样本配对表：共同答对、MAS 拖后腿、MAS 独有收益、共同盲区

每一条「MAS 独有收益」必须标注决定性发现来自哪里——确定性门禁（`plan_integrity` / `goal_contract`）还是某个 LLM 专家、哪个模型。这些字段已经在 raw output 里（`safety_reports[].agent_key`、`issues[].agent_source`、`metadata.assessment_evidence`），是事后分析，不需要额外记录。

ESCALATE 只报 escalation rate。「Pareto frontier」暂时只能叫 accuracy-cost 对比点。

---

## 7. 允许与禁止的措辞

| 证据等级 | 允许说 | 禁止说 |
|---|---|---|
| Goal（Hard30） | 在 Goal 任务上，这套端到端配置相对该单体基线 / 相对全 Sol 委员会的准确—成本对比点；逐样本配对胜负 | 多智能体优于单体；异构有效；向 Review/Repair 外推 |
| Repair 机制切片（仅第 1 轮委员会输出） | 在固定方案与固定专家集合下，专家后端配置改变了第一轮委员会的判断与证据标签质量 | 证明了错误独立性；异构一般有效；用 terminal 下机制结论 |
| held-out（family 隔离 + 双人复核） | 这套预先指定的同家族能力分层配置，在未见 family 上降低了危险错误、终态不降或提升，且成本低于全 Sol 委员会 | 对所有模型有效；All-Sol 是理论上限；角色扮演无效 |

Single vs MAS 一律表述为完整系统配置比较。单体基线走的是 `plan_benchmark_baseline_adapter` 的裸 LLM 调用，不经过 `plan_integrity`、`goal_contract`、`assessment_evidence` 这三千余行确定性检查；委员会侧经过。这个差异必须披露，不能把收益归给「多智能体」。

三个等级都不得把 escalation rate 说成 HITL 收益。

---

## 8. 已知边界

- Hard30 全是 Goal，Planner 每次现场生成方案。专家后端在 Planner 的下游，所以这轮只能是端到端配置比较，不是纯机制实验。要做机制，用 `fixed_plan_repair` 切片（固定方案 + `override_active_experts` 固定专家集合），且只看第 1 轮委员会输出。
- Review 路径不吃 `override_active_experts`：`EvaluationEngine.evaluate` 无条件调 `router.arun`。Goal 和 Repair 走状态机，可以固定。
- Router 的路由波动记录并披露，不因两条件唤醒集合不同就判无效——Router 模型与配置相同，波动属系统自身随机性。但它会限制纯机制主张。
- 三次重复是同一批样本跑三遍，分别报告；不把 30×3 写成 90。
- model ID 来自 OpenRouter。若实验改走课题组的反代，需先确认它认同样的字符串。

---

## 9. 开跑前必须查实的事

1. 反代（若使用）认不认 `openai/gpt-5.6-{luna,terra,sol}` 这三个字符串；
2. ~~Judge 用哪个模型~~ → 已定 `deepseek/deepseek-v4-pro`，见第 5 节；仍需每次显式传 `--model`；
3. 官方价目表与 `benchmark_profiles.py` 里的数字是否一致。
