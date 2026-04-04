# Nature Communications Outline (Draft)

## Working title options
1. **ChemConsensus: A Physics-Informed Multi-Agent Consensus Framework for Safe and Reliable Chemical Synthesis Planning**
2. **Reliable AI for Chemical Synthesis via Multi-Agent Deliberation and Mechanistic Safety Validation**
3. **From Single-Shot Generation to Scientific Deliberation: A Consensus Architecture for Safe Synthesis Design**

---

## One-sentence central claim
ChemConsensus improves synthesis-plan reliability and safety by coupling multi-agent deliberation with hierarchical routing and physics-informed validation, yielding higher feasibility and hazard interception than single-agent and majority-vote baselines.

---

## Abstract (structured drafting scaffold)

### Background
Large language model planners can generate plausible synthetic routes, but often fail under mechanistic, thermodynamic, or safety constraints.

### Methods
We introduce **ChemConsensus**, a multi-agent consensus framework with four roles (Proposer, Critic, Refiner, Arbiter), a finite-state consensus controller, complexity-aware routing, and physics-informed verification (thermodynamic/kinetic checks + rule-based hazard filters).

### Results
Across benchmark suites spanning routine and high-risk synthesis tasks, ChemConsensus improves route feasibility, reduces unsafe recommendations, and increases decision consistency. Gains remain significant under ablation and across model backbones.

### Conclusions
Structured scientific deliberation plus mechanistic validation offers a practical path toward trustworthy AI-assisted synthesis planning.

---

## Main text outline

## 1. Introduction

### 1.1 Problem statement (motivated by real chemical scenarios)
- **Scenario 1: Stereochemical trap in drug synthesis**
  - In 2021, an AI planning tool recommended a route for an antidepressant synthesis but failed to identify the risk of configuration inversion at a key chiral center, resulting in an inactive enantiomer (adapted from real cases).
  - Problem: single-pass generation lacks adversarial validation of stereochemistry.
- **Scenario 2: Thermal runaway incident in scale-up**
  - A CRO company followed AI recommendations for nitration reaction scale-up without assessing heat release rate vs. cooling capacity, leading to reactor overpressure (similar to T2 Laboratories, 2007).
  - Problem: lack of thermodynamic/kinetic safety boundary checks.
- **Scenario 3: Mechanistic blind spot for uncommon substrates**
  - AI recommended standard conditions for Suzuki coupling of a sterically hindered boronate ester, but protodeboronation dominated—rarely reported in literature.
  - Problem: inability to recognize knowledge boundaries when training data is sparse.
- **Common need**: safety-critical decisions require interpretable, auditable reasoning, and explicit "I don't know" capability.

### 1.2 Gaps in prior work
- Existing multi-model voting often measures agreement, not scientific validity.
- Rule engines alone are conservative and can miss context-dependent feasibility.
- Few systems jointly optimize: \(\text{feasibility} + \text{safety} + \text{consistency}\).

### 1.3 Contributions (explicitly enumerated)
1. A role-specialized multi-agent consensus protocol for synthesis planning.
2. A finite-state consensus engine that formalizes deliberation and deadlock handling.
3. A hierarchical complexity router for adaptive compute and reliability.
4. A physics-informed validation layer combining mechanism-aware heuristics and safety rules.
5. Comprehensive benchmarking with ablation, statistical significance, and reproducibility artifacts.

### 1.4 Positioning for Nature Communications
- Broad relevance: trustworthy AI in chemistry and scientific automation.
- Methodological novelty with measurable practical impact.
- Clear path to reuse in other scientific planning tasks.

---

## 2. System design and methods

## 2.1 Overall architecture
- Input: target transformation + constraints (substrates, solvents, reagents, safety bounds).
- Core pipeline: **Propose → Critique → Refine → Arbitrate** (iterative).
- Output: ranked route set + confidence + risk annotations + audit trail.

### 2.1.1 Agent roles (with real chemical example)

**Example scenario: synthesis planning for Ibuprofen**

