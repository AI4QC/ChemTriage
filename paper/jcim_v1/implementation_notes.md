# ChemTriage JCIM scientific-story rewrite: implementation notes

Date: 24 September 2026  
Working branch: `codex/jcim-scientific-story-rewrite`  
Base: `origin/main` at `1f77dba`  
Purpose: fixed evidence and writing brief for the complete manuscript rewrite

## 1. Decision authority

Use current source-bound repository artifacts for every numerical statement. Historical chat, older manuscript prose, development-cohort summaries, and planning documents can explain chronology, but they cannot override the formal held-out artifacts.

Numerical authority for the main paper:

1. `generated/manuscript_numbers.json` and `generated/numbers.tex` for manuscript-ready values.
2. `results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json` for the primary comparison.
3. `results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json` for error routes.
4. `results_public/h3_heldout_r1/benchmark_construction_audit.json` for the wording audit.
5. Frozen runtime and dataset records named by `manuscript_contract.json` for provenance.

The 102 formal records and their reference decisions received final human review and sign-off. Older statements that human review was incomplete are obsolete.

## 2. Criticism and self-criticism

### 2.1 What is wrong with the current manuscript

The current manuscript is factually careful and structurally reproducible. Its scientific argument is buried under the machinery used to protect that reproducibility.

- The title and abstract present a three-state task, then move immediately into system names, paired populations, cost accounting, and a failed statistical criterion.
- The Introduction introduces the right chemical distinction, but it also explains source splits, routing mechanics, metrics, and result boundaries before the reader has a strong research question.
- Methods contains development history, field-quality audits, runtime amendments, provider details, deterministic merge rules, bootstrap conventions, and construction audits at nearly equal narrative weight.
- Results opens with terminal coverage and failure accounting. A reader meets provider failures before learning the main scientific behavior of the three reviewers.
- Internal system labels, model tiers, routing stages, fallback names, returned-decision subsets, and clustering jargon appear faster than a chemistry reader can assign meaning to them.
- The strongest finding is present but underdeveloped: a workflow can preserve an evidence state only after a model has recognized that state correctly.
- The committee's collapse of the intermediate action is treated as one performance statistic, although it is a clear behavioral result.
- The text-only baseline is presented mainly as a boundary on interpretation. It is also an independent finding about how AI4Science benchmarks can reward construction cues.
- Limitations and disclaimers recur in the Abstract, Introduction, Methods, Results, Discussion, figure captions, and Conclusion. Repetition weakens the claims without adding information.
- Figure captions attempt to carry protocol, statistics, exclusions, and interpretation at once. They read like mini-review reports.
- The main text duplicates material already suitable for Supporting Information: protocol chronology, full resource accounting, development cohorts, prompt inventories, governance-record defects, platform wiring, and secondary class analyses.

### 2.2 What I did wrong in the previous revision

- I treated evidence traceability as the organizing principle of the prose. It should remain the hidden support structure.
- I optimized individual sentences before fixing the sequence of scientific questions.
- I repeatedly attached a caveat to each result instead of giving the paper one compact scope section.
- I accepted internal engineering vocabulary because it was precise for developers. Precision for developers became opacity for chemistry readers.
- I reported every protocol fact at the point where it arose. This interrupted the argument and made the Results resemble an execution log.
- I used caution as a substitute for hierarchy. Important and secondary facts received similar space.
- I allowed the router to become the subject of the paper. The scientific subject is evidence-to-action judgment in chemical-plan review; the router is one experimental intervention.

### 2.3 Root correction

Rebuild the paper around one question:

> When a chemical plan contains sufficient evidence, a missing critical fact, or a confirmed conflict, can an AI reviewer convert that evidence state into the right laboratory action?

Every paragraph, figure, and metric in the main text must help answer this question. Reproducibility detail that does not change the answer moves to Supporting Information.

## 3. Version inventory and decisions

### 3.1 Current repository version (`origin/main`, PR 55)

Keep:

- source-bound macros and generated tables;
- current author order and formal result links;
- the concise organomagnesium example;
- the complete evidence provenance comments;
- the current separation between main figures and the platform figure in SI.

Rewrite or move:

- the protocol-heavy Methods;
- coverage and provider-failure accounting at the start of Results;
- dense paired-statistics prose;
- defensive figure captions;
- scattered interpretation boundaries.

### 3.2 `/Users/nagato/Downloads/paper/jcim_v1`

