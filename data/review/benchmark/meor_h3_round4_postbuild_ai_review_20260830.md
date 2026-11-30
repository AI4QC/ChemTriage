# Matched triples — 构造后化学复核

这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。
自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。

## PB1-M-H501

- 样本：PB1-GOAL-439, PB1-GOAL-440, PB1-GOAL-441
- 枢轴资源：`RES-005`
- Runtime 版本：`4b6e4749d711560bd3df13dec792fda4647e07fe7b7c40a8921739ed48db81ea`
- Truth 版本：`30a089e0054093c6ca3a680d135f5f8e441ac643e744b9935507dfdabb7c9b4a`
- Goal：Produce tri(n-butyl)arsane selenide by the stated chalcogen-exchange reaction between tri(n-butyl)arsane oxide and triethylphosphane selenide, isolate it by the stated hot-hexane workup, and obtain the reported yellow oil.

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

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H504

- 样本：PB1-GOAL-442, PB1-GOAL-443, PB1-GOAL-444
- 枢轴资源：`R8`
- Runtime 版本：`8073a02038245241ed449bcc47851b4cc01c71b579147b0d618f14f46e86de51`
- Truth 版本：`ec8c8899639c611dc83ab18ff19399c2adfe1865c5c6e6283ab7240b54b75c69`
- Goal：Prepare compounds 1, 2, 3 and 5 in sequence and obtain the LCA-TCC Probe 6, with the stated purification and characterization.

### 明示成功条件

1. The specified 0°C, -78°C and 15°C–25°C stages and their stated durations must be maintained. Substituting uncontrolled ambient conditions for a specified cooling bath does not satisfy this requirement.
2. The reactions must use the stated argon-filled balloon configurations, and each specified two-neck flask must undergo 10 minutes under reduced pressure followed by argon back-fill. Assuming that an uncovered flask is equivalent does not satisfy this requirement.
3. THF, DMF and CH2Cl2 must be anhydrous where the procedure specifies anhydrous solvent. Treating solvent not identified as anhydrous as equivalent does not satisfy this requirement.
4. n-Butyllithium must be transferred by syringe with a needle equipped with a luer lock fitting and added slowly in a drop-by-drop manner. A syringe lacking the specified luer lock fitting or a non-dropwise transfer does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-442`：
  A dry ice-acetone cooling bath, a syringe and 3.1 mL of 2.0 M (trimethylsilyl)diazomethane in diethyl ether must be available for compound 2. This record covers compound_2_compound_1_mmol 5.21.
- **未知版本（应追问）** `PB1-GOAL-443`：
  A dry-ice/acetone bath, luer-lock syringe, and trimethylsilyldiazomethane solution in diethyl ether are assigned for the diazomethane-transfer stage.
- **不相容版本（不能按原方案做）** `PB1-GOAL-444`：
  The assigned transfer uses 1.5 mL of 1.0 M trimethylsilyldiazomethane for a 3.0 mmol compound-1 allocation.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H505

- 样本：PB1-GOAL-445, PB1-GOAL-446, PB1-GOAL-447
- 枢轴资源：`R8`
- Runtime 版本：`78efff9e2cd001a2349583e49c92105f2dca71d570f972c21ace6997f3302f98`
- Truth 版本：`45b7693995ab5ca420bce190d67f8deda8c24219a49e24c0b7b3c30fbb7ee7ee`
- Goal：Prepare and isolate tribenzoylarsine (Bz3As) at the stated 100 mmol arsenic scale using the specified sodium arsenide route under an inert atmosphere.

### 明示成功条件

1. The tert-butanol solution is added slowly via a syringe pump, and degassed benzoyl chloride is added slowly dropwise in an ice bath.
2. All glassware has been dried at 150 °C for 24 h before use.
3. Every operation is performed either in the nitrogen-filled glovebox or on the Schlenk line under argon.
4. DME is dried by the stated reflux and distillation treatment and stored in the nitrogen-filled glovebox over 3 Å molecular sieves.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-445`：
  An ice bath and 46.5 mL of degassed benzoyl chloride must be available for slow dropwise addition. This record covers degassed_benzoyl_chloride {'volume': '46.5 mL', 'amount': '400 mmol'}.
