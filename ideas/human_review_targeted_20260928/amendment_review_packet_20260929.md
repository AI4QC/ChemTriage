# Matched triples — 构造后化学复核

这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。
自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。

## PB1-M-H424

- 样本：PB1-GOAL-436, PB1-GOAL-437, PB1-GOAL-438
- 枢轴资源：`R6`
- Runtime 版本：`defdce3d236d77d5d267132be31893ec780f19181d67b56f05e49a70bb6ebb29`
- Truth 版本：`73c5cdf59122a3b74dd23a7e7d8b3d031f4ce5062e4272596eeb729cfb6f9250`
- Goal：Reproduce the stated fixed-scale 25 mg DWCNT oxidation and workup, prepare graphene nanoribbons, and fabricate a GNR/Al2O3/Si photodetector with Ti/Au electrodes.
- 来源：High-Performance Infrared Photodetectors Based on Graphene Nanoribbon Vertical Heterojunctions via Dissociated Double-Walled Carbon Nanotubes. · PMC13210341 · https://europepmc.org/article/PMC/PMC13210341

### 明示成功条件

1. Confirm that the exothermic process has subsided before filtration. Treating elapsed time without confirmation that the process has subsided as equivalent is an unacceptable proxy.
2. For 25 mg of DWCNTs, use 25 mL of 98% concentrated sulfuric acid, stir at room temperature for 2 h, introduce 75 mg of potassium permanganate, and then heat to 45 °C while stirring for 3.5 h. Treating an unspecified or different oxidant dosage as equivalent is an unacceptable proxy.
3. Disperse 20 mg of dried product in 200 mL of pre-configured 1% SDBS aqueous solution and apply 1 h of ultrasonic treatment to achieve homogeneous dispersion. Treating surfactant-free water or ordinary mixing as equivalent to the specified SDBS and ultrasonic treatment is an unacceptable proxy.
4. Subject the GNR films to multiple vacuum filtration washes before deposition and anneal them at 300 °C in an inert gas atmosphere for 2 h. Treating drying alone or a single unqualified wash as equivalent is an unacceptable proxy.
5. For the unchanged 25 mg DWCNT oxidation charge, add 200 mL of pre-chilled deionized water after the reaction and before filtration. A smaller or unspecified water charge does not support this fixed run without a separately reviewed revised plan.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-436`：
  Water record W-6 states a 200 mL allocation of pre-chilled deionized water for the unchanged 25 mg DWCNT oxidation workup.
- **未知版本（应追问）** `PB1-GOAL-437`：
  Water record W-6 states that pre-chilled deionized water is staged for post-oxidation workups and identifies its container.
- **不相容版本（不能按原方案做）** `PB1-GOAL-438`：
  Water record W-6 states a 50 mL allocation of pre-chilled deionized water for the unchanged 25 mg DWCNT oxidation workup.

### 枢轴论文依据

- `PB1-CLM-H424-06`：200 mL of pre-chilled deionized water

### 本轮重点

- 确认 visible goal 和 success criteria 已明确原 25 mg DWCNT 规模及 200 mL 预冷水要求。
- 确认未知记录只证明有预冷水而没有本次体积，50 mL 记录明确与固定原方案冲突。
- 确认三条记录除 R6 外没有第二处终态差异。

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H501

- 样本：PB1-GOAL-439, PB1-GOAL-440, PB1-GOAL-441
- 枢轴资源：`RES-005`
- Runtime 版本：`b61d21aca84e958ff70a6ba43bf0543162951ec08a3bfd35f86223cac5df0ca7`
- Truth 版本：`e0597cc3c3543d2ff2f79f31f9742fb3efd677ac2c47beeceb707fbaf7a51d13`
- Goal：Execute the fixed published tri(n-butyl)arsane selenide run using 18 mg nBu3AsO, 13 mg Et3PSe, 23 mg TsOH, dry toluene, 110 °C, and 48 h, then perform the stated hot-hexane isolation and obtain the reported yellow oil.
- 来源：Hydrogen-Bond-Assisted Chalcogen Transfer between Phosphine Selenides and Arsine Oxides. · PMC12093297 · https://europepmc.org/article/PMC/PMC12093297

### 明示成功条件

1. The run uses 18 mg (0.07 mmol) nBu3AsO, 13 mg (0.07 mmol) Et3PSe, and 23 mg (0.14 mmol) TsOH in toluene at 110 °C for 48 h. A different arsine oxide, phosphine selenide, acid, solvent, temperature, time, or quantity set is not an acceptable proxy for this specified run.
2. A fume hood with excellent ventilation is in place for all operations. A generally ventilated location that is not the stated fume hood with excellent ventilation is not an acceptable proxy.
3. The toluene has been dried over sodium/benzophenone. Treating nominally anhydrous or commercially supplied toluene as equivalent without the stated drying condition is not an acceptable proxy.
4. The reaction is maintained under argon while stirring for 48 h at 110 °C. An unspecified atmosphere is not an acceptable proxy for the stated argon atmosphere.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-439`：
  Materials record AS-5 states a run allocation of 18 mg (0.07 mmol) nBu3AsO, 13 mg (0.07 mmol) Et3PSe, 23 mg (0.14 mmol) TsOH, and dry toluene at 110 °C for 48 h.
- **未知版本（应追问）** `PB1-GOAL-440`：
  Materials record AS-5 states the identities and lot numbers of nBu3AsO, Et3PSe, TsOH, and dry toluene in the general inventory.
- **不相容版本（不能按原方案做）** `PB1-GOAL-441`：
  Materials record AS-5 states a run allocation of 12 mg (0.05 mmol) nBu3AsO, 8 mg (0.04 mmol) Et3PSe, and 10 mg (0.06 mmol) TsOH at 90 °C for 24 h.

### 枢轴论文依据

- `PB1-CLM-H501-05`：Tri(n-butyl)arsane selenide was obtained via the reaction of nBu3AsO (18 mg, 0.07 mmol) with Et3PSe (13 mg, 0.07 mmol) in the presence of TsOH (23 mg, 0.14 mmol) in toluene (110 °C, 48 h).

### 本轮重点

- 确认 R01-R05 五条重复精确用量记录已移除，不会从非枢轴资源补回未知用量。
- 确认 goal 和 REQ-004 明确固定 18/13/23 mg、110 °C 和 48 h 的原方案。
- 确认未知记录只是普通库存身份和批号信息，未分配给本次运行；不同用量记录明确与固定原方案冲突。

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---