This source tree corresponds to the attached `/Users/nagato/Downloads/main.pdf` and `si.pdf` builds. It improves the scientific ordering of the Results and contains useful review memoranda. It also contains fuller author-affiliation formatting and a more modular SI.

Keep as source material:

- the Results sequence: behavioral profiles, router trade-off, residual errors, construction cues;
- the explicit chemical descriptions of the six unsafe releases;
- the distinction between missing evidence and conflicting evidence;
- the modular SI split into protocol, construction, secondary analysis, discovery, and resources;
- the updated figure concepts.

Do not copy directly:

- the repeated sentences explaining what each result fails to establish;
- the long paired-test language in Results;
- statements that frame the paper mainly through the router's success or failure;
- the old figure captions with multiple statistical qualifications.

### 3.3 `/Users/nagato/Downloads/Archive/build/main.pdf` and `build_si/si.pdf`

The Archive build is the latest mentor-derived narrative version among the supplied PDFs. It has the best opening chemistry example and the clearest conceptual sentence about retaining a gap versus recognizing it. It remains long, technical, and defensive.

Keep:

- the evidence-to-action framing;
- the stronger progressive Results headings;
- the concrete chemical error cases;
- the idea that benchmark construction is part of the scientific result;
- the later Figure 1 concept that distinguishes established, absent, and conflicting values.

Rewrite:

- the long Introduction literature catalogue;
- all paragraphs led by internal system labels;
- the section that repeatedly lists unestablished causal claims;
- the Conclusion, which restates limits more often than significance;
- captions that explain every denominator and prespecified check.

### 3.4 Attachment relationship

- `/Users/nagato/Downloads/main.pdf` is byte-identical to `/Users/nagato/Downloads/paper/jcim_v1/build/main.pdf`.
- `/Users/nagato/Downloads/si.pdf` is byte-identical to `/Users/nagato/Downloads/paper/jcim_v1/build_si/si.pdf`.
- The Archive PDFs are a later, different build and contain no corresponding source tree.

## 4. Formal results that the story must preserve

### 4.1 Dataset and evaluation unit

- 34 source publications.
- 102 matched records: 34 approve, 34 escalate, and 34 reject.
- Each source contributes one matched triple; the source publication is the content unit.
- All 102 formal records and decisions received human sign-off.
- Source publications in formal evaluation were absent from router development.

### 4.2 System-specific descriptive results

| Configuration | Terminal decisions | Coverage | BTA | Approve recall | Escalate recall | Reject recall | Unsafe release | Over-refusal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sol single reviewer | 98 | 96.1% | 59.8% | 15.6% | 84.8% | 78.8% | 6.1% | 84.4% |
| Fixed committee | 86 | 84.3% | 47.3% | 51.7% | 14.3% | 75.9% | 29.8% | 48.3% |
| Ledger Router | 100 | 98.0% | 71.3% | 38.2% | 84.8% | 90.9% | 9.1% | 61.8% |

These rows have different terminal populations. Use them to describe each configuration's behavioral profile. Use paired records for comparative claims.

### 4.3 Paired router comparisons

- Router versus Sol: 96 shared terminal records from all 34 sources, balanced at 32 per class.
- Paired BTA: 70.8% versus 59.4%; difference +11.5 percentage points; 95% source-clustered bootstrap interval +2.5 to +20.4.
- Paired unsafe release: 9.4% versus 6.2%; difference +3.1 points; 95% interval -6.6 to +14.1.
- The one-sided zero-increase unsafe-release criterion was unmet; this is a result and belongs once in Results and once in the centralized scope paragraph.
- Paired over-refusal: 62.5% versus 84.4%; difference -21.9 points; 95% interval -42.4 to 0.0.
- Router versus committee: 84 shared terminal records from 33 sources; BTA difference +27.2 points, 95% interval +18.0 to +35.9.
- Router versus committee unsafe-release difference: -21.8 points, 95% interval -35.7 to -8.5.

### 4.4 Resource results

- Router: 143 completed calls; estimated frozen-price cost USD 16.093112.
- Sol: 98 calls; estimated cost USD 20.986895.
- Router/Sol cost ratio 0.767, 95% interval 0.668 to 0.880: 23.3% lower estimated dollar cost.
- Router/Sol call ratio 1.459, 95% interval 1.330 to 1.608: 45.9% more calls.
- Committee: 1,487 calls; estimated cost USD 186.936358.
- Router used 90.4% fewer calls and cost 91.4% less than the fixed committee.
- Timings are execution-dependent and belong in SI unless one sentence is needed for practical context.

