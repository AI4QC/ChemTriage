# Hard reasoning 30 v1

本目录只是 30 条高难度端到端样本的统一索引，不复制 Runtime、Truth、母本或来源文件。

三批正式数据集：

- `hard_compositional_pairs_10_v1`：`PB1-GOAL-076`～`PB1-GOAL-085`
- `hard_compositional_pairs_10_v2`：`PB1-GOAL-086`～`PB1-GOAL-095`
- `hard_adversarial_reasoning_10_v3`：`PB1-GOAL-096`～`PB1-GOAL-105`

共 30 条 `goal_to_terminal` 样本，复用 `mothers/hard_100_v1.jsonl` 中 15 条不同母本。精确的样本—母本—来源路径见各批 `sample_to_mother_source_map.jsonl`，跨批汇总见本目录的 `cohort_manifest.json`。

每一批均独立保存：

- 公开输入：`runtime/goal_to_terminal/<dataset>.jsonl`
- 私有答案：`truth/goal_to_terminal/<dataset>.truth.jsonl`
- 构建规格和映射：`materials/<dataset>/`
- 验证与冻结哈希：`audit/<dataset>/`
- 来源引用：`data/sources/<dataset>/source_reference_manifest.json`

详细的难度升级、真实 API 结果和问题复盘见 `ideas/HARD_REASONING_30_UPGRADES_TEST_RESULTS_20260814.md`。
