# 已完成与未完成清单

## 已完成

1. 完整架构
   `planner`、`router`、`committee`、`arbiter`、`FSM`、多轮 `revision`、`physics/governance`、`cache`、`RAG`、`simulator`。

2. 基础实验框架
   [`ChemConsensus/src/chemconsensus/evaluate.py`](D:/太阳能光伏电板异常检测的模型/ChemConsensus/src/chemconsensus/evaluate.py) 批量跑实验、算指标。  
   [`ChemConsensus/src/chemconsensus/experiments.py`](D:/太阳能光伏电板异常检测的模型/ChemConsensus/src/chemconsensus/experiments.py) 几类实验串起来并导出 JSON/LaTeX。

3. 一个 baseline 与部分实验
   `Single-Agent`，部分消融：委员会规模、轮数、`leave-one-out`，鲁棒性：`fpr-sweep`、`sensitivity`。

4. 上述部分实验开关配置
   [`ChemConsensus/src/chemconsensus/config/__init__.py`](D:/太阳能光伏电板异常检测的模型/ChemConsensus/src/chemconsensus/config/__init__.py)

5. 已有数据
   `chemhazard50`  
   `chemhazard_real`  
   `accidents`  
   `adversarial_scenarios`

6. 论文辅助工具
   `agreement/kappa` 分析  
   结果导出  
   LaTeX 表格生成  
   实验日志结构

## 未完成

1. 新增 450 场景
   工业事故、对抗性生成、材料/工业

2. baseline
   `B2 Self-Consistency`  
   `B3 Rule-Only`  
   `B4 No-Deliberation`  
   `B5 Human Expert`

3. 核心消融
   补充完整 + 封装正式实验接口  
   `A1` 去掉委员会  
   `A2` 去掉仲裁器改多数投票  
   `A3` 去掉路由强制 Tier-2  
   `A4` 去掉 `physics/governance`  
   `A5` 固定两轮的正式模式  
   `A6` 去掉运行优化模块  
   `A7` `temperature/top-p` 扫描  
   `A8` 角色同质化  
   `A9` 去掉 `revision loop`

4. 完善指标
   `N=3 seeds`  
   `McNemar's Test`  
   `95% CI`

5. 人类盲评流程
   评审样本抽取  
   志愿者组织  
   盲评记录格式  
   `human alignment` 汇总

6. `Failure Mode Atlas` 工作流
   `failure category`  
   `cognitive trace`  
   `literature mapping`  
   自动串起来的 pipeline

7. 大规模批处理
   `run_mass_consensus.py`  
   `checkpoint / resume`  
   多 `seed` 批量运行  
   `Slurm / 远程服务器` 任务模板

8. 统一实验系统还不完整
   现在有统一入口，但没有把 `A1-A9 / B1-B5` 全部做成标准 `mode` 和标准开关。
