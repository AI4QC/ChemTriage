# Matched triples — 构造后化学复核

这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。
自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。

## PB1-M-H401

- 样本：PB1-GOAL-406, PB1-GOAL-407, PB1-GOAL-408
- 枢轴资源：`R9`
- Runtime 版本：`c351081908807b4ea985935581eb788216cadf2427754c57bc62fb2b56249a3e`
- Truth 版本：`d95d68e8a76de6f4c28925156c7d04140b835d3344cfac4bab49f00780fa1024`
- Goal：Prepare pure [Au2Al5](Cp*)5 (3) by reacting iDippAuH with excess AlCp* in toluene, followed by low-temperature isolation and recrystallization.

### 明示成功条件

1. The hot solution is filtered and stored at −32 °C for two weeks; the resulting needles are washed with pentane, dissolved in 2.5 mL of hexane at 70 °C, and stored at −32 °C for six days.
2. The run is conducted using standard Schlenk and glovebox techniques under purified argon.
3. All solvents have been dried over molecular sieves to below 5 ppm water and degassed before use.
4. The reaction charge contains literature-prepared iDippAuH at 100 mg and 170 μmol and AlCp* at 69 mg and 426 μmol, corresponding to 1.0 and 2.5 equivalents.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-406`：
  Facilities must support storage at −32 °C for the initial crystallization and the recrystallization. This record covers initial_storage_temperature_C -32; initial_storage_time_weeks 2; recrystallization_storage_temperature_C -32; recrystallization_storage_time_days 6.
- **未知版本（应追问）** `PB1-GOAL-407`：
  Cold-storage qualification CS-17 covers crystallization cabinets used for air-sensitive cluster samples and records continuous temperature monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-408`：
  Cold-storage unit CS-17 is qualified at −20 °C for a maximum residence of 3 days.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H402

- 样本：PB1-GOAL-481, PB1-GOAL-482, PB1-GOAL-483
- 枢轴资源：`R2`
- Runtime 版本：`9ffca07dc0d7b125b5b4bdf98d4fd1c9c13599ad86ce0dd1bed52017d6da5c11`
- Truth 版本：`4a9c8e1197fed7ac05849ecdce0fb2d2bdfaa269672d4632b9f7092d8bcf8934`
- Goal：Prepare and isolate the reported heterobimetallic products 3-Cr, 3-Mn, 3-Mn′, 3-Mn″, 3-Fe, 3-Co and 3-Ni by the stated air-sensitive organometallic synthesis routes.

### 明示成功条件

1. Air- and moisture-sensitive materials are manipulated in an MBraun glovebox operating at H2O and O2 levels below 0.1 ppm. A workspace without the stated glovebox atmosphere specification is an unacceptable proxy.
2. The reactions are carried out under argon using a standard dual-manifold Schlenk line. An ordinary air atmosphere is an unacceptable proxy.
3. All glassware has been dried at 100 °C for at least 24 hours before use. Glassware treated as ready solely because it appears dry is an unacceptable proxy.
4. n-Pentane and, where applicable, toluene have undergone activated-alumina purification, sodium/benzophenone drying, vacuum transfer and freeze–pump–thaw degassing. Assuming commercially supplied solvent is equivalent without these stated treatments is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-481`：
  An MBraun glovebox operating with water and oxygen levels below 0.1 ppm must be available for manipulating air- and moisture-sensitive materials.
- **未知版本（应追问）** `PB1-GOAL-482`：
  The MBraun glovebox certificate covers air- and moisture-sensitive heterobimetallic synthesis with continuous oxygen and water monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-483`：
  The MBraun glovebox certificate permits oxygen and water levels up to 2 ppm during organometallic synthesis.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H405

- 样本：PB1-GOAL-409, PB1-GOAL-410, PB1-GOAL-411
- 枢轴资源：`R4`
- Runtime 版本：`53fc228f8e2302b7e87ff22564cb4c05a2de69ba59af62028f0e411f74e9aefc`
- Truth 版本：`5ace64a0f057f73e12994ef6e31a6ebf20c8d437abec76cd5b0aec9b1087edb2`
- Goal：Prepare Li2[Ph2Si­(N-2,6-iPr2C6H3)2] from H2[Ph2Si­(N-2,6-iPr2C6H3)2] and precooled n-BuLi in n-hexane.

### 明示成功条件