### 4.5 Router error anatomy

- 29 terminal errors.
- 21 approve-to-escalate errors.
- 5 escalate-to-approve errors.
- 1 reject-to-approve error.
- 2 reject-to-escalate errors.
- 21 false escalations: 17 originated at the Terra screen, 4 were introduced by Sol verification.
- 6 unsafe releases from 5 source publications.
- In 5 of the 6 unsafe releases, Terra and Sol independently approved.
- The sixth followed an internal screen failure and Sol fallback approval.
- Every final ledger for these six records marked every obligation established.
- Chemical gaps: staged water or reagent quantity; cooling and stirring qualifications; active organomagnesium concentration; autoclave temperature, pressure, gas-partial-pressure, and monitoring envelope.

Interpretation supported by these traces:

> State preservation prevents a recognized gap from disappearing. It cannot recover a gap that both semantic reviews classified as established.

### 4.6 Benchmark-construction audit

- Fixed provenance phrase rule: 99/102, 97.1% accuracy for approve versus nonapprove.
- Grouped pivot-description baseline: 92/102, 90.2% accuracy and BTA.
- Per-class recall: approve 100.0%, escalate 79.4%, reject 91.2%.
- Within-source label permutation: mean 33.5%, 95th percentile 43.1%, maximum 53.9% over 200 draws.

Scientific meaning:

The source-publication split controls reuse of chemical content. It does not remove label-correlated language introduced during matched-record construction. High benchmark performance can therefore mix chemical comparison with recognition of the authoring template.

## 5. Song--Cheng coauthored-paper corpus

Corpus directory: `literature/song_cheng_coauthored_20260924/`

Identity was checked against the AI4PhysSci Lab, both personal publication pages, ORCID records, exact arXiv author lists, and the arXiv API. The exact author-pair query returned three papers as of 24 September 2026.

1. SCGEN, arXiv:2507.19307v2, 24 pages.
2. CatDT, arXiv:2606.05050v2, 39 pages.
3. PRIS, arXiv:2609.01209v1, 27 pages.

The large-collaboration paper arXiv:2512.15567 lists Zhangde Song, not Zhilong Song, and is excluded.

### 5.1 SCGEN: section-level writing analysis

**Title.** Names the physical principle and promises three concrete material qualities. The title contains the scientific claim, not a software inventory.

**Abstract.** Opens with the field-wide task of inverse materials design. The next sentence identifies three unresolved properties. A single physical insight then motivates the architecture. Benchmark scale and comparative numbers follow. The final application to photocatalytic water splitting turns method performance into a discovery outcome. The last sentence returns to the physical principle.

**Introduction paragraph 1.** Moves from forward prediction to inverse design, then reviews the progression from family-specific generators to general diffusion and flow models.

**Introduction paragraph 2.** Gives one common failure of current models and divides it into stability, symmetry, and controllability.

**Introduction paragraph 3.** Introduces physics-grounded modeling and crystal-structure prediction as the complementary tradition. It ends with a clean tension: broad novelty versus grounded stability.

**Introduction paragraph 4.** States the key physical insight: crystallographic information carries diversity while coordinates occupy a much smaller physically allowed space.

**Introduction closing.** Introduces the two modules only after the scientific insight is clear, then gives benchmark and application results.

**Results 2.1.** Explains architecture through physical consequences. The subsection moves from module principle to module implementation, ablation, and recovery of known silicon polymorphs.

**Results 2.2.** Expands the test to a much harder corpus. Each metric is tied back to the same decoupling principle. The paragraph on speed contains the limitation locally and explains the scientific trade-off.

**Results 2.3.** Opens with a stronger question: do the benchmarked properties accelerate useful discovery? It defines the three physical requirements for photocatalytic water splitting before introducing the optimization machinery.

**Results 2.4.** Uses a narrowing funnel from 200,000 candidates to 22 DFT-validated structures. Representative materials make the output concrete.

**Conclusion.** Restates the physical insight, gives the headline benchmark and application, then organizes significance around three architectural consequences.

**Style to borrow.** State the scientific bottleneck before the system. Give each result subsection a question. Use one concrete application to turn metrics into meaning. Return to one physical insight throughout.

**Style to avoid.** Long architecture descriptions, repeated “by construction” phrasing, and promotional words such as “paradigm” add density without helping ChemTriage.

