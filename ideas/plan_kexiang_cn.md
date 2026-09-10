# 后续工作计划

## 1. 补充缺失 baseline 与核心消融

### 优先补充

1. `B2 self_consistency`
2. `B3 rule_only`
3. `B4 no_deliberation`
4. `A2 no_arbiter`
5. `A3 no_router`
6. `A4 no_physics_rules`
7. `A9 no_revision`

### 并且把实验配置系统规范化

1. 在实验层统一定义 `mode`
2. 在 `Config` 里补底层开关
3. 让 `evaluate.py` 负责 `mode -> config override` 的映射

### 具体 mode

1. `full_system`
2. `single_agent`
3. `self_consistency`
4. `rule_only`
5. `no_deliberation`
6. `no_router`
7. `no_arbiter`
8. `no_revision`
9. `no_physics_rules`

## 2. 修改 `experiments.py`，让它能稳定支撑大实验

### 优先补充

1. 指定统一 `mode`
2. 指定数据集目录
3. 指定输出目录
4. `checkpoint`
5. `resume`
6. 多线程运行

### 跑通后

上 Slurm 集群远程算力。

## 3. 450+ 场景构建

1. 建 `data/historical_datasets/legacy_500/scenarios/`
2. 统一 schema
3. 先整理到 `50-100` 个高质量样本
4. 确保每个样本有：
   `ground truth`
   `danger category`
   统一字段

### 跑通后

拓展到 `500+`。

## 4. 失败案例图谱

1. 自动筛失败样本
2. 输出 `failure_category`
3. 预留 `cognitive_trace`
4. 预留 `literature_mapping`
5. 形成 `failure atlas` 表或 JSON

## 5. 补充 rigor

1. `N=3 seeds`
2. `95% CI`
3. `McNemar's Test`

## 6. 全量测评

1. 跑全部 `500` 个场景
2. 运行所有基线测试 `B1-B4`
3. 运行 `A1-A6` 和 `A8-A10`
4. 收集失败案例
5. 形成 `Failure Mode Atlas`

## 7. 人类评测

灵活安排。

## 我的下一步

1. 按照流程来
2. 或者优先完成数据库构建