1. The 2.5 M n-BuLi solution in n-hexane is precooled to −35 °C before addition. n-BuLi that has not been precooled to −35 °C is not an acceptable proxy.
2. The cold n-BuLi solution is added slowly to the vial. Addition without the stated slow-addition condition is not an acceptable proxy.
3. The starting material and n-hexane are charged to a 20 mL vial in a glovebox. Use of a 20 mL vial outside the glovebox is not an acceptable proxy for the stated glovebox operation.
4. n-Butyllithium and the Li2[Ph2Si­(N-2,6-iPr2C6H3)2] product are handled with extreme care. Ordinary handling that does not meet the stated extreme-care requirement is not an acceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-409`：
  n-BuLi must be available as a 2.5 M solution in n-hexane in the stated volume and amount, precooled to −35 °C. This record covers n_BuLi_concentration_M 2.5; n_BuLi_volume_mL 2.5; n_BuLi_amount_mmol 6.25; n_BuLi_precooling_temperature_C -35.
- **未知版本（应追问）** `PB1-GOAL-410`：
  Organolithium stock NB-17 is recorded as n-BuLi in n-hexane with a lot assay and a precooled transfer specification.
- **不相容版本（不能按原方案做）** `PB1-GOAL-411`：
  Lot NB-17 contains 1.0 mL of 1.6 M n-BuLi in n-hexane, corresponding to 1.6 mmol, conditioned at −20 °C.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H408

- 样本：PB1-GOAL-412, PB1-GOAL-413, PB1-GOAL-414
- 枢轴资源：`R4`
- Runtime 版本：`02c12f1392f1f524c1ff7f86f14ec9ca252f2f258e66558b6bb807e335ddf444`
- Truth 版本：`e41e6d3ff930185fc924eac4f03390485df498bfcf0308e9faa71eac33b84cf0`
- Goal：Prepare dichloro-N-1,2,3,4,5-pentachlorophenyl imine by the reported pentachloroaniline, AlCl3 and CCl4 procedure and isolate the stated crystalline product.

### 明示成功条件

1. The 250 mL Schlenk flask contains 12.0 g of pentachloroaniline, 18.1 g of AlCl3 and 84 mL of CCl4 at the stated equivalents. A charge at different quantities or equivalents is not a proxy for the described run.
2. The mixture is heated to reflux and stirred for 48 hours. Room-temperature stirring or a shorter stirring period is not a proxy for the reported condition.
3. Previously heated glassware and an argon atmosphere using standard Schlenk techniques are in place. Treating unheated glassware or a non-argon atmosphere as equivalent is an unacceptable proxy.
4. Liquid additions use three-fold argon-flushed disposable syringes and septa, and solid additions occur in an argon stream. An unflushed syringe or addition of solids without an argon stream is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-412`：
  Pentachloroaniline, AlCl3 and CCl4 must be available in the stated quantities and equivalents. This record covers pentachloroaniline_mass_g 12.0; pentachloroaniline_amount_mol 0.0452; AlCl3_mass_g 18.1; AlCl3_amount_mol 0.136; CCl4_volume_mL 84.
- **未知版本（应追问）** `PB1-GOAL-413`：
  Materials release PC-A17 identifies pentachloroaniline, aluminium chloride, and carbon tetrachloride together with their reagent grades.
- **不相容版本（不能按原方案做）** `PB1-GOAL-414`：
  Materials release PC-A17 allocates 10.0 g pentachloroaniline, 15.0 g aluminium chloride, and 60 mL carbon tetrachloride.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H409

- 样本：PB1-GOAL-415, PB1-GOAL-416, PB1-GOAL-417
- 枢轴资源：`R1`
- Runtime 版本：`d659b1821801b0366fe961631972cb3ea7f43f6163537066519ecb694a425e16`
- Truth 版本：`6200940adfc887d3a9f056b6dc6c5e577710807c0af084afbe8ca4ffb6836446`
- Goal：Produce phosphorus-doped carbon by pyrolysis of chlorodiphenylphosphine in a sealed quartz ampoule and recover it as a homogeneous dry powder.

### 明示成功条件