### 5.2 CatDT: section-level writing analysis

**Title.** Pairs the scientific object, heterogeneous catalysis, with the operational concept of a self-evolving digital twin.

**Abstract.** Starts from the experiment--theory gap. It then gives the complete input-to-output path, identifies two bottlenecks, supplies quantitative gains, validates across progressively harder systems, and ends with a broad claim about scientific-agent reliability.

**Introduction opening.** Begins with the experimental cost of discovering catalysts and the simplifying assumptions of conventional computational catalysis.

**Introduction middle.** Walks through the physical chain in the order a working catalyst develops: facets, reconstruction, adsorption, pathways, transition states, and kinetics. This creates narrative continuity despite many tools.

**Introduction gap.** Compresses the field into two barriers: coherence across stages and combinatorial scaling. The need for CatDT follows from these barriers.

**Introduction closing.** Introduces the agent layer after the catalysis problem and gives two innovations plus end-to-end validation.

**Results 2.1.** Establishes the architecture and tests whether the scientific harness changes a general coding agent's output. The scientific-unit order remains input, physical tools, validation, kinetics.

**Results 2.2.** Starts from the limitation left by 2.1: the architecture still assumes a mechanism. It presents UniMech and tests expressivity, scaling, canonical recovery, energy cost, and a demanding Fischer--Tropsch case.

**Results 2.3.** Starts from the limitation left by 2.2: ranked steps still need valid transition-state endpoints. It connects memory to a concrete chemical failure mode and closes with ablations.

**Results 2.4.** Asks whether the assembled chain reproduces experiment. Seven systems are ordered by increasing physical difficulty, turning a large benchmark into a story.

**Results 2.5.** Moves from reproduction to discovery. The subsection shows how feedback changes candidate selection and ends with a concrete non-precious catalyst proposal.

**Conclusion.** Repeats the two technical innovations, the end-to-end empirical validation, and the long-term wet-lab vision.

**Style to borrow.** Let each result expose the next bottleneck. Order cases by increasing scientific demand. Use a ladder from component test to end-to-end validation to discovery.

**Style to avoid.** The paper is extremely dense, contains long tool lists, and sometimes turns engineering infrastructure into the main scientific claim. ChemTriage needs its progressive test structure, not its tool density.

### 5.3 PRIS: section-level writing analysis

PRIS is the primary stylistic model for ChemTriage because both papers concern scientific triage, an intermediate decision state, mechanistic error diagnosis, and the validity of an AI-assisted discovery process.

**Title.** Leads with the scientific deliverable and its use: explainable, rapid crystal diagnosis and screening.

**Abstract.** Opens with a changed bottleneck: generation is fast and assessment is slow. It identifies the failure of current screens, states the discovery process, reports the surviving laws, validates them through complementary tests, applies them to a queue, and ends with the broader scientific contribution.

**Introduction paragraph 1.** States the changed field bottleneck and defines the missing scientific object, structural plausibility.

**Introduction paragraph 2.** Places existing methods at two bad extremes and defines three requirements for a useful law: retain experimental structures, detect damage, and explain the failure.

**Introduction paragraph 3.** Defines two external tests and links them to real controversies in generated and experimental structures.

**Introduction closing.** Uses “Here we show” to state the complete contribution in one pass: discovery, mechanisms, benchmark, synthesis relation, inverse-design queue, and controversial cases.

**Results 2.1.** Introduces the proposal--test--refutation workflow through a criterion a chemist can understand. The numbers support a scientific process rather than a software log.

**Results 2.2.** Defines the two axes of the decision problem, shows why each extreme is insufficient, and locates the proposed laws between them.

**Results 2.3.** Reorganizes the eight rules into five physical mechanisms. A single MgAl2O4 example makes the mechanisms visible.

**Results 2.4.** Moves from benchmark discrimination to operational queue reduction and a continuous score. It includes a caught analysis error as evidence of active refutation.

**Results 2.5.** Applies the same mechanisms to generated catalogues, an active literature controversy, and wrong-element assignments. The section expands generality without changing the core concept.

**Discussion paragraph 1.** Synthesizes results at three decision levels: queue, database, and individual site.

**Discussion paragraph 2.** Defines structural plausibility as a separate assessment layer and explains how stricter law sets match higher-risk tasks.

**Discussion paragraph 3.** Extends the mechanisms to synthesizability and data curation.