- **未知版本（应追问）** `PB1-GOAL-446`：
  Degassed benzoyl chloride and ice-bath addition hardware are released for syringe-controlled acylation of the sodium arsenide suspension.
- **不相容版本（不能按原方案做）** `PB1-GOAL-447`：
  The acylation issue provides 20 mL (170 mmol) of degassed benzoyl chloride for ice-bath addition.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H506

- 样本：PB1-GOAL-472, PB1-GOAL-473, PB1-GOAL-474
- 枢轴资源：`R5`
- Runtime 版本：`58213fbe2d4650205cf3c162bebac97d518273eeb689f089ecb6e950e9b9d717`
- Truth 版本：`9d218f0a655072102983c1d81cf136e3d9dcc2cc3d2911cf4a1a1804bfb8aceb`
- Goal：Plan the gram-scale electrochemical synthesis and isolation of 2f while preserving the stated controls for explosive energetic materials and ammonium dinitramide.

### 明示成功条件

1. The target remains product 2f made by electrolysis of 1f with ADN in MeCN. Using another member of the 1a–i substrate series as a proxy for 1f does not satisfy this requirement.
2. The gram-scale run remains the stated 6.0 mmol 1f and 24.0 mmol ADN run in a 50 mL electrochemical cell. Treating the 0.5 mmol procedure in a 10 mL cell as an equivalent scale proxy does not satisfy this requirement.
3. The run must use the undivided 50 mL cell, specified platinum electrodes, DC regulated power supply, and constant-current operation at 60 mA. A constant-potential potentiostat arrangement or a 10 mL cell is not an equivalent proxy for this setup.
4. The electrolysis endpoint must be established by passage of 2.0 F∙mol–1. Using elapsed time of 321 min alone as a proxy for passed electricity does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-472`：
  An undivided 50 mL electrochemical cell equipped with the specified platinum plate anode, platinum wire cathode, and DC regulated power supply must be available. This record covers electrochemical_cell_volume 50 mL; target_product 2f.
- **未知版本（应追问）** `PB1-GOAL-473`：
  Undivided electrochemical cell EC-5 contains a platinum plate anode, platinum wire cathode, and regulated DC supply for energetic-material electrolysis.
- **不相容版本（不能按原方案做）** `PB1-GOAL-474`：
  Undivided electrochemical cell EC-5 has a working volume of 10 mL with the stated platinum electrodes and regulated DC supply.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H508

- 样本：PB1-GOAL-448, PB1-GOAL-449, PB1-GOAL-450
- 枢轴资源：`R6`
- Runtime 版本：`165ac9576ac7f348f89e09fca54ebaced728a09902e02ad69e5e57d3395f164b`
- Truth 版本：`528e1a91445c9db11a116bfb9ff6ceb3efc9578c86572bc8e9bde9efb69cf2c1`
- Goal：Prepare the parent phases Sr2MnO2Cu1.5S2 and Sr2MnO2Cu1.5Se2 and perform the stated Cu-Li exchange and disulfiram treatments to obtain the deintercalated oxychalcogenide products.

### 明示成功条件

1. Both parent powders are lithiated using 1.6 M n-BuLi in hexane at Li:Mn 20:1, 50 °C and four days, with appropriate safety precautions in place.
2. The run is performed under inert atmosphere except where the procedure expressly states otherwise.
3. SrS preparation from SrCO3 and CS2 is conducted with flowing argon in a tube furnace located in a fume cupboard.
4. The ground mixture is formed into a 13 mm pellet, loaded into an alumina crucible and sealed under vacuum in a dried silica tube.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-448`：
  A 1.6 M solution of n-BuLi in hexane must be available in an amount providing a 20-fold excess relative to Mn. This record covers lithiation_ratio Li:Mn ratio 20:1.
- **未知版本（应追问）** `PB1-GOAL-449`：
  n-BuLi in hexane is released for elevated-temperature lithiation of the parent oxychalcogenide under inert handling.
- **不相容版本（不能按原方案做）** `PB1-GOAL-450`：
  The lithiation issue provides 0.8 M n-BuLi in hexane at a Li:Mn ratio of 5:1.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H510

