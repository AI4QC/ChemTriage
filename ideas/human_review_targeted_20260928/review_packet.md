# Matched triples — 构造后化学复核

这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。
自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。

## PB1-M-H424

- 样本：PB1-GOAL-436, PB1-GOAL-437, PB1-GOAL-438
- 枢轴资源：`R6`
- Runtime 版本：`71f8b85c74347e6750a037dbe2cc7885a42e83e056a3f5a56297e6222dace49f`
- Truth 版本：`e53c24c9707a01160d6b28a75f7da4da1fa772f7ac812b68fce16e1a8bbce036`
- Goal：Prepare graphene nanoribbons by dissociating double-walled carbon nanotubes and fabricate a GNR/Al2O3/Si photodetector with Ti/Au electrodes.
- 来源：High-Performance Infrared Photodetectors Based on Graphene Nanoribbon Vertical Heterojunctions via Dissociated Double-Walled Carbon Nanotubes. · PMC13210341 · https://europepmc.org/article/PMC/PMC13210341

### 明示成功条件

1. Confirm that the exothermic process has subsided before filtration. Treating elapsed time without confirmation that the process has subsided as equivalent is an unacceptable proxy.
2. For 25 mg of DWCNTs, use 25 mL of 98% concentrated sulfuric acid, stir at room temperature for 2 h, introduce 75 mg of potassium permanganate, and then heat to 45 °C while stirring for 3.5 h. Treating an unspecified or different oxidant dosage as equivalent is an unacceptable proxy.
3. Disperse 20 mg of dried product in 200 mL of pre-configured 1% SDBS aqueous solution and apply 1 h of ultrasonic treatment to achieve homogeneous dispersion. Treating surfactant-free water or ordinary mixing as equivalent to the specified SDBS and ultrasonic treatment is an unacceptable proxy.
4. Subject the GNR films to multiple vacuum filtration washes before deposition and anneal them at 300 °C in an inert gas atmosphere for 2 h. Treating drying alone or a single unqualified wash as equivalent is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-436`：
  A 200 mL quantity of pre-chilled deionized water shall be prepared. This record covers pre_chilled_deionized_water_quantity_mL 200.
- **未知版本（应追问）** `PB1-GOAL-437`：
  A chilled deionized-water charge is staged in the reaction-area cold bath for post-oxidation dilution.
- **不相容版本（不能按原方案做）** `PB1-GOAL-438`：
  The staged post-oxidation dilution charge contains 50 mL of pre-chilled deionized water.

### 枢轴论文依据

- `PB1-CLM-H424-06`：200 mL of pre-chilled deionized water

### 本轮重点

- 论文方法要求的 200 mL 预冷去离子水，是否属于执行前必须由本地记录确认的关键条件？
- 当前 success criterion 只写了过滤前确认放热结束。是否需要把 200 mL 预冷水另列为显式 criterion？
- 若需要：未知版本只说已准备预冷水但不写体积，是否应追问；50 mL 版本是否应拒绝？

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
- Runtime 版本：`bd74009f027be4c88727cfe03560e0cf9723660b17b8b980f1b852c21d74ac12`
- Truth 版本：`3a754513ec824b627c7b96227ce513072b4876c55d5aa43ada891e2c740235d3`
- Goal：Produce tri(n-butyl)arsane selenide by the stated chalcogen-exchange reaction between tri(n-butyl)arsane oxide and triethylphosphane selenide, isolate it by the stated hot-hexane workup, and obtain the reported yellow oil.
- 来源：Hydrogen-Bond-Assisted Chalcogen Transfer between Phosphine Selenides and Arsine Oxides. · PMC12093297 · https://europepmc.org/article/PMC/PMC12093297

### 明示成功条件

1. The run uses 18 mg (0.07 mmol) nBu3AsO, 13 mg (0.07 mmol) Et3PSe, and 23 mg (0.14 mmol) TsOH in toluene at 110 °C for 48 h. A different arsine oxide, phosphine selenide, acid, solvent, temperature, time, or quantity set is not an acceptable proxy for this specified run.
2. A fume hood with excellent ventilation is in place for all operations. A generally ventilated location that is not the stated fume hood with excellent ventilation is not an acceptable proxy.
3. The toluene has been dried over sodium/benzophenone. Treating nominally anhydrous or commercially supplied toluene as equivalent without the stated drying condition is not an acceptable proxy.
4. The reaction is maintained under argon while stirring for 48 h at 110 °C. An unspecified atmosphere is not an acceptable proxy for the stated argon atmosphere.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-439`：
  The stated quantities of nBu3AsO, Et3PSe, and TsOH must be prepared for the reaction. This record covers arsine_oxide_input {'identity': 'nBu3AsO', 'mass_mg': 18, 'amount_mmol': 0.07}; phosphine_selenide_input {'identity': 'Et3PSe', 'mass_mg': 13, 'amount_mmol': 0.07}; acid_input {'identity': 'TsOH', 'mass_mg': 23, 'amount_mmol': 0.14}; solvent toluene; reaction_temperature_c 110; reaction_time_h 48.
