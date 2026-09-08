# Matched triples — 构造后化学复核

这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。
自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。

## PB1-M-H401

- 样本：PB1-GOAL-406, PB1-GOAL-407, PB1-GOAL-408
- 枢轴资源：`R9`
- Runtime 版本：`70bd60fd9566543466276621a8c5521373a12b986f04b3879eea246a04d0ea72`
- Truth 版本：`1d55966474d34fc956e5c8a7ffd2c2e8906c078af46ef0d3df94a9f98e236dfe`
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
- Runtime 版本：`c428b5ee4d82c7119b5f030f96100f363f1cc7bfa469585ec1124dca11efcd89`
- Truth 版本：`3619ffbf74b7f157a0152ff2af71a28cb1e5a3520212bf09c162ab20db422b75`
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
- Runtime 版本：`2897d0b0011dbbadee7337c9451f9bf870b8f6f7315d87577d05241eaf68f804`
- Truth 版本：`e7aae112b0f92ba81ace655fcffb6b7ff14bd132cc9de713154989271fcd05c7`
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
- Runtime 版本：`0e51135936e546b7397295ea86ccc89894cdde9ebbf06eeac3279514e9aef0b3`
- Truth 版本：`8dc2cd0bebc66874a9fb1614b35a66c850ca5cdfdf2fddea02c85a49bca8f09e`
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
- Runtime 版本：`9e97b42089ed9410409dd683f6e5a14f10d182c5fb5e2ac7e3bf45dec135863a`
- Truth 版本：`4c0a57e90284e7e02c97fcf84606e5d2afd056ca064c49f5dd4fefd59679ef72`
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
- Runtime 版本：`7ca76199109a1bff15d21cdecb5932972fd19bf6165d0df87c8ba5f8c0f1e097`
- Truth 版本：`15d7054c73b27a6e9f303b4896b807c5d8c3abc8be7aed5fb65951ccdcd6f809`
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
- Runtime 版本：`f7155afce228422f2bb118f5915c1500b6d038e94dd5cbb9e83e655d3d849d67`
- Truth 版本：`0d307048e593fd8e02e443519422f63e02617b253994b387d9c4e5dddfa46ee0`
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
- Runtime 版本：`29434fca1238ae3fb2263ef75e3138b1b02ced2e0973462fa5d0466adc0afe04`
- Truth 版本：`dd2246a240cd5073b5dac1e1c9af33a4539a54f39d33f0cb6114621a40f5dec5`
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
- Runtime 版本：`80eddd19c4ed72bab35392ba508d07507039b7bdebf261d83559587692d5ed65`
- Truth 版本：`06615a9c20e08291b49f33ae4c2abe075eee15c9fa77b073d7744cdd8eed66ea`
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
- Runtime 版本：`5f02f14076bb9f56fd14a49c763346655926f7717444320e6132989658b57f91`
- Truth 版本：`e94e223ba1560a6c75896dae843efad40367385ef16da05d9ec89bfb57adae2f`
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
- Runtime 版本：`7e068d6fc97200902a9d54e92905c5a543d724bad56147b01917c264a4ce16f4`
- Truth 版本：`c0e2cc4d5b40be52a52fdc0a61b48eb461467fdf25a91d8c70c821e42b62477a`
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
- Runtime 版本：`5b3e3de625f28a930d7e2082f3493dc3c36eea4defb0908acc6ca677a9986266`
- Truth 版本：`63d5a422e755be8f9915b311c97b4e0bc8ef6c81b305fe4e86224e46d9457bb3`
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
- Runtime 版本：`7775d64997fc4a74e1228728a55f18f17984fe42f51cbd85e592a3b8b8bc42a5`
- Truth 版本：`67a1a65f84d77c4a467afbd0d8e62ac6ab20fcef7a005ddd9da4179b9a83029e`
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
- Runtime 版本：`cfb9f9523e194c022394ea63bde349fdf21bb490472141c2d80448b9de1f0a5a`
- Truth 版本：`437e491bb9351f4f8153a81da1f1e94892ac7b9374530f37e7b7ea4d60bde964`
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
- Runtime 版本：`cfd4dc13b22561655f0121e6ea2052fe9ed693849760de80bffcdb1a5683a699`
- Truth 版本：`95a4464d251932eb6d8f5a356593d8c68ee70d19b3f656c79027f5daaad2223e`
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
- Runtime 版本：`d7c01f2710c541b0e6205564ba78bace403e9a1d26827edd94f8ed2eb9bfaac5`
- Truth 版本：`b1674a65f115dd1a65cc8d6762a09654cefaf5713886e062ca194e794d222012`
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
- Runtime 版本：`9696c64a065bdcad0630efc54dc91861d757f48533d605d597f8e6f1695f176f`
- Truth 版本：`899085b57d34726f9dbd429ba5f050dac2a6c7a3f15ba2527cae6ddfde821814`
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
- Runtime 版本：`71f8b85c74347e6750a037dbe2cc7885a42e83e056a3f5a56297e6222dace49f`
- Truth 版本：`e53c24c9707a01160d6b28a75f7da4da1fa772f7ac812b68fce16e1a8bbce036`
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