**Discussion paragraph 4.** Returns to the epistemic process of active refutation and human oversight.

**Methods.** Six compact subsections describe agent oversight, DFT verification, split design, descriptors, damaged structures, and external evaluation. Detailed inventories stay in the supplement.

**Style to borrow.** Define a new scientific object in plain language; show two bad extremes; use a matched example; organize results by scientific level; make the evaluation method itself a result when it changes what scores mean.

**Style to avoid.** The manuscript still uses some contrastive and promotional phrasing that the ChemTriage rewrite will remove.

### 5.4 Stable cross-paper house style

- Start with a field bottleneck, then narrow to the missing scientific object.
- Introduce architecture only after a physical or scientific insight makes it necessary.
- Give each Results subsection one question and one answer.
- Arrange tests from component behavior to end-to-end consequence.
- Let figure captions describe what is shown; place interpretation in the text.
- Use concrete chemical cases to keep abstract model behavior legible.
- Put dense implementation, full parameter lists, and secondary controls in Methods or SI.
- End each section by creating the question answered by the next section.

## 6. New ChemTriage scientific story

### 6.1 Working title

**ChemTriage: Evaluating How Large Language Models Turn Chemical Evidence into Laboratory Decisions**

The title names the scientific behavior. “Ledger Router” can appear in the abstract and Results.

### 6.2 One-sentence pitch

ChemTriage shows that AI reviewers fail chemical-plan triage in architecture-specific ways: single reviewers often hold supported plans, committees erase the request-for-evidence state, and a requirement ledger improves overall decisions and cost while revealing that state preservation cannot repair a chemical evidence gap that every model has misread.

### 6.3 Argument chain

1. A published method does not by itself establish that a new laboratory has the required local conditions.
2. Local evidence can establish a requirement, leave it unresolved, or contradict it.
3. These states require different actions: proceed, request evidence, or stop and revise.
4. Existing refusal and safety benchmarks usually collapse the intermediate action.
5. Matched triples let us change one decision-critical fact while holding the chemistry and intended run fixed.
6. Sol, the fixed committee, and the Ledger Router make different directional errors.
7. Sol is conservative; the committee often converts missing evidence into a definite answer.
8. The Ledger Router improves class-balanced decisions and estimated dollar cost, with more calls, while missing the strict unsafe-release target.
9. Its residual errors separate two abilities: retaining an identified gap and identifying the gap from chemical records.
10. A 90.2% text-only baseline shows that content holdout alone cannot guarantee measurement of chemical reasoning.
11. Reliable evaluation and system design therefore need both evidence-state accounting and adversarial control of construction language.

### 6.4 Main scientific hypotheses

**Hypothesis A: procedural-plausibility substitution.** When a record names a familiar reagent, apparatus, analytical method, or professional control, reviewers may treat procedural plausibility as affirmative evidence for the missing quantitative condition. The six unsafe releases support this explanation because the relevant object was present while the required value or qualification was absent or conflicting.

**Hypothesis B: consensus compresses an intermediate state.** A committee discussion can turn unresolved evidence into an apparently decisive answer when the final synthesis rewards agreement. The 14.3% committee escalate recall and its split between approval and rejection support this behavioral hypothesis.

**Hypothesis C: persistent state and semantic recognition are separable capabilities.** Deterministic state preservation can prevent a recognized problem from disappearing. It cannot create an unresolved or contradicted state after both semantic stages mark the row established.

**Hypothesis D: benchmark prose can masquerade as scientific discrimination.** Shared matched-record wording can encode the intended action strongly enough for a pivot-only classifier to outperform full reviewers. This hypothesis is directly supported for the present construction and predicts a performance drop under meaning-preserving lexical rewrites.

Hypotheses A and B are mechanism proposals from observed behavior. Hypothesis C is directly supported at the workflow-state level. Hypothesis D is directly supported as a benchmark-property result and yields a clear next experiment.

## 7. Main-figure argument

### Figure 1 — One chemical requirement, three evidence states, three actions

Claim: an absent critical value and a conflicting value require different actions.

Content: one matched chemical example; established value → approve, missing value → escalate, incompatible value → reject; 34 sources and 102 records shown once.

Reader takeaway: the paper studies evidence-to-action mapping, not generic hazard detection.

### Figure 2 — Three ways to review the same evidence

Claim: the configurations differ in where evidence is represented and preserved.