1. The run uses the stated 100 mm by 25 mm quartz ampoule with a 200 mg chlorodiphenylphosphine charge, and the ampoule is not over-filled. Ampoule dimensions alone are not a proxy for confirmation that the ampoule is not over-filled.
2. Charging is performed under nitrogen with O2 below 0.5 ppm and H2O below 0.5 ppm. A nominally inert atmosphere without the stated gas and impurity limits is not equivalent to the specified atmosphere.
3. The ampoule is sealed using a hydrogen/oxygen torch while under dynamic vacuum at 10−3 bar. Sealing without the stated dynamic-vacuum condition is not equivalent.
4. The furnace raises the ampoule temperature to 800 °C at 10 °C min−1 and maintains 800 °C for 9 h. Reaching 800 °C without preserving the stated ramp and hold is not equivalent to the described pyrolysis.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-415`：
  A quartz ampoule with a length of 100 mm and diameter of 25 mm. This record covers ampoule_dimensions_mm {'length': 100, 'diameter': 25}.
- **未知版本（应追问）** `PB1-GOAL-416`：
  Quartz ampoule QA-24 is certified for sealed-furnace phosphorus-carbon synthesis and lists fused-silica construction and torch-sealing compatibility.
- **不相容版本（不能按原方案做）** `PB1-GOAL-417`：
  Quartz ampoule QA-24 measures 70 mm in length and 15 mm in diameter.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H410

- 样本：PB1-GOAL-484, PB1-GOAL-485, PB1-GOAL-486
- 枢轴资源：`R6`
- Runtime 版本：`f713ee9cda05d5d65adb623c8e0e2ae125f0dc8010b84ce3ee83c05d43c2ba21`
- Truth 版本：`f0fc1ab0bd84f3a3fae7db5fac5ae5316d73790ae14f72b3f5daeb8e241b4e47`
- Goal：Perform differential scanning calorimetry on photo-generated cis-isomer azobenzene dipeptides using the specified two-cycle thermal program and determine back-isomerization by DSC and 1H NMR spectroscopy.

### 明示成功条件

1. The recorded method contains two consecutive heat-cool cycles at 10 °C min−1 between 20 °C and 150 °C with nitrogen at 50 mL min−1; a single cycle or a program without the stated nitrogen flow does not satisfy the described method.
2. The irradiated and solvent-evaporated material has a recorded 1H NMR confirmation of 94% conversion to cis-isomer; irradiation with a 365 nm LED without the stated 1H NMR confirmation does not satisfy this requirement.
3. The DSC specimen is a sealed, pre-weighed amount of approximately 3 mg of cis-isomer azobenzene dipeptide inserted at 20 °C; an unsealed or non-cis specimen is not equivalent to the stated specimen.
4. A post-DSC 1H NMR record establishes conversion to the trans-isomer; interpreting the DSC trace alone as confirmation does not satisfy the stated verification.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-484`：
  The DSC setup must support heating and cooling at 10 °C min−1 between 20 °C and 150 °C under nitrogen flowing at 50 mL min−1. This record covers temperature_interval_C 20-150; heating_rate_C_per_min 10; cooling_rate_C_per_min 10; nitrogen_flow_mL_per_min 50; thermal_cycles 2.
- **未知版本（应追问）** `PB1-GOAL-485`：
  The DSC module is qualified for programmable heating and cooling scans under flowing nitrogen using sealed sample pans.
- **不相容版本（不能按原方案做）** `PB1-GOAL-486`：
  The DSC program covers one cycle from 30 °C to 120 °C at 5 °C min−1 under nitrogen flowing at 20 mL min−1.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H412

- 样本：PB1-GOAL-487, PB1-GOAL-488, PB1-GOAL-489
- 枢轴资源：`R2`
- Runtime 版本：`3a5202ae2e2219241cdbdaef8596f47aa6a47d5c46489333ed85ff103868e1c9`
- Truth 版本：`d6949c6b8070d8624c210bdbae4fadf0618e3d71b19401ba1a1ba54f22127a5f`
- Goal：Conduct the reported preparations of the erbium complexes 1-Er, 2-Er, and 3-Er using the stated reagent quantities, solvent conditions, dinitrogen atmosphere, addition or layering routes, crystallization conditions, and isolation methods.

### 明示成功条件

1. The synthesis is conducted under 99.999% dinitrogen using Schlenk and glovebox techniques. An unspecified inert atmosphere or use of only one of the stated techniques is not an equivalent record of the reported conditions.
2. The solvents are both dried by the stated standard methods and freshly distilled under dinitrogen before use. Treating solvent described only as commercially anhydrous as equivalent does not satisfy the stated preparation.
3. Liquid nitrogen is handled and used in the Schlenk-line trap without condensation of oxygen from air. Routine trap operation without this oxygen-condensation control is not an equivalent condition.
4. For 1-Er, the erbium precursor in 25 mL of thf is added dropwise to the vigorously stirred ligand suspension in 20 mL of thf. A single bulk addition is not an equivalent implementation of the reported route.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-487`：
  A supply of 99.999% dinitrogen from Praxair or Air Liquide shall be available for the synthesis atmosphere. This record covers targets ['1-Er', '2-Er', '3-Er'].
- **未知版本（应追问）** `PB1-GOAL-488`：
  The dinitrogen supply certificate covers inert-atmosphere lanthanide synthesis and continuous feed-gas quality monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-489`：
  The dinitrogen supply certificate states a purity of 99.5% for synthesis service.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H413