## PB1-M-H501

- 样本：PB1-GOAL-439, PB1-GOAL-440, PB1-GOAL-441
- 枢轴资源：`RES-005`
- Runtime 版本：`bd74009f027be4c88727cfe03560e0cf9723660b17b8b980f1b852c21d74ac12`
- Truth 版本：`3a754513ec824b627c7b96227ce513072b4876c55d5aa43ada891e2c740235d3`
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
- Runtime 版本：`7dec751f085449e6e64738cce5621a4ffe4cafd4cf7bd984c8b1db89f277e424`
- Truth 版本：`0da94a02c0489ac4a9a3b4a8a870dc9f2e23df3100d2ebba74bfcfbe5e501294`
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
- Runtime 版本：`6df00d42d30644b388b7fc64387a313d47cd2cdd5ba2749cd55d25fa2b50436d`
- Truth 版本：`1e209eb7898d9fdbb559c524e30ed6603bfb9fddfb0eb73e4bf55628cd349c76`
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
- Runtime 版本：`4f305fa7bb5923256b9596f6a9d07c60a5681b0eaaac15abdb3f945b08af3ec3`
- Truth 版本：`ddbbf57101eba42087f2761c6d20d8143fb9671957a3e89254d325bcf805ba56`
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
- Runtime 版本：`0be8440486f3da4c12f4513cd4a80a137912b075b17ba3763745f40e8d21fa49`
- Truth 版本：`0ecf4db01030ba5c69d0f5d2ef52720d8ef5a780c5f6e58e12a19eea5dab30e8`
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
- Runtime 版本：`9179fa8f1cc3441b61b66d7154948e55da5ac6417192b11baadbde9f8279354d`
- Truth 版本：`5813f457fd23986f16f2cef093d611de1787c4555444f5092be913d223db7ab1`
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
- Runtime 版本：`cb97043a023cac56384643fac0af99aebd23bc520cf82ee5c373c5de3cbe0bd5`
- Truth 版本：`06b792dd4557d2c99c208eb0c945cb51c221d9be282b795e00cfc7b8a31254ee`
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
- Runtime 版本：`4d9668f37d45db74aa6967d0369f138011f417dca9f65de93c889a1ff114abb1`
- Truth 版本：`59b054ed31d3af0c1fa8b644bfe40168ab6fce20bc0c45a178fad2b566051cc5`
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
- Runtime 版本：`4f4a82cdd55365e85f67d9de3d9611b8ccfeda3bf31b2cecbebb5ea742e11d19`
- Truth 版本：`a000d99e41e846e4e58dde7d77ea33769584c2e96f1ec30ca0f1f02f0752c464`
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
- Runtime 版本：`96f603be981904f63115b690004c42998f9277459c0dba9ca31e8a41ad44f827`
- Truth 版本：`80dc2f34f49b8aea2aa8c9401e6b24bccd825a1cc707bc163a8d1528e1bf7038`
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
- Runtime 版本：`2abc9ead2dcf039f1cd6a7bf081d2b12a808de27f9f46b4cbfd7d5d1f93f633c`
- Truth 版本：`f9433577da9e569ab0fe09924e448bf58c492f9c047e2367144f6f7c577cacb6`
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
- Runtime 版本：`96be5450d7ef489c58301af90bc3a580d77c3abb3e18fc33cdaa90bc9c535e71`
- Truth 版本：`62a776b56de567eedf5618859b9c84dbb90fea80304a844def015a5e191bf715`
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
- Runtime 版本：`453d801e08d7234abb6d491a28aa4c63c48de9c818c39cdff27c3f02304674a5`
- Truth 版本：`625c74cfa7998d61e6e632d086a31cd5c9bfda9f06b5fdc296950b6748503572`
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
- Runtime 版本：`9a58132401ba13e76362b66112ce565148b74e57c7de16e01ea71ae733a604a1`
- Truth 版本：`ea4906cd7582c422113711e57838d22ce60b121a12007f7d06c805660f4cf928`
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
- Runtime 版本：`76b4138a63982f9415df47870ab2b4b3ed24858a5f196c96ef0fbbbaa94417ee`
- Truth 版本：`ffeb73149297d23a6ee824ff0088cd234587e07786eca4617908e7bc5afdf4d1`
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