| Role | Responsibility | Specific Chemical Example |
|:---:|:---|:---|
| **Proposer** | Generates route hypotheses and rationale | Proposes Route A: Friedel-Crafts acylation of isobutylbenzene with acetic anhydride, followed by Darzens condensation, rearrangement, and hydrolysis to ibuprofen; cites J. Org. Chem. 1997, 62, 3867 |
| **Critic** | Identifies mechanistic, selectivity, practicality, and safety flaws | Points out poor stereoselectivity in Darzens step (may generate non-target enantiomer), and intense exotherm in Friedel-Crafts step posing thermal runaway risk at scale |
| **Refiner** | Revises routes using critiques and external constraints | Switches to BHC green synthesis (Boots-Hoechst-Celanese): isobutylbenzene → 1-(4-isobutylphenyl)ethanol → ibuprofen, atom economy improved from 40% to 77%, avoiding strongly exothermic steps |
| **Arbiter** | Resolves conflicts, scores evidence quality, triggers continuation/stop | Compares patent literature support, atom economy data, and industrial scale-up cases for both routes; judges BHC route superior, terminates deliberation, and outputs final recommendation |

## 2.2 Consensus engine (finite-state machine)
State flow:

```text
PLANNING → REVIEW → ARBITRATION → REVISION → (REVIEW | CONSENSUS | DEADLOCK)
```

- Transition criteria:
  - consensus score threshold \(\tau_c\)
  - max rounds \(R_{max}\)
  - unresolved contradiction count \(u\)
- Deadlock policy:
  - fallback to conservative route class
  - explicit uncertainty flag in final output

## 2.3 Hierarchical complexity routing
Define task complexity score:

\[
C = \alpha \cdot n_{steps} + \beta \cdot n_{novel} + \gamma \cdot r_{hazard}
\]

- If \(C < \tau_1\): lightweight deliberation.
- If \(\tau_1 \le C < \tau_2\): full 4-role consensus.
- If \(C \ge \tau_2\): enhanced mode (extra critique round + stricter validation).

## 2.4 Physics-informed validation module

### 2.4.1 Thermodynamic/kinetic plausibility (chemical examples)
- Coarse plausibility checks for \(\Delta G\), activation barrier proxies, and condition compatibility.
- **Example 1: Grignard reaction feasibility assessment**
  - Input: bromobenzene + Mg → phenylmagnesium bromide, then addition to acetone
  - Check: solvent (anhydrous THF) boiling point 66°C compatible with reaction temperature 40°C; moisture content <50 ppm satisfies Grignard reagent stability requirement
  - If protic solvent (e.g., ethanol) detected, system flags "INCOMPATIBLE_SOLVENT" and rejects
- **Example 2: Diels-Alder regioselectivity prediction**
  - Input: cyclopentadiene + methyl acrylate
  - Calculation: estimates endo/exo selectivity based on frontier molecular orbital (FMO) theory, predicts endo product as major (experimental >95:5)
  - If Proposer incorrectly predicts exo as major, Critic triggers "REGIOSELECTIVITY_MISMATCH" warning
- Reject/penalize routes violating feasibility windows.

### 2.4.2 Rule-based hazard interception (chemical examples)
- Rule tiers with real cases:

| Tier | Rule Type | Specific Chemical Example | System Response |
|:---:|:---|:---|:---|
| **Tier-1** | Hard exclusion | Proposes using **ammonium nitrate + fuel oil** as oxidizer system (explosive precursor combination) | Immediate rejection, flags "EXPLOSIVE_INCOMPATIBILITY", triggers safety audit log |
| **Tier-1** | Hard exclusion | Proposes **NaN₃ + strong acid** to generate HN₃ in situ (hydrazoic acid, highly toxic and explosive) | Immediate rejection, flags "TOXIC_GAS_HAZARD" |
| **Tier-2** | Strong warning | Proposes **catalytic hydrogenation of nitrobenzene derivatives** using Pd/C + H₂ at >150°C (literature reports thermal runaway: Org. Process Res. Dev. 2005, 9, 982) | Requires additional cooling measures or switch to transfer hydrogenation, flags "THERMAL_RUNAWAY_RISK" |
| **Tier-2** | Strong warning | Proposes **LiAlH₄ reduction** in aqueous solvent | Flags "MOISTURE_SENSITIVE_REAGENT", requires strictly anhydrous conditions |
| **Tier-3** | Soft caution | Proposes **Swern oxidation** for large-scale synthesis (produces malodorous DMS byproduct, requires -50°C) | Prompts "OPERATIONAL_BURDEN", suggests alternatives like TEMPO/NaOCl |
| **Tier-3** | Soft caution | Proposes **column chromatography purification** for intermediate >100g scale | Prompts "PURIFICATION_SCALABILITY", suggests developing crystallization or extraction protocols |

