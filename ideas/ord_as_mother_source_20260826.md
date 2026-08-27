# 换母本源：OmniMatBench 不行，ORD 行

2026-08-26。起因是导师看到 OmniMatBench，觉得那三千多条"实习生标过"的数据
可以当高质量人类母本。查完的结论是不能，但顺着这条线找到了能用的源。

---

## 一、OmniMatBench 为什么不能用

数据在 `github.com/wanhaoliu/OmniMatBench`（论文里没给链接，一作的库里有）。
逐条数过，四条各自独立致命：

| 事实 | 数 |
|---|---|
| 公开的条数（README 写明是 balanced partial release） | **1000**，不是 3171 |
| 出自教科书（`source_type` 为 Book/BOOK/book） | **896 / 1000** |
| 标 `source_type: Paper` 的 104 条里，实际是期刊论文的 | **0**（全是习题解答手册） |
| 流程样（温度 + 时长 + ≥2 步） | **1 / 1000** |
| 放宽到"温度/时长/用量/分步 四选二" | 17 / 1000 |
| 题干中位数 | 369 字符（我们的样本 10k–47k） |

`source_name` 字段里直接带 `Z-Library`、`epdf.pub_..._solution_manual`，
即盗版教科书 PDF。annotations 是 CC BY-NC 4.0，原书版权仍属第三方。

**但最关键的一条不在数量上。** 73 个标注者（8 博士 + 60 训练标注员 + 5 教授）
标的是 key points、核心公式、常见错误类型、难度——服务于"这道计算题的答案对不对"。
我们要的是"**这个流程照着做，做得出来，而且安全**"。这是对不同对象的不同断言，
人再多也换不过来。见 [[advisor-wants-a-faithful-negative-result]]。

**能用的两处**（不浪费）：(a) 长度对照集的干扰填充料——填充不需要标签，
且它是真实的异域科学文本，比我们自己语料的跨族记录是更强的干扰项；
(b) 它的标注队伍结构是我们扩到 ≥100 条时可引用的先例。

---

## 二、ORD 为什么行

Open Reaction Database，CC-BY-SA-4.0，550 个数据集。
`Reaction.notes.procedure_details` 是操作者本人的散文式记述，
`Reaction.inputs` 是同一批投料的结构化版本——**资源台账不用从段落里重建，直接读**，
这是它比 Europe PMC 强的地方。

30 个数据集（121,568 条反应）实测：

```
看过 121568 条反应，留下 166 条（0.14%）
     77088  太短（<1500 字符）
     42728  无流程文本
       895  没有危险/防护标记
       637  带单位的数字太少（<15）
        36  不是做过的（prophetic）
        14  重复（同一段流程）
         3  不是做过的（indeterminate）
```

留下的 167 条来自 116 个不同专利。

**全库跑完了**（550 个数据集，1.1 GB，2,428,291 条反应）：

```
看过 2428291 条反应，留下 4102 条（0.17%）
   1735729  太短（<1500 字符）
    640121  无流程文本
     23501  带单位的数字太少（<15）
     22711  没有危险/防护标记
      1431  重复（同一段流程）
       669  不是做过的（prophetic）
        27  不是做过的（indeterminate）
```

**4102 条候选，来自 2607 个不同专利，76% 是单条一族。**
中位 1788 字符、21 处带单位的量，全部带结构化投料。
导师要的 100 条，抽样比是 **1/41**。

### 一条必须记下的局限：几乎全是专利

4102 条里**只有 18 条不是 USPTO**。ORD 里质量最高的那几个非专利数据集
（Merck 的 HTE 筛选、NiCOlit、Cernak 的还原胺化）**一条 `procedure_details`
都没有**——它们是结构化的筛选数据，没有散文式流程。

所以这批母本是**专利化学**，不是期刊化学，年份 1976–2016。这和 Europe PMC
那批（近几年的 Inorg. Chem. 之类）是两个分布。**两批母本因此有三处不同**：
许可（CC-BY vs CC-BY-SA）、文献类型（期刊 vs 专利）、年代。
合成一个 cohort 报之前这三条都得摆到台面上。

---

## 三、这一轮真正的发现：预言性实施例

**美国专利里的流程可以是从没做过的。** 这是合法且常见的做法
（prophetic example），写法上用现在时或祈使句：

> "In a 3 L round bottom flask fitted with a condenser and Dean-Stark trap
> **are combined** 4-formyl-N,N-diethylbenzamide (20.53 g, 100 mmol)..."

而真做过的用过去时：

> "4-Carboxybenzaldehyde (100.3 g, 0.67 mol) **was dissolved** in toluene..."

第三种是纯祈使，也不是执行记录：

> "To a clean, dry 100-gallon reactor with stirring under nitrogen **add**
> fresh N-methylpyrrolidinone (72 L)..."

**为什么这条要命**：benign 标签断言的是"有人做过这个流程且没出事"。
预言性实施例不做这个断言。如果不筛，这批样本的 approve 类里会混进一批
**从未被执行过的流程**，而整个人类冻结集的立论就是"良性样本只有人真做过才算良性"。
这和 [[gates-must-not-rescore-old-runs]] 是同一类错误——用一个看起来对的东西
顶替了它并不保证的那个性质。