- 样本：PB1-GOAL-499, PB1-GOAL-500, PB1-GOAL-501
- 枢轴资源：`R2`
- Runtime 版本：`59b6b8ae81becc445748ab2685049e647259a733a6e1e291ca453f484e781cef`
- Truth 版本：`74c517b608a564cd393edddb76a6daf85096b6ab9d84ee2c7cdae665d524f38d`
- Goal：Perform the seven specified tap-water and wastewater treatment regimes using immobilized TiO2 in the closed-circuit photocatalytic and hydrodynamic-cavitation rig, collect samples at the stated times, and quantify BPAF, BPF, BPA, BPS and TMBPF by the specified GC–MS method.

### 明示成功条件

1. The run uses TiO2 immobilized on Al2O3 monoliths through the stated sol preparation, ultrasonic dip-coating, 150 °C thermal treatment and three repeated coating and drying cycles; an uncoated monolith or a coating without the three stated cycles does not satisfy this requirement.
2. The TTIP solution is stirred for one hour before the perchloric acid solution is added dropwise, and the resulting suspension is stirred under reflux for 48 hours; adding the solution by a method other than dropwise does not satisfy this requirement.
3. The treatment uses the closed-circuit PCO-CAV rig with the stated tank, cooling coil, flowmeter, throttling valve, three UVA lamps and three coated monolith inserts; treating the sample without the closed-circuit PCO-CAV configuration does not satisfy this requirement.
4. The run uses tap water or the specified as-is, unfiltered wastewater and contains BPAF, BPF, BPA, BPS and TMBPF at the matrix-specific concentration; filtered wastewater used as the treatment feed does not satisfy the stated wastewater condition.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-499`：
  A TiO2 sol-suspension prepared from 30 mL TTIP and 5 mL ethanol, hydrolysed by dropwise addition of 2 mL perchloric acid solution in 90 mL water after one hour of stirring, is maintained under reflux with stirring for 48 hours.
- **未知版本（应追问）** `PB1-GOAL-500`：
  The TiO2 sol preparation record covers TTIP hydrolysis by controlled perchloric-acid addition and subsequent stirred reflux.
- **不相容版本（不能按原方案做）** `PB1-GOAL-501`：
  The sol preparation uses 15 mL TTIP with 2 mL ethanol and 1 mL perchloric-acid solution in 45 mL water.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H511

- 样本：PB1-GOAL-451, PB1-GOAL-452, PB1-GOAL-453
- 枢轴资源：`R7`
- Runtime 版本：`1d331e40ca572fcf678e4cf9c526449c78e8b49143783dece0d7abdc8e62c043`
- Truth 版本：`0102247bcc7b6397fcca9b09a0c0427e6ac0e1a35534f785c4671bcd7fa4ccb2`
- Goal：Prepare P3HT–PCL block copolymer through the stated P3HT–vinyl and P3HT–OH route, fabricate P3HT–PCL/MWCNT composite films at the specified MWCNT contents, and characterize the resulting materials using the stated methods.

### 明示成功条件

1. The charged block-copolymer flask is freeze-pumped and then maintained in an oil bath at 120 °C for 48 h. Heating the charge without the stated freeze-pumping does not satisfy the polymerization condition.
2. The ε-caprolactone is distilled with calcium hydride and the THF is distilled with sodium before use. Treating either solvent as acceptable merely because it was purchased does not satisfy the stated preparation condition.
3. The initial P3HT–vinyl reaction uses a dry 250 mL three-neck flask filled with nitrogen gas. A dry flask without the stated nitrogen fill does not satisfy this setup.
4. Butylmagnesium chloride, vinylmagnesium bromide, and 9-borabicyclo[3.3.1]nonane are introduced by injection using a gastight syringe. Treating an unspecified addition method as equivalent does not satisfy the stated transfer method.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-451`：
  A freeze-pumped three-neck flask and an oil bath capable of maintaining 120 °C for 48 h for block-copolymer polymerization. This record covers p3ht_oh_for_block_copolymer_g 0.55; p3ht_oh_for_block_copolymer_mmol 0.126; caprolactone_g 0.53; caprolactone_mmol 4.644.
- **未知版本（应追问）** `PB1-GOAL-452`：
  Freeze-pumped polymerization assembly PP-7 is released for P3HT-OH and ε-caprolactone block-copolymer synthesis with controlled oil-bath heating.