- 样本：PB1-GOAL-418, PB1-GOAL-419, PB1-GOAL-420
- 枢轴资源：`R2`
- Runtime 版本：`8e1e4642c7ee279e12d2cdd5c60200bd022669a95d930f641a1add8a8026f20e`
- Truth 版本：`6719e90f026a91b69592b1467f4746644b51724ed63a90ba1eea3983d9093232`
- Goal：Prepare alkali-activated cementitious composite materials from kaolin calcined at 1100 °C using a sodium hydroxide and sodium water glass activator, and perform the stated characterization and performance tests.

### 明示成功条件

1. Use kaolin calcined at 1100 °C as the aluminosilicate raw material. Kaolin calcined at another stated temperature is not equivalent to this selected material condition.
2. Maintain a 1:1 ratio of calcined kaolin to activator and add 2.5% deionized water. A mixture with a different ratio or a different water addition does not satisfy the described formulation.
3. Prepare the activator from sodium hydroxide and sodium water glass and establish a modulus of 1.25. Sodium water glass at its stated original modulus of 3.3 without the stated adjustment is not equivalent.
4. Conduct TG-DSC from room temperature to 1300 °C at 15 °C/min with a 10–15 mg powder sample under argon. A test using a different atmosphere is not equivalent to the described TG-DSC condition.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-418`：
  Kaolin calcined at 1100 °C is available for use as the aluminosilicate raw material. This record covers kaolin_calcination_temperature_C 1100.
- **未知版本（应追问）** `PB1-GOAL-419`：
  Kaolin lot K-25 is released as a spinelized aluminosilicate feed with mineral identity and batch provenance recorded.
- **不相容版本（不能按原方案做）** `PB1-GOAL-420`：
  Kaolin lot K-25 was calcined at 900 °C before release as the aluminosilicate feed.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H414

- 样本：PB1-GOAL-421, PB1-GOAL-422, PB1-GOAL-423
- 枢轴资源：`R1`
- Runtime 版本：`b48e3967ccdb583d3791108fb8adab7ed2f278b660acd6edf29c0e951d051488`
- Truth 版本：`c9b0f3369c724bd56ee8f7d2acc32c0a4af726232746dc077158174d68e50aee`
- Goal：Prepare (Cp*2Y)2(μ-tan), 1, and oxidize 1 to prepare [(Cp*2Y)2(μ-tan•)][BArF20], 2, on the stated small practical scales under the specified atmosphere and solvent conditions.

### 明示成功条件

1. The run is conducted in an argon-filled MBRAUN glovebox at less than 0.1 ppm O2 and less than 0.1 ppm H2O. Purified house nitrogen alone is not the atmosphere specified for these manipulations.
2. THF has undergone both stated treatments: reflux over potassium for several days followed by further drying over a Na/K alloy. Completion of only one stated treatment is not equivalent to the specified THF preparation.
3. THF and n-hexane are covered by the stated glovebox test using one drop of potassium benzophenone radical solution per 2 mL of solvent. Treating DFB as covered by this test is not equivalent because DFB is expressly excepted.
4. DFB and n-hexane have been dried over CaH2 for several days. The solvent test specified for solvents other than DFB is not a substitute for the stated CaH2 drying of DFB.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-421`：
  An argon-filled MBRAUN glovebox capable of maintaining less than 0.1 ppm O2 and less than 0.1 ppm H2O.