Content: one Sol review; committee discussion and synthesis; Terra requirement ledger with selective Sol verification. Keep role names and validation plumbing out of the main graphic.

Reader takeaway: the router intervention is persistent requirement-level state.

### Figure 3 — Architecture-specific decision profiles and the router trade-off

Claim: each configuration has a distinct error direction; the router improves paired BTA and cost while the unsafe-release target remains unmet.

Content: three confusion matrices; paired BTA and unsafe-release differences; cost and call counts. Coverage can be one small annotation.

Reader takeaway: no single accuracy number describes safe triage.

### Figure 4 — Why the router still fails and why the benchmark can look easier than it is

Claim: unsafe approvals arise when semantic reviews mark unsupported records established; wording offers a second path to the label.

Content: route summary for 29 errors; six chemical gaps; compact pivot-only baseline and permutation reference.

Reader takeaway: state persistence and chemical comparison must both work, and the benchmark must prevent template recognition.

## 8. Main-text section contract

### Abstract: four sentences

1. Chemical-plan review requires three actions because missing evidence differs from a confirmed conflict.
2. Dataset and comparison: 102 matched records from 34 human-reviewed publications; Sol, committee, and Ledger Router.
3. Behavioral and router findings: Sol over-holds supported plans, the committee loses the escalation state, and the router improves paired BTA and estimated cost while missing the zero-increase unsafe-release criterion.
4. Scientific insight: preserved state helps only after correct chemical interpretation; a 90.2% changed-record baseline exposes a benchmark-validity problem.

### Introduction: six paragraphs

1. Concrete chemical example and three evidence states.
2. Why the decision matters as LLM agents enter experimental workflows.
3. Gap in refusal, safety, and chemistry benchmarks: missing evidence has no independent action.
4. System-design question: committee agreement versus requirement-level state; recognition and retention.
5. Matched-triple, source-held-out experiment and three configurations.
6. Headline discoveries and broader contribution.

### Methods: three main subsections

1. Three-state task and matched records.
2. Review configurations.
3. Evaluation: primary metrics, paired comparison, error tracing, and construction audit.

Move protocol chronology, development cohorts, prompt inventories, provider failures, complete cost accounting, platform validation, overlapping chemical classes, and detailed statistical checks to SI.

### Results 3.1 — Review architectures produced different evidence-to-action errors

Lead with the scientific behavior. Give coverage in one sentence. Explain Sol's over-refusal and the committee's loss of escalation. Use confusion matrices.

### Results 3.2 — The Ledger Router improved balanced decisions and cost, with residual release risk

Report paired BTA, over-refusal, cost, calls, and the unmet unsafe-release criterion. Avoid a paragraph-by-paragraph audit of every prespecified check.

### Results 3.3 — Preserving a state helped only after the evidence state was recognized

Report the 29 errors, six unsafe releases, routes, and concrete chemical gaps. Develop Hypotheses A and C.

### Results 3.4 — Construction language predicted the intended action

Report the phrase rule, 92/102 pivot-only result, and permutation reference. State the consequence for AI4Science benchmark design.

### Discussion

1. Evidence-to-action mapping as a distinct chemical-agent capability.
2. Architecture-specific behavior and the intermediate state.
3. Why a ledger changes the trade-off and where it stops helping.
4. Benchmark construction as part of the measurement instrument.
5. Scope and limitations in one compact subsection.

### Conclusion

Return to the three actions, the architecture-specific failures, and the dual need for semantic grounding plus persistent evidence states. End on a forward design principle for chemical agents and benchmarks.

## 9. Centralized scope and limitations

Place these points together near the end of Discussion:

- 34 curated source publications are a chemically diverse evaluation set, not a probability sample of routine laboratory decisions.
- The primary comparison uses one complete attempt per record; provider and system failures remain coverage outcomes.
- The experiment compares complete configurations and does not isolate the causal contribution of each router component.
- Unsafe release is an incorrect approval of an unresolved or conflicting benchmark record, not an observed physical accident.
- The source-held-out split controls development overlap at the publication level; the wording audit shows residual construction leakage.
- Closed model pretraining histories are unavailable.
- Bootstrap intervals describe variation across the 34 source units in this curated cohort.

Do not repeat these limitations elsewhere. Results can state the unmet unsafe-release criterion directly because it is a finding.

## 10. Language rules

### 10.1 Remove