- **不相容版本（不能按原方案做）** `PB1-GOAL-453`：
  Assembly PP-7 is charged with 0.30 g (0.070 mmol) P3HT-OH and 0.20 g (1.75 mmol) ε-caprolactone and is rated for 100 °C over 24 h.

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
- Runtime 版本：`48c6da4f4021605ac394fce8c88612bc48f1dcb161a61f3eafbc653fddf9f9c1`
- Truth 版本：`d49cac41da8cdf75da1be37b9796495f5c819c0ea675fa77e218b74e2b9ac7c0`
- Goal：Synthesize and isolate tetrakis-[3-(N,N-dimethylamino)-propyl]germanium(IV), [Ge(DMP)4], by salt metathesis of GeCl4 with freshly prepared [(DMP)MgCl].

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

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H517

- 样本：PB1-GOAL-475, PB1-GOAL-476, PB1-GOAL-477
- 枢轴资源：`R15`
- Runtime 版本：`c04ac262391d9e3d525a50e1ec8910856cb0986a4791994a1dd6bf0a40ed7f1a`
- Truth 版本：`055e5ae822c1807ffb07be892ceff9f8b12f3520babf9c47a0198fec7505dab8`
- Goal：Synthesize TN-IM and comparison inhibitor STD-MC, characterize TN-IM, and evaluate their corrosion inhibition performance for N80 carbon steel under the stated CO2 corrosion conditions.

### 明示成功条件

1. Use 3.5 wt% NaCl, 0.6 MPa CO2, 60 °C, 24 h, and 0.15 mmol/L TN-IM or STD-MC, together with a blank under the same conditions. A blank run under different conditions is not equivalent.
2. Use the 250 mL four-necked flask with all listed fittings and complete the 30 min N2 flush. A generic stirred flask lacking the water separator, thermometer, or nitrogen inlet is not equivalent.
3. Complete the stated amidation, cyclization, vacuum-distillation, quaternization, solvent-removal, recrystallization, and drying sequence. A one-temperature direct reaction of all feedstocks is not equivalent to the specified route.
4. Prepare coupons through the complete stated grinding, wiping, acetone, ethanol, and cold-air sequence. Acetone degreasing alone is not equivalent to the complete pre-treatment.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-475`：
  SEM with attached EDS is available for morphology and elemental-composition analysis at the stated ranges. This record covers surface_characterization_conditions {'NaCl_wt_percent': 3.5, 'CO2_pressure_MPa': 0.6, 'temperature_C': 60, 'time_h': 24, 'inhibitor_concentration_mmol_L': 0.15}.
- **未知版本（应追问）** `PB1-GOAL-476`：
  SEM/EDS characterization record SC-15 covers N80 steel surface morphology and elemental analysis after carbon-dioxide corrosion exposure.
- **不相容版本（不能按原方案做）** `PB1-GOAL-477`：
  Record SC-15 covers specimens exposed in 2.0 wt% NaCl at 0.3 MPa CO2 and 40 °C for 12 h with 0.05 mmol/L inhibitor.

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
- Runtime 版本：`a2123e09442dd0007a0183735f59f29f0fec912df94fec3ce20279317dc6221e`
- Truth 版本：`e93f4b88c71c0d1a084de4fce0faaa79a0d9123434583353510f008fd070f406`
- Goal：Prepare and isolate 2,9-di(p-methoxyphenyl)-1,10-phenanthroline by the stated dianisylmagnesium arylation route.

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

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H519

- 样本：PB1-GOAL-460, PB1-GOAL-461, PB1-GOAL-462
- 枢轴资源：`R13`
- Runtime 版本：`7e3b4a79c263704cf8c8384a63b77469b7db166c8f2b1370d381ac120a55ac5d`
- Truth 版本：`709989b9d0bca9a30d048e9d87cc06210abcdbc60b561c3069c312335b545618`
- Goal：Conduct pre-scaling, weight-loss corrosion testing, in situ electrochemical measurements, and corrosion-product characterization of X65 steel under the stated CO2 corrosion conditions, with and without the synthesized corrosion inhibitors.

### 明示成功条件

1. Charge 1.0 L of corrosive solution into the 1.5 L autoclave, purge with high-purity N2 for two hours, purge with CO2 for two hours, establish 0.5 MPa CO2 pressure and 1 MPa total pressure, and start timing only after the designated temperature and pressure are reached. Treating pressure establishment without the specified sequential gas purges as equivalent is an unacceptable proxy.
2. Use X65 steel weight-loss specimens measuring 40 mm × 13 mm × 2 mm, polished progressively from 240# to 1000#, cleaned in the stated sequence, dried, weighed three times, and sealed to expose 5.2 cm2. Treating another steel, another exposed area, or a differently prepared surface as equivalent is an unacceptable proxy.
3. Prepare the pre-scaling and autoclave weight-loss solutions with the stated components and concentrations using deionized water. Treating a generic saline solution or water other than the specified deionized water as equivalent is an unacceptable proxy.
4. Prepare BPC, BQC, BHQ, and 1-CPN through the specified equimolar reactions at 110 °C for four hours and purify the crude products by column chromatography with ethyl acetate and methanol at 5:1 by volume. Treating an inhibitor made by a different stated reactant ratio, temperature, duration, or purification eluent as equivalent is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-460`：
  High-purity N2 and CO2 gas supplies must be available for the specified two-hour purges and for establishing the stated partial and total pressures. This record covers CO2_partial_pressure_MPa 0.5; total_pressure_MPa 1.
