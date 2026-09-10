# JCIM 稿件格式调整（2026-09-10）

本轮在现有 `paper/jcim_v1/` 正稿上修改，按 ACS Fast Format 的初次投稿形式组织；不是期刊最终生产排版，也未提交论文。

## 阅读依据

- 当前主文、SI、生成数值、图表及 manuscript contract。
- `results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json`：正式协议修订后的 r1 结果。H3/Sol 共享终态为 96 个样本；BTA 差为 +11.5 个百分点，成本降低 23.3%，但 unsafe-release 零界限检验失败。
- `ideas/lit_mechanisms_20260909.html` 及 `references/mechanisms_20260909/README.md`：区分外部候选机制与项目已测行为。本轮没有声称重新逐篇核验全部文献全文或 DOI。
- [JCIM author guidelines](https://researcher-resources.acs.org/publish/author_guidelines?coden=jcisd8) 和 [author information](https://pubs.acs.org/jcisd8/pages/info-for-authors)，2026-09-10 查询。

## 阅读后确定的修改

原摘要将发现队列、迁移问题、方法、正式结果、失败边界和平台合并在四个长句中。现在仍为四句，依次说明问题、任务与设计、主要结果、适用边界；发现队列数字保留在 Results，不再全部重复在摘要。

主文按 Introduction → Methods → Results → Discussion → Conclusions 排列。平台缩为 Results 最后一个小节，保留截图；完整实现、凭据处理与本地验证说明移入 SI Section S3。新增 Associated Content，描述独立 SI。TOC graphic 移至参考文献后的独立页。

主文与 SI 标题同步为 12 词（Three-State 计一词），使用 Letter 纸和 11 pt 正文字号，链接保留但取消彩色显示，SI 页码使用 S 前缀。保留已有数值引文格式和九个关键词。这些版式选择不等于 JCIM 强制要求使用这一具体字号或章节布局。

Discussion 收紧了几处超出调查边界的表述：任务相关的拒绝表征、委员会交互机制和服务端非确定性均不能视为本实验已确认的原因；不再声称所有运行时 guardrail 都无法处理缺失记录。数据模板捷径也在 Limitations 中明确交代。

SI 原来源表六列不换行且截断标题，现改为固定宽度跨页表并显示完整标题。原提示词长行溢出且含 pdfLaTeX 不支持字符，现修正换行、段落结束和符号显示。生成器同步修改，未改实验运行代码。警告 emoji 在 PDF 中显示为三角形；原始文本文件保留原字符。

## 验证与交付

- 主文编译完成：`paper/jcim_v1/build/main.pdf`，27 页。
- SI 编译完成：`paper/jcim_v1/build_si/si.pdf`，22 页。
- `python3 scripts/check_jcim_v1_manuscript.py`：PASS。
- 两份最终编译日志无 overfull hbox 或未定义引用。
- 主文引文键集合未变；19 个提示词正文与修改前逐项一致。
- 数值宏、数值 JSON、正式结果文件、公开结果、两个 BibTeX 文件未修改。
- 目视检查主文首页、主结果表、配对比较表、结果图、平台截图、TOC 页，以及 SI 来源表、提示词与最终 S3 页。

未重跑模型实验，也未将格式检查表述为化学验证。既有 `CODEBASE_OVERVIEW.md` 和 `src/chemtriage/agents/router.py` 工作区改动未触碰。

作者单位、通讯作者信息、贡献、经费、利益冲突、伦理适用性、AI 使用声明及稳定公开发布标识仍需作者补齐。原文中的未完成声明保持可见；目前是可供合作者审阅的稿件，不能据本轮格式工作称为可直接投稿。