- “not X but Y” and Chinese “不是……而是……” constructions;
- “we do not claim”;
- “this does not establish”;
- “this should not be interpreted as”;
- “to be clear”;
- “it is worth noting”;
- chains of “however”, “although”, and “nevertheless”;
- sentence-ending “highlighting”, “underscoring”, and “suggesting” when they add no analysis;
- vague praise words: robust, novel, comprehensive, paradigm, framework, significant advance;
- internal run labels when a plain scientific description exists.

### 10.2 Preferred replacements

| Internal term | Main-text wording |
|---|---|
| mother / source-paper mother | source publication |
| truth label | reference action |
| terminal response | returned decision |
| BTA | class-balanced accuracy, then BTA after definition |
| unsafe release | incorrect approval of an unresolved or conflicting record; define once, then use the short term |
| over-refusal | unnecessary hold of a supported plan; define once, then use the short term |
| obligation ledger | requirement ledger |
| established / unresolved / contradicted | supported / missing evidence / conflicting evidence in explanatory prose |
| screen / verifier | first review / second review unless code behavior is discussed |
| pivot | changed local record in main text; pivot in Methods/SI |
| construction leakage | label-correlated wording or wording shortcut |
| provider failure | incomplete request in main text; full type in SI |

### 10.3 Sentence and paragraph rules

- One main idea per sentence.
- First sentence of every paragraph states its claim or question.
- State the object and denominator whenever a percentage first appears.
- A paragraph should normally contain one finding, its evidence, and its meaning.
- Define an acronym only if it will recur.
- Prefer chemical examples over architecture jargon.

## 11. Evidence and citation map

| Main claim | Repository evidence | Main-text destination |
|---|---|---|
| 34 sources, 102 balanced matched records | `manuscript_numbers.json`, dataset lock | Methods, Fig. 1 |
| Sol, committee, and router behavioral profiles | amended primary evaluation | Results 3.1, Fig. 3 |
| Router +11.5 paired BTA points vs Sol | paired evaluation, 96 records | Abstract, Results 3.2 |
| Router estimated cost 23.3% lower with 45.9% more calls | resource block | Abstract or Results 3.2, Fig. 3 |
| Strict unsafe-release criterion unmet | prespecified-criterion block | Results 3.2; scope section |
| Committee escalate recall 14.3% | system confusion matrix | Abstract, Results 3.1 |
| 29 router errors and six unsafe releases | secondary error analysis | Results 3.3, Fig. 4 |
| Five double approvals plus one fallback | route analysis | Results 3.3 |
| All unsafe ledgers marked rows established | raw/final ledger audit | Results 3.3 |
| Pivot-only baseline 92/102 | construction audit | Abstract, Results 3.4, Fig. 4 |
| Permutation maximum 53.9% | construction audit | Results 3.4/SI |
| Three-state decision links to selective prediction/defer | current verified references | Introduction |
| Multi-agent aggregation can suppress minority concerns | current verified multi-agent references | Introduction/Discussion |
| Source-level content split motivation | current MoleculeNet/LiveBench references | Methods |

Citation prose must be checked against the cited paper's actual claim before final compilation. Existing references are starting points, not automatic authorization for a stronger sentence.

## 12. Local and Overleaf synchronization

1. Rewrite and compile on `codex/jcim-scientific-story-rewrite`.
2. Keep generated numerical macros unchanged unless a source artifact requires regeneration.
3. Compile `main.tex` and `si.tex` locally and inspect the PDFs.
4. Confirm the exact Overleaf project and target files immediately before cloud editing.
5. Replace the corresponding source files in Overleaf after explicit action-time confirmation.
6. Compile online and compare title, section order, figure count, references, and page-level layout with the local build.
7. Read back the saved Overleaf source or visible compiled PDF before reporting synchronization.

## 13. Acceptance criteria

- The Abstract and Figure 1 let an editor state the problem, design, principal findings, and importance within one minute.
- Every Introduction paragraph advances the same evidence-to-action question.
- Results reads as four scientific findings, not a run log.
- Discussion develops mechanism and general meaning before the centralized scope subsection.
- Limitations appear in one place.
- No mechanical “not X but Y” construction or recurring self-negation remains.
- Formal numbers, denominators, intervals, figures, captions, and SI agree with repository evidence.
- All three Song--Cheng papers remain stored locally with a verified manifest and section-level analysis.
- Main text and SI compile locally.
- Overleaf source and online PDF match the accepted local version.
- Final source, PDF, implementation notes, literature corpus, and change record reside on the independent branch.
