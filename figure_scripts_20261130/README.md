# 绘图脚本整理 · 按老师最终 PDF 对齐 · 2026-11-30

对应仓库 `figures/manuscript/` 的正文 Figure 1–7 和 SI Figure S1–S4。本目录为**单独新增的代码副本**，原目录保持不变。仅含脚本、依赖和本说明；没有上传新图、核对图、数据副本或历史迭代。

## 用法

从完整仓库运行：

```sh
python -m pip install -r figure_scripts_20261130/requirements.txt
python figure_scripts_20261130/build.py --check
```

`--check` 只读取和检查，不出图。需要导出时才运行：

```sh
python figure_scripts_20261130/build.py --out /tmp/chemtriage-figures
```

Figure 3 的原文字体为 Liberation Sans。Linux 通常位于 `/usr/share/fonts/truetype/liberation2`；其他系统设置 `CHEMTRIAGE_FONT_DIR` 为包含 `LiberationSans-Regular.ttf`、`LiberationSans-Bold.ttf` 的目录。其余统计图直接使用 PDF 中嵌入的 Arial 字体。无需模型 API，也不会重新生成 AI 插图。

## 如何保持与现有图一致

- `results.py` 读取仓库已有 `results/`；数值诊断调用根目录的 `scripts/analyze_numerical_diagnostics.py`。
- `bindings.py` 将结果对应到老师 PDF 中已有的文字、柱条、点阵和区间位置，保留图号、坐标、配色及面板结构。
- `pdf_layout.py` 使用现有 PDF 的版式、字体和插图对象。**现有 PDF 是必要的版式输入，不能删除；这不是脱离 PDF 的全新绘图实现。**
- `reference_files.py` 固定本次对齐的 PDF 标识。PDF 版本或结果数值不匹配时直接报错，避免悄悄生成与论文不一致的图。

## 逐图范围

| 图号 | 处理方式与来源 |
|---|---|
| 1、2、4、5 | 保留现有案例/流程示意图的完整矢量构图和插画；用 `results/primary/runs.csv`、`results/corrected_inputs/committee_policy_replay.json` 核对所展示的终态、fallback 和重试记录。案例化学条件及叙述沿用论文，不从结果表重新推断。 |
| 3 | 从 `results/primary/runs.csv` 重算三方法共同返回集、分层动作计数及两方法配对计数；按原柱条及点阵位置绘制，保留原案例插画面板。 |
| 6 | 从主实验 runs 和 `results/primary/formal_evaluation/heldout_r1_amended_evaluation.json` 读取配对表现、已归档区间及资源统计；保留老师最终双栏布局。 |
| 7 | 从 `results/supplementary_studies/prompt_matched/evaluation.json` 与 `results/router_stage_analysis/summary.json` 读取接口表现、成本和阶段转移。 |
| S1 | 从 `results/supplementary_studies/committee_pair/per_sample.csv` 配对并重算两种错误；保留原点阵。 |
| S2 | 从 wording_pair 的 `summary.json`、`surface_diagnostics.json` 读取 BTA、文本诊断和返回率。 |
| S3、S4 | 从 `results/numerical_diagnostics/` 的两张逐条 CSV 重算计数、数量匹配率和区间；保留原版式及既有案例说明。 |

S3 的区间沿用仓库分析脚本的八来源精确枚举结果，在稿件显示的一位小数上对齐；不是重新运行原来的随机 bootstrap。S4 的模型理由、Figure 4 的 PXRD 干预叙述保留原稿，现有逐条决策表不包含完整理由文本。

**复现范围：统计结果绑定 + 原稿版式/插画保留。** 案例图属于保留的稿件素材，不宣称已从原始实验记录独立重建所有案例构图。没有更改论文内容、重新设计图型或运行新的模型实验。