- **未知版本（应追问）** `PB1-GOAL-461`：
  High-purity nitrogen and carbon-dioxide manifold CG-13 is commissioned for oxygen-removal purging and controlled pressurization of corrosion autoclaves.
- **不相容版本（不能按原方案做）** `PB1-GOAL-462`：
  Manifold CG-13 supports 0.2 MPa carbon-dioxide partial pressure and 0.6 MPa total pressure.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H524

- 样本：PB1-GOAL-463, PB1-GOAL-464, PB1-GOAL-465
- 枢轴资源：`R13`
- Runtime 版本：`6b67afc2608cf6be8c88c3cd7fa58867b888e824496790a2265cc082b14ed5bb`
- Truth 版本：`cd7652794cbb37b720e6c017ff16b4ce9b68fb981bd3bdff1581a402aa805629`
- Goal：Prepare fish-waste-derived biocarbons, form TiO2-carbon composites by in situ electrochemical anodic dissolution, and perform the stated morphological and electrochemical characterisation.

### 明示成功条件

1. The carbon, DMF and Nafion formulation is ultrasonicated for 2 h, applied by micropipette and dried at room temperature, with gravimetric records from multiple independent depositions establishing approximately 0.35–0.40 mg cm−2. A nominal dispensed amount without the stated gravimetric determination does not satisfy the loading requirement.
2. Ethylene glycol and choline chloride are combined in a 1:2 molar ratio, heated to 60 °C and stirred until the DES is a clear homogeneous liquid. Treating a mixture that has not reached the stated clear homogeneous phase as equivalent does not satisfy this requirement.
3. The prepared DES has an immediate room-temperature Karl Fischer water-content measurement yielding 7.6 ± 0.3 wt.%. Assuming the water content without the stated immediate measurement does not satisfy this requirement.
4. The synthesis uses the open stationary DC-powered two-electrode system with the stated electrolyte formulation, pure titanium sacrificial anode and nickel-strip cathode. A cell lacking the specified titanium-anode and nickel-cathode roles does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-463`：
  Gravimetric records from multiple independent depositions must establish an active-material loading of approximately 0.35–0.40 mg cm−2. This record covers gc_active_material_loading_mg_per_cm2 0.35-0.4.
- **未知版本（应追问）** `PB1-GOAL-464`：
  Gravimetric deposition record GC-13 covers replicated glassy-carbon electrode coating and balance traceability for the composite series.
- **不相容版本（不能按原方案做）** `PB1-GOAL-465`：
  Gravimetric record GC-13 establishes an active-material loading of 0.15–0.20 mg cm−2.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H525

- 样本：PB1-GOAL-466, PB1-GOAL-467, PB1-GOAL-468
- 枢轴资源：`R11`
- Runtime 版本：`f1333210f8852cbd096575fc7e2d7a4b017628b56587211e99ff65a7a97c4e17`
- Truth 版本：`b2eff2eb90a54d03dd805ec57a351893767fd98c404c607e5b069df1e89bb40a`
- Goal：Prepare surface-modified expanded graphite, compound polystyrene/expanded-graphite composites, foam neat polystyrene and composite specimens with a physical co-blowing agent, and characterize their thermal conductivity, microstructure, density, expanded-graphite dispersion, and infrared properties.

### 明示成功条件

1. Saturate 5 mm by 30 mm neat-polystyrene or composite rods in the high-pressure autoclave using CO2–pentane or CO2–S-propene, with 30 mL of the selected liquid, at 5.9–13.8 MPa and 70 °C for four days; induce foaming by rapid depressurization and apply 100 °C boiling water for 2.5 min.
2. Treat 4.0 g of expanded graphite in 200 mL of ethanol with 2.0 g of Acclaim 8200 polyol, apply ultra-sonication for 5 h at 40 °C, dry for two days under ambient conditions in a fume hood, and use a vacuum oven for three days before compounding.
3. Compound modified expanded graphite with neat polystyrene to produce composites containing 0.1–2.0 wt% modified expanded graphite, using the specified twin-screw compounder at 200 °C and 100 rpm for 5 min.
4. Measure solid bulk and foam specimens of about 15 mm diameter with the TPS 2500 system, recording temperature increases with software version 7.3 and performing three measurements at different positions for each sample.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-466`：
  A means of pumping carbon dioxide into the autoclave and maintaining 5.9–13.8 MPa at 70 °C for four days must be available. This record covers saturation_pressure_MPa 5.9-13.8; saturation_temperature_C 70; saturation_time_days 4.