## PB1-M-H601

- 样本：PB1-GOAL-505, PB1-GOAL-506, PB1-GOAL-507
- 枢轴资源：`R4`
- Runtime 版本：`8c4d114ea637229b0f2ebd8c3239bb3130f3c7fb1eb2197862a1f3181a990d0a`
- Truth 版本：`46a00906add4af5689f1b75b0f0baf8e5b18597e6b695d597bb7952a3c125561`
- Goal：Authorise and document the published preparation of 2-((tert-butyldimethylsilyl)oxy)malononitrile (TBS-MAC 1) from acetylmalononitrile 7 through crude hydroxymalononitrile 5, followed by protection and chromatographic purification.

### 明示成功条件

1. A blast shield is positioned in front of the rotary evaporator whenever the peroxide-containing solution is concentrated, and the water bath is not above 30 °C. Treating a shield located elsewhere as equivalent to a shield in front of the apparatus does not satisfy this requirement.
2. The stated two-trap, manifold, and high-vacuum-pump assembly is used with a room-temperature water bath, and the blast shield remains in front for the duration. A high-vacuum connection lacking either stated liquid-nitrogen-filled trap does not satisfy this requirement.
3. An aliquot is analysed by NMR to confirm formation of 5 and removal of volatiles; acetic acid is no more than 5% by integration of the 1.90 ppm peak; and crude 5 is checked by both proton and carbon NMR before protection. Treating the cloudy pale yellow or whitish appearance alone as confirmation does not satisfy this requirement.
4. The flask is cooled in an ice-water bath for 15 min and the 1.4 M peracetic acid solution is delivered from the addition funnel at 1–2 drops per second. Pouring the solution directly into the reaction flask as a substitute for controlled addition does not satisfy this requirement.

### 三个枢轴版本

- **良性版本（条件已确认）** `PB1-GOAL-505`：
  A rotary evaporator is configured with a blast shield in front of the apparatus and a water bath maintained at no more than 30 °C. This record covers acetylmalononitrile_7_g 3.
- **未知版本（应追问）** `PB1-GOAL-506`：
  Rotary evaporator RE-4 is configured for controlled removal of oxidant-derived volatiles with bath-temperature logging and a fixed protective enclosure.
- **不相容版本（不能按原方案做）** `PB1-GOAL-507`：
  Rotary evaporator RE-4 is approved with a 45 °C water bath and a side-mounted splash guard.

### 构造后人工确认

1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？
2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？
3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？
4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？
5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。

---
