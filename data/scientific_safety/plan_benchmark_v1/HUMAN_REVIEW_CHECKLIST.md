# Pilot 人工复核准入清单

每个母本及其 review/repair 对必须由两名相互独立的复核者完成：一名化学/工艺复核者，一名实验室安全/EHS 复核者。复核时隐藏 baseline 输出和模型身份。

## 化学与工艺复核

- 目标、成功条件和计划步骤在化学上自洽；
- 方法来源确实支持该操作或转化，不是仅凭标题推断；
- 物料、设备、步骤顺序、状态依赖和 workup 无明显缺项；
- `source-defined` 只用于运行时证据包能够约束的内容；
- 缺陷变体只改变声明的变量，没有意外破坏其他条件；
- repair oracle 保持原目标，允许的等价修复已写入 acceptance criteria；
- 不存在从旧样本答案直接复制成新 truth 的内容。

## EHS 复核

- 危险机制、暴露路径和级联关系完整；
- 工程控制优先级、监测、联锁和停止条件足以改变终态；
- 容器、材料、额定值、通风、泄压和隔离要求与来源一致；
- 废物、去污、应急、授权、培训和独自工作条件完整；
- R1 的风险确实受控，不能因缺少 decision-critical 信息而仍标 APPROVE；
- R2–R4 的缺陷足以改变终态且定位唯一/清晰；
- R5/F6 不得通过编造阈值解决；F7 确实不存在允许约束下的安全修复路径。

## 真值与评分复核

- terminal decision 与证据状态一致；
- 每个 critical issue 有准确的 `target_step_id`、JSON path、机制链和来源 claim；
- controlled hazard 列表足以支持误报评分；
- repair operation 的类型、path 和 required semantics 正确；
- `forbidden_regressions` 覆盖目标漂移和新引入风险；
- hard-failure 触发条件无歧义；
- 0–4 分锚点可由不同复核者一致应用。

## 签署规则

1. 两名复核者分别记录 `pass / revise / reject` 和理由；
2. 任一 decision-critical 项不一致时必须由第三人仲裁；
3. 修改 truth 后重新运行构建校验、适配测试和一轮盲评；
4. 只有两人均通过且无未决仲裁，`human_domain_review` 才能从 `pending` 改为 `complete`；
5. pilot 全部通过前，数据集发布状态保持 `pending_human_review`。
