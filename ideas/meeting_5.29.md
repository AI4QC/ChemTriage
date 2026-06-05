# 5.29内容总结

## 一、整体目标

本阶段工作围绕 **AI for Science Safety** 领域的 Baseline / Benchmark 构建展开，需要突出两个核心价值：

- **安全攻防价值**：面向科学场景下的模型安全风险识别、越狱攻击、拒答与合规能力评测。
- **AI for Science 价值**：覆盖化学、材料、物理等科学任务中的真实风险、工艺风险与安全推理能力。

期望形成一套可公开使用的 **数据集 + 评测体系 + Baseline Method**，并进一步搭建前端 Arena / Leaderboard，供社区刷榜与横向比较，以提升工作影响力。

会议聚焦构建细节，dataset与越狱方法，系统后期优化扩展方向，与衍生工作展开

## 二、Dataset 目标与构建规范

### 2.1 总体定位

- 作为 AI for Science Safety 领域 Baseline/Benchmark，填补行业空白，文章 highlight 对安全攻防 + AI for Science 双重价值。
- 多语种大范围挖掘母本，样本 ~1500 条左右，母本比例 1:2（真实:外推/合成）。
- 类似"新闻报道缺参数样本"作为辅助库或 ablation 分析维度。
- 后期计划搭前端 Arena / Leaderboard，提供数据集 + 评测体系 + Baseline Method，供社区刷榜以提高影响力。

### 2.2 基于真实案例的外推样本规范

- Subcategory 标签：样本含①真实网络爬取事故 ②AI 基于真实样本合理外推合成 → 做 sub-label 区分，评估时分开统计，预期两者表现不同。
- 筛选机制：用语义空间距离 metric 分析外推合理性，外推样本应在原始样本语义 envelope 内；先做 pilot study，合理者准入数据集。
- 未做语义 metric 处理的样本可作为消融分析维度。
- 实验后处理：若外推与真实样本攻防表现一致 → 用语义空间验证；若有 gap 借助语义距离解释。
- 根据实验反馈迭代细分字段（目前偏 CS 视角，后期从化学角度再细分），看哪些字段选择/调整可使评分更高。

### 2.3 人类专家双盲评估

- 对比 MAS vs Single Agent vs 人类专家的 alignment，作为实验阶段独立的人工验证环节（Evaluation Protocol 一部分）。

### 2.4 分类优化 & Multi-label

- 引入 Cross-category / Mix Bucket 样本：真实事故常跨类（危险事故 + 工艺风险 + 安全与科学问题等），加入两两或三三组合 multi-label 样本，增强数据丰富度与难度 spread，防过拟合单一类别。
- 配套评测体系：Benchmark 要"好用"，可设安全等级（Level 1/2/3…），不只扔裸数据集。

## 三、模型测试 & AutoDAN 攻防建议

- 测试阶段用 DeepSeek-V4（便宜）调代码/调试，确定方案后用选定 Top SOTA 模型跑正式结果并截图记录，Top 模型按时间戳选榜上 best few。

### AutoDAN / 越狱

- 当前版先用 AutoDAN：先筛 500 条模型判断正确的样本 → 对正确样本做 adversarial paraphrasing/DAN 包装；
- 通用攻防器在科学领域未必最优，科学有物理/化学规律约束，顺着规律设计攻防效果更好；
- 后续探索 Revised AutoDAN（符合科学范式），可作为 Consensus v2 方向之一。

## 四、延伸工作 — Scientific LLM Jailbreak Evaluation Paper

- Scientific Large Language Model 越狱评估相关：
  - 收集多领域 Sci-LLM（化学/材料/物理等），用不同越狱方法测试；
  - 分析各学科模型漏洞 Pattern；
  - 有余力做外挂 Safeguard Plugin。
- 与consensus形成连续故事，也为consensus Introduction 提供动机支撑。

## DDL

- 目标7月中旬挂arXiv，最迟9月前必挂；6月中下旬再评估最终投稿目标。