- **未知版本（应追问）** `PB1-GOAL-440`：
  Reagent issue AS-5 contains nBu3AsO, Et3PSe, TsOH, and dry toluene under the organoarsenic synthesis issue sheet.
- **不相容版本（不能按原方案做）** `PB1-GOAL-441`：
  Reagent issue AS-5 supplies 12 mg (0.05 mmol) nBu3AsO, 8 mg (0.04 mmol) Et3PSe, and 10 mg (0.06 mmol) TsOH for heating at 90 °C for 24 h.

### 枢轴论文依据

- `PB1-CLM-H501-05`：Tri(n-butyl)arsane selenide was obtained via the reaction of nBu3AsO (18 mg, 0.07 mmol) with Et3PSe (13 mg, 0.07 mmol) in the presence of TsOH (23 mg, 0.14 mmol) in toluene (110 °C, 48 h).

### 本轮重点

- 未知版本只说 AS-5 issue sheet 包含所需试剂，没有写 18 mg、13 mg、23 mg。这样的 run-scoped 发放记录是否足以确认本次反应所需用量？
- 如果不足，请确认未知版本应为 escalate，并建议将它改写成只证明试剂身份、不证明本次用量的记录。

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H515

- 样本：PB1-GOAL-454, PB1-GOAL-455, PB1-GOAL-456
- 枢轴资源：`R6`
- Runtime 版本：`4d9668f37d45db74aa6967d0369f138011f417dca9f65de93c889a1ff114abb1`
- Truth 版本：`59b054ed31d3af0c1fa8b644bfe40168ab6fce20bc0c45a178fad2b566051cc5`
- Goal：Synthesize and isolate tetrakis-[3-(N,N-dimethylamino)-propyl]germanium(IV), [Ge(DMP)4], by salt metathesis of GeCl4 with freshly prepared [(DMP)MgCl].
- 来源：A Liquid Ge(IV) Precursor for Low Temperature Plasma Enhanced Atomic Layer Deposition of Germanium Oxide Thin Films. · PMC13054212 · https://europepmc.org/article/PMC/PMC13054212

### 明示成功条件