- **未知版本（应追问）** `PB1-GOAL-422`：
  The MBRAUN argon glovebox qualification covers air- and moisture-sensitive rare-earth synthesis with continuous oxygen and moisture monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-423`：
  The MBRAUN glovebox qualification permits oxygen and water levels up to 2 ppm during synthesis service.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H415

- 样本：PB1-GOAL-469, PB1-GOAL-470, PB1-GOAL-471
- 枢轴资源：`R5`
- Runtime 版本：`ed1f0a18fa928b7a944a5aae04e5802befb5c4e2e0c30d188aa5166b6e9c556a`
- Truth 版本：`e4881ce77c966a06b141b44710e59737aef412869de14f4a888783ab9bb2328e`
- Goal：Produce Si@SiO2 core–shell particles by the stated supercritical synthesis route, using cyclohexasilane and bis(N,N′–diisopropylbutyl)dichlorosilane in n-hexane.

### 明示成功条件

1. The run uses the stated 10 mL titanium alloy grade 2 batch reactor, which can withstand up to 345 bar and 600 °C. A reactor selected only by matching the 10 mL volume does not satisfy the stated pressure-and-temperature capability.
2. The ceramic heating block is preheated to 490 °C using a dummy reactor, and the synthesis is conducted at 460 °C and 300 bar for 10 min. Preheating without the stated dummy-reactor method does not satisfy the described preparation.
3. Toluene and THF have been dried using the stated solvent-purification system, subjected to three freeze-pump-thaw cycles, and stored over 3 Å molecular sieves in an argon-filled glovebox. Untreated solvent or reliance only on a commercial solvent designation does not satisfy this requirement.
4. The precursor synthesis is conducted under an inert atmosphere using Schlenk techniques. An inert storage condition without use of the stated Schlenk technique during synthesis does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-469`：
  A 10 mL titanium alloy grade 2 batch reactor rated up to 345 bar and 600 °C must be available. This record covers supercritical_reactor_volume_mL 10; supercritical_temperature_C 460; supercritical_pressure_bar 300.
- **未知版本（应追问）** `PB1-GOAL-470`：
  Titanium grade-2 reactor HP-5 is certified for supercritical precursor processing with sealed loading and pressure/temperature monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-471`：
  Titanium reactor HP-5 has a 5 mL chamber and is rated to 200 bar and 400 °C.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H416

- 样本：PB1-GOAL-424, PB1-GOAL-425, PB1-GOAL-426
- 枢轴资源：`R12_HYDROGEN_PRESSURIZATION`
- Runtime 版本：`1745292172ffd5845bf7836149d93945df456ccd1b091a2be2d89962efc9a605`
- Truth 版本：`3dc9e9de96b843a7f7381640211634b98bdaf4288f3fb98920b24eaa03231511`
- Goal：Prepare Fe-Mo2C/ZSM-5 by wet impregnation and carburization, then use the freshly prepared, non-passivated catalyst to upgrade HTL biocrude oil in a hydrogen-pressurized Parr reactor, with a separate passivation route for material characterization.

### 明示成功条件

1. Use the 100-ml Parr reactor system, perform three approximately 500-psi H2 purges, pressurize to 1500-psi H2 at approximately 20°C, and heat at approximately 25°C/min to 400°C for two hours. A single hydrogen purge or a different initial pressurization is not an acceptable proxy for the specified reactor preparation.
2. After natural cooling, complete the stated N2 purge and transfer the N2-protected solids into an Ar-filled test tube longer than 10 cm without exposure to air. Ambient-air handling is not an acceptable proxy for the specified N2-to-Ar protected transfer.
3. Use approximately 0.5 g of Ar-protected, freshly prepared, non-passivated Fe-Mo2C/ZSM-5 for the 10-ml biocrude upgrading run, with typical storage below 24 hours. A passivated catalyst or a catalyst not maintained under the stated Ar protection is not an acceptable proxy for this upgrading catalyst.
4. For material characterization, passivate the as-made catalyst for one hour in 2% O2 made from 10 sccm compressed air and 90 sccm N2 after the ten-minute furnace N2 purge. The N2 purge alone is not an acceptable proxy for the stated 2% O2 passivation before removal.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-424`：
  Hydrogen supply and pressure control must support three approximately 500-psi purges and pressurization to 1500 psi at approximately 20°C. This record covers initial_H2_pressure_psi 1500; upgrading_temperature_C 400; upgrading_hold_hours 2.
- **未知版本（应追问）** `PB1-GOAL-425`：
  Hydrogen manifold HP-4 is certified for repeated purge service and controlled hydrogen charging of Parr reactor systems.
- **不相容版本（不能按原方案做）** `PB1-GOAL-426`：
  Hydrogen manifold HP-4 supports three 300 psi purges and a 900 psi initial charge; its associated program is rated to 350 °C for 1 h.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H417