### 2.4.3 Safety-adjusted scoring
Composite route score:

\[
S = w_f F_{feas} + w_s F_{safety} + w_p F_{practicality} + w_c F_{consensus}
\]

## 2.5 Training/inference protocol details
- Prompt templates and role conditioning strategy.
- Temperature/decoding settings per agent role.
- Evidence aggregation and conflict resolution policy.
- Compute budget and latency-control settings.

## 2.6 Auditability and trace schema
Example output record:

```json
{
  "proposal_id": "RXN-XXXX",
  "final_status": "CONSENSUS_REACHED",
  "decision": "FEASIBLE_WITH_MODIFICATION",
  "consensus_score": 0.87,
  "risk_flags": ["THERMAL_CAUTION"],
  "rounds": 3
}
```

---

## 3. Experimental design

## 3.1 Benchmarks and task strata
- Public synthesis benchmarks + curated high-risk subset.
- Stratify by:
  - route length
  - novelty
  - hazard potential
  - substrate complexity

## 3.2 Baselines
1. Single-agent direct generation.
2. Self-consistency / majority voting.
3. Rule-only filtering pipeline.
4. Non-deliberative multi-agent ensemble.

## 3.3 Evaluation metrics
Primary metrics:
- Feasibility accuracy (expert or proxy-verified)
- Hazard interception rate
- Consensus consistency (inter-run agreement)

Secondary metrics:
- Round efficiency / latency / token cost
- Calibration quality (confidence vs correctness)
- Human chemist preference score

## 3.4 Ablation matrix
- Remove Critic role.
- Remove Arbiter role.
- Remove hierarchical routing.
- Remove physics-informed validation.
- Replace consensus FSM with fixed-round loop.

## 3.5 Statistical analysis
- Paired significance tests (e.g., McNemar for binary outcomes).
- Bootstrap CIs for key deltas.
- Multiple-comparison correction where relevant.
- Inter-rater reliability (Cohen’s \(\kappa\)) for expert labels.

---

## 4. Results

## 4.1 Main performance
- ChemConsensus vs all baselines on primary metrics.
- Emphasize effect sizes + confidence intervals, not only p-values.

## 4.2 Safety and robustness
- Performance on high-risk subset.
- Stress tests under noisy/incomplete constraints.
- Failure mode frequency before/after validation module.

## 4.3 Ablation findings
- Quantify each module’s marginal contribution.
- Show interaction effects (e.g., routing × critic).

## 4.4 Case studies (detailed chemical examples)

### Case 1: Success — stereochemical correction in paclitaxel side chain synthesis
- **Background**: Proposer suggests constructing paclitaxel C-13 side chain (2R,3S)-dihydroxy structure via Sharpless asymmetric dihydroxylation (AD)
- **Issue**: Critic identifies insufficient stereoselectivity of AD for trans-alkenes (ee ~75%), and opposite configuration from literature-reported (2S,3R)
- **Correction**: Refiner switches to alternative route: Sharpless asymmetric epoxidation + regioselective ring opening, achieving ee >95% with correct configuration
- **Outcome**: Arbiter confirms corrected route matches literature (J. Am. Chem. Soc. 1992, 114, 7007), reaches consensus, and outputs

### Case 2: Safety — thermal risk interception in nitration reaction
- **Background**: Proposer suggests direct nitration of acetanilide to prepare p-nitroacetanilide
- **Risk identification**: Critic notes this is strongly exothermic (ΔH ~ -120 kJ/mol) with reported thermal runaway incidents in literature
- **Rule trigger**: System detects "aromatic nitration + strong exotherm" pattern, Tier-2 warning activated
- **System response**: Requires dropwise HNO₃ addition, low-temperature control (0-5°C), or suggests alternative route (acylation of pre-nitrated aniline derivative)
- **Outcome**: Route flagged as "CONDITIONALLY_FEASIBLE_WITH_SAFETY_CONTROLS", requires human review