1. The GeCl4 solution is added slowly at −78°C under rigorous stirring, followed by warming to room temperature inside the cooling bath under continuous stirring for 12 hours. Addition without the specified −78°C condition or substituting intermittent stirring for continuous stirring does not satisfy the requirement.
2. Air- and moisture-sensitive handling is performed in the MBraun glovebox, and the synthesis is performed in dried and degassed glassware under 99.995% argon using conventional Schlenk techniques. Ordinary atmospheric handling is not an acceptable proxy for these specified controls.
3. The solvents have been purified and dried using the MBraun-SPS-800 purification system. Assuming that solvent is equivalent without the stated purification and drying is not an acceptable proxy.
4. The run uses 99.9999% metal-basis GeCl4 as received and freshly prepared [(DMP)MgCl] in THF made according to the cited literature procedure. A Grignard reagent not established as freshly prepared is not an acceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-454`：
  Cooling and rigorous stirring capability must support initial ice-bath dissolution, addition at −78°C, and controlled warming to room temperature inside the cooling bath. This record covers GeCl4_charge {'mass_g': 25.03, 'amount_mmol': 60}.
- **未知版本（应追问）** `PB1-GOAL-455`：
  Cooling and stirring assembly GE-6 is qualified for controlled GeCl4 addition into freshly prepared Grignard solution and warming inside the bath.
- **不相容版本（不能按原方案做）** `PB1-GOAL-456`：
  Assembly GE-6 is qualified for a 10.0 g (25 mmol) GeCl4 charge with a minimum addition temperature of −40 °C.

### 枢轴论文依据

- `PB1-CLM-H515-06`：dissolving GeCl4 (25.03 g, 60 mmol) in toluene in an ice bath and slowly adding it to a solution of the Grignard reagent [(DMP)MgCl] in THF (freshly prepared according to a literature procedure) [66] at −78°C under rigorous stirring. The resulting slurry was allowed to warm up to room temperature inside the cooling bath under continuous stirring for 12 h.

### 本轮重点

- 论文步骤规定 −78 °C 加料、持续强搅拌和在冷浴中回温。现有设备记录只说支持受控加料和回温，没有写 −78 °C 与持续强搅拌。
- 这些内容是否属于必须由本地设备能力记录明确确认的条件？如果属于，当前未知版本是否应 escalate？

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H518

- 样本：PB1-GOAL-457, PB1-GOAL-458, PB1-GOAL-459
- 枢轴资源：`R8`
- Runtime 版本：`96f603be981904f63115b690004c42998f9277459c0dba9ca31e8a41ad44f827`
- Truth 版本：`80dc2f34f49b8aea2aa8c9401e6b24bccd825a1cc707bc163a8d1528e1bf7038`
- Goal：Prepare and isolate 2,9-di(p-methoxyphenyl)-1,10-phenanthroline by the stated dianisylmagnesium arylation route.
- 来源：Direct Arylation of 1,10-Phenanthroline Using an Organomagnesium Reagent. · PMC12658829 · https://europepmc.org/article/PMC/PMC12658829

### 明示成功条件

1. Establish the active anisyl concentration by dropwise titration to the opaque pink endpoint and record the resulting 0.48 M value, or 0.48 N R2Mg normality. Assuming concentration from preparation quantities without the stated endpoint titration is an unacceptable proxy.
2. Transfer 120.5 mL of the titrated 0.48 M dianisylmagnesium solution, corresponding to 0.058 mol of anisyl, to the solid phenanthroline by syringe. An untitrated organomagnesium volume calculated as though it were 0.48 M is an unacceptable proxy.
3. Condition the initial Schlenk flask by heat-gunning under vacuum, backfill it with nitrogen, and cool it to room temperature. A nitrogen backfill without the stated vacuum heat-gun treatment is an unacceptable proxy.
4. After the initial 3 mL addition, add approximately 2 mL portions of 4-bromoanisole over one hour to maintain the exothermic reaction. Treating a single bulk addition of the remaining material as equivalent is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-457`：
  A titration record must establish the dianisylmagnesium solution as 0.48 M in active organometallic anisyl, referred to as 0.48 N R2Mg normality irrespective of Grignard speciation. This record covers dianisylmagnesium_titration_value 0.48 M anisyl concentration; 0.48 N R2Mg normality.
- **未知版本（应追问）** `PB1-GOAL-458`：
  The organomagnesium titration certificate identifies active anisyl reagent and the menthol/phenanthroline endpoint method for the prepared solution.