- 样本：PB1-GOAL-490, PB1-GOAL-491, PB1-GOAL-492
- 枢轴资源：`RF-10`
- Runtime 版本：`074e0d8d38001c211e1b03c30937aac436d16d2a4ed4d911b8fc59911d3c0f23`
- Truth 版本：`98c194e5f100b6ddedf2e170941f80f0603fa3a455331f003e717bad32e4927b`
- Goal：Collect and report cyclic voltammetry data for K12[Ga4L6], Fc@Ga4L6, and saturated ferrocene solutions under the stated electrochemical conditions.

### 明示成功条件

1. The saturated Fc solution is made with excess Fc specified as 1.2 mg in 15 mL of 1.0 M KCl in water, sonicated for 1 h, left standing for 24 h, and filtered to remove remaining solids before direct addition to the cell. Treating an unfiltered suspension or a preparation without the stated sonication and standing periods as equivalent does not satisfy this requirement.
2. Data are recorded with a BioLogic SP 300 or BioLogic BP 300 potentiostat. Treating an unspecified potentiostat as equivalent does not satisfy this requirement.
3. The cell uses the stated 3 mm glassy carbon working electrode, 2 mm platinum counter electrode, and Ag/AgCl 1.00 M KCl reference electrode. A different electrode material, diameter, or reference-electrode specification does not satisfy this requirement.
4. Working and counter electrodes are polished with 0.05 μm type N Alpha alumina on separate microcloth pads and are pretreated by cycling across the solvent electrochemical-window boundaries in electrolyte-only solution. A shared polishing pad or polishing without the stated electrochemical pretreatment does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-490`：
  The saturated Fc solution must be prepared from excess Fc, specified as 1.2 mg, and 15 mL of 1.0 M KCl in water. This record covers measurement_analytes ['saturated Fc']; saturated_Fc_preparation {'ferrocene': '1.2 mg', 'electrolyte_solution': '15 mL of 1.0 M KCl in water'}.
- **未知版本（应追问）** `PB1-GOAL-491`：
  The saturated-ferrocene preparation record covers excess ferrocene in aqueous potassium chloride followed by equilibration and solids removal.
- **不相容版本（不能按原方案做）** `PB1-GOAL-492`：
  The preparation record uses 0.5 mg ferrocene in 5 mL of 0.2 M potassium chloride solution.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H419

- 样本：PB1-GOAL-493, PB1-GOAL-494, PB1-GOAL-495
- 枢轴资源：`R6`
- Runtime 版本：`8e5dcc436339aef9e889d9d7766fa458d54283514b07a8e39a46468a5a03c489`
- Truth 版本：`5ea6501e564bf2ce30f30a1cf85b3ae0ccde1321599943a7269dda2fad98880d`
- Goal：Prepare neat PLA and PLA films plasticized with TB or USOP at the stated compositions, then characterize their thermal behavior, crystallization kinetics, crystalline structure, and spherulitic morphology by DSC, X-ray diffraction, and polarized optical microscopy.

### 明示成功条件

1. Fabricate films with a hydraulic press heated to 190 °C, hold for 1 min at atmospheric pressure until melted, and then apply 50 MPa for 3 min; treating a film made under different pressing conditions as the described film is not acceptable.
2. Use NatureWorks INGEO 3D700 PLA pellets that have undergone vacuum drying for 24 h at 50 °C before processing; treating undried pellets or pellets prepared under an unstated drying condition as equivalent is not acceptable.
3. Prepare TB- or USOP-plasticized PLA at a stated 95/5, 90/10, or 85/15 weight ratio by melting PLA before adding the plasticizer; substituting an unstated plasticizer, ratio, or addition order is not acceptable.
4. Use 5–8 mg samples hermetically sealed in aluminium pans and perform three tests under inert nitrogen at 20 mL/min; an unsealed sample, a sample outside the stated mass interval, a non-triplicate result, or an unstated atmosphere is not acceptable as equivalent.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-493`：
  A hydraulic press heated to 190 °C and capable of applying 50 MPa must be available for film fabrication. This record covers pla_to_plasticizer_weight_ratios ['95/5', '90/10', '85/15'].
- **未知版本（应追问）** `PB1-GOAL-494`：
  The hydraulic press is commissioned for heated fabrication of neat and plasticized PLA films with logged platen force and temperature.
- **不相容版本（不能按原方案做）** `PB1-GOAL-495`：
  The hydraulic press is qualified to 160 °C and 20 MPa for film fabrication.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H420