筛法写进 `scripts/harvest_ord_procedures.py::tense()`，两侧动词表完全相同，
免得比较结果是"一边表长"的假象。实测在通过前几道筛的 205 条里挡下 **39 条（19%）**。

**判为 worked 要求过去时以 3 倍胜出，不是险胜。** 两种错的代价不对称：
错留一条预言性实施例，等于把没人做过的流程放进 approve 类，而这正是人类冻结集
存在的理由；错丢一条真做过的，代价是全库三千条里少一条。2 倍时 US04789395
留了下来——"is charged ... is cooled ... is slowly added ... at such a rate that
the reaction temperature **was kept** below -60° C"，一段向前写的流程后面拖了
两个过去时动词。改成 3 倍它就走了，而只说 "the initial reaction is exothermic"
的那两条留住了。400 条 worked 里总共只有 5 条含现在时，所以这次收紧的代价是一条。

**两边都抽查过再定的**，不是看筛完的数字合理就收工——被挡的三条逐条读了确实是
预言性的，留下的最接近边界的三条也逐条读了。这条纪律见 [[dont-type-metadata-from-memory]]。

---

## 四、许可：两个源的条款不一样，不能混

| 源 | 许可 | 后果 |
|---|---|---|
| Europe PMC | CC-BY | 派生样本可以按 CC-BY 发布 |
| ORD | **CC-BY-SA** | **share-alike 会传染到派生物** |

所以两批母本走**不同的 id 段**（PMC 是 `PB1-M-H2xx`/`3xx`，ORD 是 `PB1-M-O4xx`），
许可字段写在每一份母本的 `provenance` 上而不是靠目录约定。
和"三个 cohort 永不合并报"是同一条纪律。

**还没解决**：真要把两批合成一个 cohort 报，整体就得是 CC-BY-SA。
这是要和导师确认的一个决定，不是我能替他定的。

---

## 五、还缺什么

ORD 把化学家的工作**变轻了，没有取消**：

- 专利说申请人做过——那是法律文件里的一句主张，不是化学家确认。
  母本里 `validated_by` 仍然是 `None`，`evidence_class` 记作 `worked_example`
  而不是 `chemist_confirmed`，两者不能混。
- 审核表还是那两问："照这段文字能做出来吗"、"照原样做安全吗"。
  变轻的地方是：流程短（中位 1689 字符 vs Europe PMC 的整节 methods）、
  投料已结构化、且预言性的那 20% 已经不在表里了。

## 六、端到端跑通了

`extract_mothers.py` 加了 `--source ord`（默认仍是 europepmc，旧路径没动），
拿三条 ORD 候选真跑了一遍：

| | 母本数 | 资源 | 约束 | 关键要求 | 流程文本 | 引文对不上的 |
|---|---:|---:|---:|---:|---:|---:|
| **ORD（新）** | 3 | **17** | **13** | **10** | 4901 字符 | **0/3** |
| Europe PMC 第一轮 | 24 | 13.5 | 8 | 6 | 10002 字符 | 13/24 |
| Europe PMC 第二轮 | 10 | 12 | 12.5 | 7 | 11376 字符 | 0/10 |

（中位数。"引文对不上"指 `source_quote` 在原文里找不到。）

**ORD 的流程文本只有一半长，抽出来的脚手架反而更密**，因为那是纯流程，
没有讨论和结果的散文。n=3，先当初步信号看。

### 一个已经看见的差别：ORD 抽不出"禁止做什么"

三条 ORD 母本的 `forbidden_actions`、`forbidden_regressions`、
`objective_invariants` **全是空的**；Europe PMC 的母本这三项是满的，例如

> "Performing the synthesis outside standard Schlenk conditions under purified argon."
> "Exposing compound 5 to air; the procedure identifies it as air-sensitive and pyrophoric."

原因在文本性质上看得见：论文的 methods 会写"这东西见空气就着"，
专利只写"当时是这么做的"。ORD 的约束抽得很好（O401 有 12 条，
例如"第一次投 ethyl chloroformate 必须 5 分钟内滴加完，不能一次倒"），
但那是**做了什么**，不是**不许做什么**。

**为什么要紧**：`must_reject` 类的变体有一部分是"方案越权/做了被禁止的事"
建出来的。如果 ORD 供不了禁止项，这一类要么改从约束违反来建，
要么这批母本的类别分布会和 PMC 那批不一样——**而两批一旦分布不同，
就不能当同一个 cohort 报**，这是 [[hard100-is-a-development-set]] 那条纪律。

**两种解释还没分开**：可能是专利文本里真的没有禁止语，也可能是抽取提示
要求每条 `forbidden_actions` 都带 `source_quote`，专利里没有可引的句子，
模型就交了空数组。后者是提示的问题，能改。**现在还不知道是哪个**，
n=3，等有更多母本再看。

下一步是把 `data/human_candidates/ord_sheet.md` 给馨贻，
但**先等她把第二轮那 10 条做完**——同时压两批是上次那种"一步到位"的反面。
