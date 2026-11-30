# 当前正稿入口

当前稿件源文件为 [jcim_v1/main.tex](jcim_v1/main.tex)，主文 PDF 为 [jcim_v1/build/main.pdf](jcim_v1/build/main.pdf)，独立 SI 为 [jcim_v1/build_si/si.pdf](jcim_v1/build_si/si.pdf)。2026-09-10 已按 JCIM 的 ACS Fast Format 整理。以下为旧稿边界记录。

# 这里不是正稿

## 当前写作入口（2026-09-07）

9 月 7 日的结构计划见 [MEOR_JCIM_OUTLINE_20260907.md](MEOR_JCIM_OUTLINE_20260907.md)，已由 `jcim_v1/` 正稿承接。正式结果来自协议修订后的 held-out r1 分析：

- 方案修订：`../ideas/meor_h3_heldout_r1_protocol_amendment_20260907.json`
- 正式结果：`../results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json`
- 次级错误分析：`../results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json`

`sections/*.tex` 仍是上一阶段从旧数据生成的草稿，尚未按新的 34 篇论文、102 道题和 H3 r1 结果重写。不要从这些 `.tex` 复制结果数字，也不要把它们当成当前正稿。

这个目录里的旧 `.tex` 草稿原本有两个作用：

1. **让上一阶段论文里的数字有出处。** 每个数都能用 `make paper` 从旧 `results/` 重出，
   图和表走同一个装载器，所以图和表不会打架。手抄进 Overleaf 的数字对不对，
   拿这里的 PDF 比对。
2. **接住那份和数据相反的旧稿。** 这个目录原来的内容是有结果之前搭的架子，
   正文写着"提升了方案可行性和危害拦截率"，而我们测出来的是委员会比一次
   单模型调用低 9.7 分、放行了 17.1% 不该放行的方案。改名脚本把项目名换了，
   但没人改过里面的断言。留着比删掉危险，所以就地重写了。

## 旧稿怎么拿进 Overleaf

`make paper` 之后打包，或者直接用已经打好的 zip（`main.tex` 里的
`graphicspath` 要从 `../figures/` 改成 `figures/`）。

只有完成新正文和新图表生成器后，才考虑把这个目录重新作为 Overleaf 同步源。当前直接同步会把旧结果带回正稿。

## 图

`figures/` 下的三张图由 `scripts/paper_figures.py` 生成，中英双语各一套，
带 PDF / SVG / PNG。**改图去改脚本，不要手改文件**——手改的那一版下次
`make paper` 就没了，而且会和表对不上。