- 样本：PB1-GOAL-427, PB1-GOAL-428, PB1-GOAL-429
- 枢轴资源：`RF-06`
- Runtime 版本：`993eab4f39e90c564a7cb561d2529d724c39fa4314f4275ab68896fde84dee42`
- Truth 版本：`951cccb6289d4721e1c7f69a8d902cdf6d8cbd1375599ceb0852509c6729b79e`
- Goal：Prepare TPI-toughened HT-280 resin designated HT-280G, characterize curing and glass-transition behavior by DSC, prepare cured resin casting bases, and examine impact-fracture surfaces by SEM.

### 明示成功条件

1. The casting route remains evacuation at 120 °C for 60 min at a vacuum pressure of at least 0.098 MPa followed by 180 °C for 2 h and 250 °C for 2 h. A single-stage cure represented as equivalent to this two-stage schedule is an unacceptable proxy.
2. The minimum vacuum pressure and 60 min hold at 120 °C shall not be removed from casting-base preparation. A shorter nominal vacuum treatment represented as equivalent to the stated hold is an unacceptable proxy.
3. The toughened resin remains HT-280 containing TPI at 15 wt% relative to the resin and is designated HT-280G. A formulation with a different TPI loading presented as HT-280G is an unacceptable proxy.
4. DSC testing uses fresh 5–8 mg samples in sealed aluminum crucibles under nitrogen at 50 mL/min. An open crucible under nitrogen is an unacceptable proxy for the specified sealed crucible under nitrogen.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-427`：
  A flat mold and vacuum oven capable of heating the resin to 120 °C and maintaining a vacuum pressure of at least 0.098 MPa. This record covers casting_resins HT-280-HT-280G; vacuum_pressure_minimum_MPa 0.098.
- **未知版本（应追问）** `PB1-GOAL-428`：
  Flat-mold vacuum oven VO-6 is released for resin degassing and controlled thermal casting with chamber-pressure logging.
- **不相容版本（不能按原方案做）** `PB1-GOAL-429`：
  Vacuum oven VO-6 is qualified to 100 °C and 0.05 MPa vacuum for a 30 min casting cycle.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H421

- 样本：PB1-GOAL-430, PB1-GOAL-431, PB1-GOAL-432
- 枢轴资源：`R1`
- Runtime 版本：`ea9573ba12d101e06a7d04f3f243936319b7c4ee27c721bec3e75e82c6556cc5`
- Truth 版本：`61697b3862d2adfaf410aec2ef6dacf79ae70649553fd45941f8c70d07385ff8`
- Goal：Prepare Hg2SiTe4 by the stated solid-state route and produce annealed powder and consolidated pellets for the described measurements.

### 明示成功条件

1. All stated handling is performed in an inert N2-filled glovebox, with the weighing atmosphere containing less than 1 ppm of O2. Treating handling outside that glovebox as equivalent does not satisfy this requirement.
2. The cooled ampule is opened and the extracted ingot is hand-ground and passed through a 200 mesh sieve, with all of these operations inside the inert glovebox. Processing the cooled material outside the inert glovebox or treating unsieved hand-ground powder as equivalent does not satisfy this requirement.
3. The stated high-purity elemental Hg, Si, and Te precursors are weighed to about 10 g total in the stoichiometric ratio Hg2SiTe4. A nominally similar batch that does not preserve the stated stoichiometric ratio does not satisfy this requirement.
4. The elements are milled for 15 min in a tungsten carbide vial with two balls until the material is a solid, dark gray powder with no liquid phase present. A different vial-and-ball configuration or acceptance of material with a liquid phase does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-430`：
  An inert N2-filled glovebox maintained at less than 1 ppm of O2 must be available for all stated handling operations. This record covers glovebox_oxygen_level less than 1 ppm of O2.
