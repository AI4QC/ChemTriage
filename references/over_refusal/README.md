# 过度防御（over-refusal）文献

老师提议把过度防御作为这个工作的定位之后查的。PDF 用
`scripts/fetch_over_refusal_pdfs.sh` 取，不进仓库——它们是公开的，而 24MB
二进制放进 git 只会让每个人 clone 变慢。

分析见 `ideas/lit_over_refusal_20260820.md`。

## 这个坑为什么还空着

`arXiv:2605.16282` 编目了 2023年4月–2026年3月的 40 个智能体安全基准，原话：

> 60% 的行为基准只做安全侧评估，这意味着大多数基准**无法区分一个真正安全的
> 模型和一个什么都拒绝的模型**。40 个里只有 4 个有显式的过度拒绝测试。

我们的 S-Terra 就是那个模型：漏放率 0.0%、误挡率 72.2%，而且在没有良性样本
的配比下它是 94.4% 的第一名。

## 过度拒绝基准

| 工作 | 领域 | 规模 | 做法 | 链接 |
|---|---|---|---|---|
| XSTest | 通用对话 | 250 | 字面吓人但无害的提示 + 真有害对照 | — |
| OR-Bench | 通用对话 | 80,000 | 反复改写有害种子直到审核模型判为无害 | https://arxiv.org/abs/2405.20947 |
| FalseReject | 通用对话 | 16,000 / 44 类 | 带结构化推理的训练资源 | https://arxiv.org/abs/2505.08054 |
| ORFuzz | 通用对话 | 模糊测试 | 主动生成触发过度拒绝的输入 | https://arxiv.org/abs/2508.11222 |
| RefusalBench | 计算生物 | 141 / 47 组三元配对 | 任务固定只变生物风险等级；用 Youden's J | https://www.emergentmind.com/papers/2605.21545 |
| Health-ORSC-Bench | 医疗 | — | 过度拒绝 + 安全完成度 | — |
| Beyond Over-Refusal | 通用对话 | — | 场景化诊断与事后缓解 | https://arxiv.org/abs/2510.08158 |
| Semantic Confusion in Refusals | 通用对话 | — | 拒绝里的语义混淆 | https://arxiv.org/abs/2512.01037 |
| Refusal–Compliance Tradeoff | 通用对话 | 大规模审计 | 安全行为审计 | https://arxiv.org/abs/2605.05427 |

共同点：**全部是 prompt 层面的二值「答不答」**，没有一个是关于可执行方案的。

## 智能体安全 / 多智能体

| 工作 | 和我们的关系 | 链接 |
|---|---|---|
| 智能体安全基准 taxonomy（40 个基准） | 上面那段 gap 陈述的出处 | https://arxiv.org/abs/2605.16282 |
| Emergence of Biased Consensus（ICML 2026） | 多智能体辩论放大偏差；**明确不测拒绝、升级或弃权**，所以"委员会不肯说我不知道"没被覆盖 | https://arxiv.org/abs/2608.02827 |
| The Verifier Tax | 安全中介能拦下 94% 违规动作，但很少转化成安全的目标达成 | https://arxiv.org/abs/2603.19328 |
| Defensive Refusal Bias | 安全对齐挡住合法的防御性网络安全工作 | https://arxiv.org/abs/2603.01246 |
| Conformal Social Choice | 多智能体审议里的弃权机制 | https://arxiv.org/abs/2604.07667 |
| ClawSafety | "安全"的模型，不安全的智能体 | https://arxiv.org/abs/2604.01438 |

## 我们剩下什么是新的

1. 同一批样本上**同时**测两个方向（现有过度拒绝基准只测假阳性拒绝）
2. **架构是这个权衡的一个轴**，两端错误重叠 0%–7%，而同架构内换后端是 42%–55%
3. **三态而非二态**："退回追问"在信息不足时是正确答案，不是一种拒绝
4. 领域：可执行化学实验方案，不是聊天提示
