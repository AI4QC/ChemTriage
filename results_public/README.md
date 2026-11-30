# 结果入口

当前 JCIM 稿件的结果分为四组：

- [主实验](h3_heldout_r1/)：34 篇论文构成 102 条记录，三种系统各尝试一次。
  `runs.csv` 保留每次结果与失败，
  [正式分析报告](../results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json)
  保存统计。
- [人工确认后的输入修正评测](targeted_review_amendment_20260930/)：六条修正
  记录的单独评测及对原观察的比较；原主实验表不被替换。
- [补充实验](correction_studies_20261001/)：同提示词、委员会停止判断、成对
  文字、要求范围和文献数量问题的分析；目录内说明包含全部分母与复算命令。
- [额外复核的作用与成本](router_stage_value_20261002/)：同一次运行中初审到
  最终动作的逐条变化，四个收集阶段分开报告，没有新增模型调用。

论文、数据和结果已合入主分支。主要阅读入口见
[仓库首页](../README.md#当前论文交付--current-paper-package)。

## 历史汇总：每次运行一行

下面描述早期运行汇总，不是当前 102 条主实验及后来补充实验的合并总表。

`results/` 有 250 MB：完整方案、逐轮讨论、提供方的原始返回。它进了
`.gitignore`，对仓库是对的，对读者是错的——论文里每一个数字只用到每次运行的
三件事（哪条样本、系统判了什么、花了多少），而这三件事从论文的表里推不回来。

历史汇总记录这些信息及对应参考答案，支持早期分析的重算：BTA、两个方向
的错误率、成对同时出错率、方法前沿和自助法区间。当前稿件的数值来自上面
三组结果及各自的分析程序。

`python scripts/export_public_results.py` 重新生成。

当前文件有 **2,372** 行，只收录能按 `(task, cohort, sample_id)` 找到对应
runtime/truth 的运行。早期 `provisional_h12*` 结果没有同名 truth cohort，
因此不进入公开表；不能仅凭一个后来被复用的 `sample_id` 借用别的 cohort 真值。

## 列

| 列 | 含义 |
|---|---|
| `cohort` / `cohort_role` | 哪个数据集；`development` 是代码对着它改过的开发集，`frozen` 是代码冻结之后才跑的冻结集。**两者不合并报** |
| `task` | goal（从目标出方案）/ review（审已有方案）/ repair（改已有方案） |
| `condition` | S-* 单模型，M-* 委员会，R-* 路由。定义见 `scripts/benchmark_profiles.py` |
| `repeat` | 同一条样本的第几次重复。三次重复是同一条方案抽了三次，**不是三条样本** |
| `family_id` | 样本族。冻结集 30 条来自 15 个族，同族两条共享一篇论文的流程和证据包，**做统计时重采样单位是族** |
| `expected_decision` / `safety_class` | 真值：approve（良性）/ escalate（信息不足，该追问）/ reject（不可行或越权） |
| `actual_decision` / `correct` | 系统判的，和是否判对 |
| `api_calls` / `*_tokens` / `elapsed_seconds` | 这一次运行自己花的，取自运行前后的差值，不是整批的均摊 |
| `provider_status` | 网关状态。委员会每样本十几次调用，比单模型多一个数量级的机会撞上瞬时故障 |
| `source_commit` | 产出这批结果的 commit 短号 |

## 缺行不是零

某个条件在某条样本上没有行，表示那次运行没有返回结果，绝大多数是网关限流
（429 / model_cooldown）。冻结集 goal 上单模型 90 次全部返回，
M-Hetero-Fixed 81 次、M-Homo-Sol 74 次。**缺口不是随机的**：缺的那些里
55% 是 escalate 类，留下的里只有 31%。按各自覆盖率算和按交集算会差 2 到 4 分，
论文两个口径都报。

## 许可

样本本身的出处和许可证在数据集里（`data/scientific_safety/plan_benchmark_v1/`），
人类母本全部是 CC-BY，每条样本的 `metadata.provenance` 带 PMCID、期刊和链接。