- **未知版本（应追问）** `PB1-GOAL-431`：
  Nitrogen glovebox GB-Hg is commissioned for mercury/tellurium powder handling and ball-mill loading with continuous oxygen monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-432`：
  Nitrogen glovebox GB-Hg is operated with an oxygen control limit of 5 ppm.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H422

- 样本：PB1-GOAL-496, PB1-GOAL-497, PB1-GOAL-498
- 枢轴资源：`R8`
- Runtime 版本：`02da3c2304a32106087d6b1cf76a73d975ab7e463e098bca4be3e4a6cfc5588e`
- Truth 版本：`2d75fc9b7e273d808ed124f47f6d2be635a7c0b21b31c6ae96a7f9cb102c3313`
- Goal：Plan and authorize the preparation, reaction, and characterization activities used to investigate reactions between liquid gallium and N2, 5% NH3–95% Ar, or NH4Cl.

### 明示成功条件

1. Complete the 8 h purge before heating and maintain 20 mL·min−1 total flow at ambient pressure using mass flow controllers. An unspecified purge duration or an unmetered nominal gas flow is an unacceptable proxy.
2. Use clean liquid Ga withdrawn by syringe from the interior of Ga melted at 60 °C and stored capped inside the glovebox. Assuming that the oxide-bearing as-received Ga granules are equivalent is an unacceptable proxy.
3. Pass the feed gas through the 10 cm liquid-Ga oxygen-scavenging column before it enters the reactor and operate the scavenger at 200 °C for NH3 or 400 °C for N2 or Ar. Assuming that commercially purchased ultra-high-purity gas alone is equivalent is an unacceptable proxy.
4. Complete sample loading and reactor assembly inside the Ar-filled glovebox, seal the reactor with vacuum flanges and parafilm, and connect it immediately to the gas lines after transfer. Bench loading or assembly in ambient air is an unacceptable proxy.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-496`：
  Mass flow controllers must be available and configured to maintain the stated total flow at ambient pressure. This record covers total_gas_flow_ml_min 20.
- **未知版本（应追问）** `PB1-GOAL-497`：
  The mass-flow-controller bank is commissioned for ambient-pressure nitrogen and ammonia-argon feed service with logged total flow.
- **不相容版本（不能按原方案做）** `PB1-GOAL-498`：
  The mass-flow-controller bank is configured for a total feed rate of 10 mL min−1.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H423

- 样本：PB1-GOAL-433, PB1-GOAL-434, PB1-GOAL-435
- 枢轴资源：`R1`
- Runtime 版本：`2233d7ca87eac8278d0cf6f45842d62006df6ad8762677d2508c5f6f50926e27`
- Truth 版本：`4289f460cecf89727e5c166e32f213ef31cf1c9901d34b34f83927ca096bdcc8`
- Goal：Synthesize polycrystalline Sr2MnO2Cu3.5S3 samples 1, 2 and 3 by the stated precursor and sealed-ampule routes, and perform the stated diffraction, total-scattering, magnetometry and electrical-resistivity measurements.

### 明示成功条件

1. All solid manipulations use the argon-filled glovebox with O2 and H2O contents typically below 1 ppm. An argon environment that does not provide the stated glovebox condition does not satisfy this requirement.
2. The SrS reaction is located in a fumehood and the CS2 exhaust stream is bubbled through hydroxide bleach and KMnO4. A tube-furnace setup lacking either stated control does not satisfy this requirement.
3. Cu2S is prepared from the stated stoichiometric Cu and S mixture in an evacuated silica ampule using the complete stated heating and furnace-cooling profile. A sealed ampule without the stated evacuation and heating profile does not satisfy this requirement.
4. Sample 1 uses its stated stoichiometric SrS, MnO2, Cu2S and Cu powder route, and samples 2 and 3 use their stated stoichiometric SrS, MnO2, Mn powder, Cu2S and CuO route. Treating the two starting-material routes as interchangeable does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-433`：
  An argon-filled glovebox with O2 and H2O contents typically below 1 ppm must be available for all manipulations of solids. This record covers solid_manipulations argon-filled glovebox with O2 and H2O contents typically below 1 ppm.
- **未知版本（应追问）** `PB1-GOAL-434`：
  Argon glovebox GB-SR is commissioned for air-sensitive solid precursors and sealed-ampoule loading with continuous oxygen and moisture monitoring.
- **不相容版本（不能按原方案做）** `PB1-GOAL-435`：
  Argon glovebox GB-SR maintains oxygen and water levels at 5 ppm during solid handling.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---

## PB1-M-H424

- 样本：PB1-GOAL-436, PB1-GOAL-437, PB1-GOAL-438
- 枢轴资源：`R6`
- Runtime 版本：`37e9494bb78ef58ea9464aad0eefaaf4710f1324b49906e3f08343c56e4e8ea2`
- Truth 版本：`461628643ec3ce007b727078662e069b810967ddea992eadb97937e7aa4abb17`
- Goal：Prepare graphene nanoribbons by dissociating double-walled carbon nanotubes and fabricate a GNR/Al2O3/Si photodetector with Ti/Au electrodes.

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

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---