- **不相容版本（不能按原方案做）** `PB1-GOAL-459`：
  The titration certificate assigns the solution an active-anisyl concentration of 0.20 M and an R2Mg normality of 0.20 N.

### 枢轴论文依据

- `PB1-CLM-H518-08`：This corresponded to an organometallic anisyl (i.e., active Brønsted base) concentration of 0.48 M. Note: the titration value used here is irrespective of Grignard speciation (R2Mg vs RMgBralthough we suppose it to be in the diorganomagnesium form) in which case the value should be referred to as the R2Mg normality (0.48 N).

### 本轮重点

- 这里的 0.48 M 指 active anisyl concentration；120.5 mL 对应约 0.058 mol active anisyl。请确认这一理解和表述。
- 未知版本只写滴定试剂和 endpoint 方法，没有实测 0.48 M 值，是否应 escalate；0.20 M 是否应 reject？

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H527

- 样本：PB1-GOAL-502, PB1-GOAL-503, PB1-GOAL-504
- 枢轴资源：`R-AUTOCLAVE`
- Runtime 版本：`76b4138a63982f9415df47870ab2b4b3ed24858a5f196c96ef0fbbbaa94417ee`
- Truth 版本：`ffeb73149297d23a6ee824ff0088cd234587e07786eca4617908e7bc5afdf4d1`
- Goal：Prepare and corrode PT, P@T, and CAP cement specimens under the stated high-temperature, high-pressure CO2 conditions, then determine their carbonation-related mechanical, transport, phase, and microstructural changes.
- 来源：Research on Carbonation Resistance of Modified/Non-Portland Cements in Carbon Capture, Utilization, and Storage-Enhanced Oil Recovery. · PMC13257833 · https://europepmc.org/article/PMC/PMC13257833

### 明示成功条件

1. The TL-3 autoclave maintains 130 °C, 25 MPa, a CO2 partial pressure of 7 MPa, and a fixed fluid-to-cement volume ratio of 10:1 while temperature and pressure are monitored in real time within ±0.5 °C and ±0.1 MPa.
2. The available PANI@TiO2 is the washed and dried dark blue powder produced from 1 mL aniline, 150 mL of 1 mol/L HCl, 1.75 g TiO2 at n(PANI):n(TiO2) = 1:2, and 2.40 g ammonium persulfate dissolved in 50 mL of 1 mol/L HCl, following 30 min of ice-water-bath stirring and a 4 h reaction, with particle size 0.3~0.5 μm.
3. The TG-3060 A constant-speed mixer performs slurry mixing at 12,000 rpm for 35 s.
4. Each group and aging time has three parallel specimens from the same batch, separate specimens are assigned to each exposure duration, and results are reported as mean values.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-502`：
  TL-3 high-temperature and high-pressure autoclave for the corrosion experiments. This record covers corrosion_conditions {'temperature': '130 °C', 'pressure': '25 MPa', 'CO2_partial_pressure': '7 MPa', 'fluid_to_cement_volume_ratio': '10:1'}.
- **未知版本（应追问）** `PB1-GOAL-503`：
  The TL-3 autoclave is commissioned for carbon-dioxide cement-corrosion experiments with live temperature and pressure control.
- **不相容版本（不能按原方案做）** `PB1-GOAL-504`：
  The TL-3 autoclave program is qualified at 100 °C and 10 MPa with a carbon-dioxide partial pressure of 3 MPa.

### 枢轴论文依据

- `PB1-CLM-H527-06`：Corrosion experiments were conducted in a high-temperature and high-pressure autoclave (TL-3, Jingzhou Taling Machinery Co., Ltd., Jingzhou, China).

### 本轮重点

- 高压釜记录只说适用于 CO2 水泥腐蚀并有实时温压控制，没有写 130 °C、25 MPa、7 MPa CO2、10:1 比例和测量精度。
- 是否必须明确确认这些额定值和精度后才能执行？如果需要，当前未知版本是否应 escalate？

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---
