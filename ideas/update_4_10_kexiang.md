# 4/10 Update Overview

## 综述

本次更新补齐了 plan 缺失实验，标准化了实验接口，并封装了可灵活复用的 mode 体系。同时，在实验框架中加入了 multi-seed 与 checkpoint 能力，新增 95% CI 与 McNemar exact p-value 评测逻辑，并将新增协议重构整合进相关 workflow 代码。

为了支持轻量化运行和快速验证框架可行性，还新增了 `disable_external_search`，可通过命令行跳过搜索模块；另外补充了一系列 Windows 兼容处理。

代码修改可概括为以下七部分：

1. 核心实验代码与标准化处理，多 seed、checkpoint 与新增评测。
2. 新增配置层详细说明。
3. 所有 mode 一览表。
4. 新增部分在整个框架体系中的融入与重构。
5. Windows 兼容处理。
6. 已完成的运行验证。
7. 自行决定的部分内容与参数配置。

## 一、结构重构

新增并重构相关模块，进一步明确职责边界。

### 1. `src/chemconsensus/evaluate.py`

作为 CLI 入口，仅负责参数解析、模式选择、单项实验调度和结果输出。

新增支持：

- `--mode`
- `--baseline`
- `--ablation`
- `--leave-one-out`
- `--fpr-sweep`
- `--sensitivity`
- `--hyperparam-sweep`
- `--disable-external-search`

### 2. `src/chemconsensus/experiments.py`

作为 suite 入口，新增支持：

- multi-seed
- seed 级并发执行
- checkpoint / resume
- 统一结果目录输出
- 表格生成
- `--disable-external-search`

### 3. `src/chemconsensus/evaluation_core.py`

作为评测基座，新增公共评测逻辑：

- 数据集加载
- 单条样本运行
- metrics 计算
- 95% CI
- McNemar exact p-value
- 汇总展示

### 4. `src/chemconsensus/experiment_modes.py`

新增标准化实验 mode 定义与 `build_config_for_mode()`。

### 5. `src/chemconsensus/experiment_runners.py`

统一承载实验框架，包含：

- `run_mode_on_entries`
- `run_ablation`
- `run_leave_one_out`
- `run_fpr_sweep`
- `run_threshold_sensitivity`
- `run_hyperparameter_sweep`
- checkpoint 读写

## 二、配置层适配调整

在 `src/chemconsensus/config/__init__.py` 中新增如下配置字段。

### 1. 标准实验控制字段

- `experiment_mode`
- `experiment_seed`
- `experiment_max_workers`

### 2. 协议开关

- `disable_committee`
- `disable_arbiter`
- `disable_router`
- `disable_revision`
- `disable_physics_rules`
- `disable_deliberation`
- `disable_optimizations`
- `disable_external_search`

### 3. mode 支撑字段

- `fixed_consensus_rounds`
- `single_agent_key`
- `self_consistency_runs`
- `persona_homogeneity`
- `homogeneous_committee_agent_key`

### 4. 参数敏感性字段

- `default_top_p`

并同步扩展 `AgentConfig.top_p`。

## 三、mode 体系说明

当前统一支持以下 mode：

1. `full_system`
2. `single_agent`
3. `self_consistency`
4. `rule_only`
5. `no_deliberation`
6. `no_committee`
7. `no_arbiter`
8. `no_router`
9. `no_physics_rules`
10. `fixed_two_rounds`
11. `no_optimizations`
12. `persona_homogeneity`
13. `no_revision`

所有 mode 均通过 `build_config_for_mode()` 映射为具体的 config overrides。

## 四、代码框架全面接入

### 1. `src/chemconsensus/consensus/protocol.py`

- 支持固定轮数配置
- 增加 Windows 控制台安全输出 fallback

### 2. `src/chemconsensus/consensus/states/planning.py`

- 支持 `disable_router` 路径

### 3. `src/chemconsensus/consensus/states/review.py`

支持以下开关：

- `disable_committee`
- `disable_physics_rules`
- `disable_deliberation`
- `disable_external_search`

### 4. `src/chemconsensus/consensus/states/arbitration.py`

支持以下开关：

- `disable_arbiter`
- `disable_revision`

### 5. `src/chemconsensus/consensus/committee.py`

- 支持在禁用外部搜索时跳过 literature priors 注入

## 五、Windows 兼容处理

核心思路是：打不过就跳过，优先保证主链路可运行。

### 1. `src/chemconsensus/iot/sentinel.py`

- 在 Windows 下安全跳过 sentinel，避免 `socket.AF_UNIX` 报错污染 live 主链路

### 2. `src/chemconsensus/tools/system_sentinel.py`

- 重写为 ASCII 安全版本
- 修复 mojibake / emoji 输出导致的 Windows GBK 控制台编码错误

### 3. `src/chemconsensus/agents/planner.py`

- 当 `disable_external_search=True` 时跳过 literature search

### 4. `src/chemconsensus/consensus/states/review.py`

- 当 `disable_external_search=True` 时跳过 `literature_mining_task`

### 5. `src/chemconsensus/consensus/committee.py`

- 当 `disable_external_search=True` 时不注入 literature priors

### 6. `src/chemconsensus/latex_tables.py`

- 兼容新的 dict-shaped 结果 schema，避免沿用旧版 list 结构时报错

## 六、已完成的运行验证

### 1. `.env.ablation.xai` 解析验证

`ChemConsensus/.env.ablation.xai` 解析为：

- `provider = xai`
- `model = grok-4`
- `base_url = https://api.x.ai/v1`

已完成验证：

- `python -m compileall src/chemconsensus`
- `evaluate.py` 最小 live 框架验证
- `experiments.py` 部分 suite / checkpoint 验证

### 2. 已生成的 smoke 结果

- `ChemConsensus/results/smoke_eval_framework_mode.json`
- `ChemConsensus/results/smoke_suite_seed42`
- `ChemConsensus/results/smoke_suite_light`

## 七、自行决定的部分内容与参数配置

以下内容在原始 ablation plan 中未明确，因此本次实现中做了具体取舍：

1. `single_agent` 实现为单独 baseline 执行器，而非“只保留一个 critic 继续走完整 protocol”。
2. `self_consistency` 实现为 5 次投票。
3. `rule_only` 实现为保留 planner，但关闭 LLM committee / arbiter，由 deterministic rule / review path 决策。
4. `fixed_two_rounds` 实现为 `fixed_consensus_rounds = 2` 且 `max_consensus_rounds = 2`。
5. suite 默认 `seeds = [42, 43, 44]`，checkpoint 粒度采用 `experiment_name x seed`。
6. 新增 `default_top_p` 并打通 provider 调用链，使用专门的 hyperparameter sweep runner。
7. 新增 `disable_external_search`，用于在不改变正式实验 mode 语义的前提下，优先验证框架链路。

整体来看，这些自行决定的内容大致可分为三类：

- 对 ablation 与 baseline 实验内容的定义
- 对未明确参数的选择
- 对轻量化、可验证链路的补充设计