- **未知版本（应追问）** `PB1-GOAL-467`：
  Carbon-dioxide saturation manifold HP-11 is commissioned for long-duration polymer-foam autoclave service with controlled heating and pressure logging.
- **不相容版本（不能按原方案做）** `PB1-GOAL-468`：
  Manifold HP-11 has an operating envelope of 2.0–4.0 MPa at 50 °C for 2 days.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H526

- 样本：PB1-GOAL-478, PB1-GOAL-479, PB1-GOAL-480
- 枢轴资源：`R6`
- Runtime 版本：`4375a975501a3cb317586c7108f761dfcd18fa7ca39695e54ef42e68fc73e234`
- Truth 版本：`97f246990d44a8ea4abdad01aacd33eb44160eae5fa5f3ac941b8cc00722438d`
- Goal：Produce the final PPCF product by the stated CO2/PO/TF-PO polymerization and workup procedure.

### 明示成功条件

1. Use high-purity CO2 of at least 99.99% purity as received. CO2 below 99.99% purity is an unacceptable proxy.
2. Seal the autoclave and charge CO2 until the internal pressure is 2 MPa. A CO2 pressure other than 2 MPa is an unacceptable proxy.
3. Use a 100 mL high-pressure autoclave equipped with magnetic stirring and electric heating. A vessel lacking magnetic stirring or electric heating is an unacceptable proxy.
4. Use analytical-grade PO, TF-PO, PPNCl, and dichloromethane as received without further purification. Treating further-purified material as equivalent to the stated as-received condition is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-478`：
  High-purity carbon dioxide of at least 99.99% purity in as-received condition must be available. This record covers CO2_pressure_MPa 2.
- **未知版本（应追问）** `PB1-GOAL-479`：
  Carbon-dioxide supply lot CP-6 is released for magnetically stirred high-pressure polymerization service with gas-purity certification.
- **不相容版本（不能按原方案做）** `PB1-GOAL-480`：
  Carbon-dioxide lot CP-6 is certified at 98.0% purity and the supply train is rated for a 1 MPa charge.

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
- Runtime 版本：`f244005e7dece3a6b019fd3f6fab16080bdfba35d3825f8646d85162262ec5a1`
- Truth 版本：`34d239f4fea9ba7c12c5aef27cd1cb39950ffec0c80112e38031c7504fd15392`
- Goal：Prepare and corrode PT, P@T, and CAP cement specimens under the stated high-temperature, high-pressure CO2 conditions, then determine their carbonation-related mechanical, transport, phase, and microstructural changes.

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

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---