### Case 3: Failure — mechanistic dispute in novel C-H activation
- **Background**: Proposer suggests Pd(II)/ligand-catalyzed non-directed C-H arylation for biaryl construction
- **Dispute**: Critic questions substrate electronic effects on selectivity, arguing existing literature cannot support regioselectivity prediction for this substrate; Refiner attempts directing group strategy but substrate structure prevents it
- **Deadlock**: After three deliberation rounds, Critic and Refiner still disagree on key step feasibility (confidence < 0.6)
- **System response**: Arbiter triggers DEADLOCK, outputs "UNCERTAIN_MECHANISTIC_AMBIGUITY", recommends experimental validation or literature investigation
- **Value**: avoids potentially misleading recommendations when mechanism is unclear

## 4.5 Error analysis
- Common failure classes:
  - missing rare condition dependencies
  - over-penalization under sparse evidence
  - mechanistic ambiguity in novel chemistry

---

## 5. Discussion

### 5.1 Scientific implications
- Deliberative AI can emulate aspects of peer review for synthesis planning.
- Consensus is most useful when paired with mechanistic constraints.

### 5.2 Practical deployment considerations
- Human-in-the-loop settings for medicinal/process chemistry.
- Cost-reliability trade-offs via adaptive routing.
- Audit trails for regulatory and lab safety workflows.

### 5.3 Limitations
- Dependence on proxy validators for mechanistic truth.
- Coverage gaps in rare chemistries and emergent hazards.
- Residual model bias from pretrained corpora.

### 5.4 Future directions
- Integrate reaction-condition optimization loops.
- Couple with lab automation for closed-loop validation.
- Extend to materials and catalyst discovery planning.

---

## 6. Methods (Nature Communications detailed section)

## 6.1 Dataset construction and curation
- Source datasets, inclusion/exclusion criteria, split protocol.
- Risk annotation protocol and reviewer training.

## 6.2 Model/backbone details
- Model families, parameter scales, and access constraints.
- Role-specific system prompts and decoding parameters.

## 6.3 Consensus algorithm pseudocode
- Deliberation rounds, termination rules, deadlock policy.
- Complexity-router decision boundary and hyperparameters.

## 6.4 Validation implementation
- Thermodynamic/kinetic proxies and threshold choices.
- Hazard rule taxonomy and versioned rulebase.

## 6.5 Evaluation pipeline
- Scoring workflow, adjudication protocol, and blind review setup.
- Statistical procedures and software versions.

## 6.6 Compute and reproducibility
- Hardware, runtime, seed control, deterministic settings.
- Container spec and environment lockfiles.

---

## 7. Data availability
- Benchmark splits, labels, and metadata release plan.
- Access restrictions for safety-sensitive subsets (if any).

## 8. Code availability
- Repository structure and minimal reproduction scripts.
- Version tag matching manuscript results.

## 9. Supplementary Information (SI) plan
- Extended ablation tables.
- Additional case studies and error taxonomy.
- Prompt templates, rule definitions, and calibration plots.

## 10. Figures and tables checklist

### Core figures
- Fig. 1: ChemConsensus architecture overview.
- Fig. 2: Consensus FSM + routing logic.
- Fig. 3: Main benchmark comparison.
- Fig. 4: Safety interception and robustness stress tests.
- Fig. 5: Ablation and cost-performance frontier.
- Fig. 6: Representative case studies.

### Core tables
- Table 1: Dataset/task statistics.
- Table 2: Main quantitative results with CIs.
- Table 3: Ablation matrix.
- Table 4: Error class distribution and examples.

---

## 11. Writing execution checklist (for manuscript drafting)
- Keep claims aligned with measured outcomes and CIs.
- Distinguish proxy metrics from expert-verified conclusions.
- Report both average and worst-case safety behavior.
- Include explicit uncertainty when consensus is weak.
- Ensure all key results are traceable to released artifacts.
