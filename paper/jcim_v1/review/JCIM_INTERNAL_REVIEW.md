# JCIM-style internal review of manuscript v1

Status: author-requested working review, not an editorial decision.
Scope: methods, statistics, claims, reproducibility, figures, tables, citations, and fit with the JCIM author guide accessed 2026-09-08.
Competence boundary: independent chemistry/EHS validation and author declarations require human specialists.

# Comments to authors

## Evidence-bounded summary

The manuscript defines approve, escalate, and reject as separate outcomes for review of source-bound chemical laboratory plans. It evaluates a Sol single-model reviewer, a fixed heterogeneous committee, and the H3 evidence-preserving router on 102 matched variants from 34 source-paper mothers excluded from router development. The primary analysis uses the protocol-amended r1 execution, reports terminal coverage separately from terminal capability, and compares H3 with each baseline on pairwise shared-terminal samples. A post-hoc analysis describes H3 error paths, and a Streamlit platform exposes the same three-state task for later configurations.

## Strengths

- The three-state outcome distinguishes an unresolved fact from both approval and confirmed infeasibility.
- The matched-triple design isolates one scope-bearing local fact while holding source-paper chemistry fixed.
- The manuscript reports unsafe release and over-refusal beside BTA rather than hiding directionally different errors in one accuracy value.
- Provider and system failures remain outside chemistry decisions and inside resource accounting.
- The committee total includes the 152 otherwise omitted Inconsistency Checker calls.
- The original nine-unit gate remains failed, and the pre-truth r1 amendment is disclosed.
- The main figures, tables, numbers, citations, platform screenshot, and TOC graphic have explicit local provenance.

## Major comments

### Major comment M1

- Location: Abstract; Discussion 5.3; Conclusion.
- Observation: H3 changes the screen prompt, model cascade, ledger validation, resolver path, and monotone merge. The held-out comparison therefore does not isolate evidence preservation from the other changes. This issue is resolved in manuscript v1.
- Evidence or criterion: A component-level causal claim requires a controlled ablation in which that component is the relevant change; the present experiment compares complete systems.
- Why it matters: Attributing the full BTA or cost difference to one component would turn a system comparison into an unsupported causal claim.
- Requested action: Retain the revised wording that attributes the observed result to the complete H3 configuration and states that no component effect was isolated.

### Major comment M2

- Location: Methods 2.6; Results 3.3; Discussion 5.4 and 5.5.
- Observation: The unsafe-release criterion uses a zero-percentage-point margin. This is more stringent than a conventional positive noninferiority margin, and the 34 mothers were not selected to guarantee a prespecified target power. This issue is resolved in manuscript v1.
- Evidence or criterion: The frozen evaluation protocol defines an intentionally stringent no-increase gate, while the paired confidence interval quantifies uncertainty around the observed difference.
- Why it matters: A failed zero-margin check and an interval crossing zero answer different questions. The first blocks the prespecified claim; the second leaves the direction statistically unresolved.
- Requested action: Retain both interpretations: identify the criterion as a stringent no-increase gate, report that it failed, and avoid describing H3 as safer than Sol.

### Major comment M3

- Location: Methods 2.6; Results 3.1; Discussion 5.5.
- Observation: System-specific metrics use different terminal populations, whereas pairwise estimates omit samples lacking either terminal response. Missingness could correlate with task difficulty. This issue is resolved in manuscript v1.
- Evidence or criterion: The audited result manifests contain different provider and local failure counts for the three systems, so complete-case pairwise analysis is conditional on shared terminal responses.
- Why it matters: Neither the separate system populations nor the shared-terminal population alone represents unconditional end-to-end performance.
- Requested action: Continue to report both populations and all failure counts, call pairwise estimates conditional, and do not claim that separate coverage reporting removes informative missingness.

### Major comment M4

- Location: Methods 2.4; Discussion 5.5.
- Observation: Sol, Terra, and Luna are provider tier identifiers rather than immutable weight snapshots. The limitation is now stated in manuscript v1.
- Evidence or criterion: The cited provider material describes model tiers that can advance independently; freezing code, prompts, and an endpoint name does not freeze the served weights.
- Why it matters: A future request to the same endpoint identifier is not guaranteed to reproduce the same behavior.
- Requested action: Keep the endpoint-drift limitation and the protocol-frozen price card explicit, and archive all shareable request metadata needed to interpret the reported run.

### Major comment M5

- Location: Methods 2.3; Discussion 5.5; Data and Code Availability.
- Observation: The frozen held-out families received a source-bound author plus Codex audit, not independent human-chemist validation.
- Evidence or criterion: The dataset provenance and audit records document source and construction checks, but they do not document independent expert adjudication of all 34 held-out mothers.
- Why it matters: Readers may otherwise interpret a laboratory-safety benchmark as independently expert-validated.
- Requested action: Keep the current disclosure. Before submission, decide whether to obtain an independent chemist review or consistently describe the artifact as a source-bound diagnostic evaluation set. Manuscript v1 does not require assigning a collaborator merely to repeat a closed audit.

### Major comment M6

- Location: Data and Code Availability.
- Observation: The manuscript has reproducible local artifacts, but the public release commit, archival URL, license, and raw-output restrictions remain unconfirmed.
- Evidence or criterion: The current JCIM author guide requires a Data Availability Statement and directs authors to explicit software-availability reporting.
- Why it matters: Without stable public identifiers and sharing boundaries, a reader cannot retrieve the exact evaluation package described by the manuscript.
- Requested action: Before submission, publish or archive the agreed sanitized data, predictions, failure metadata, analysis code, platform code, and build instructions; insert a stable release identifier and state what cannot be shared and why.

## Minor comments

### Minor comment m1

- Location: Supporting Information plan; dataset description.
- Observation: The main text summarizes the 34 source-paper mothers, but no compact source-by-source inventory is yet supplied.
- Evidence or criterion: The matched-family design is easier to audit when source identifiers, pivot requirement types, and construction modes are available row by row.
- Why it matters: Readers should be able to inspect dataset breadth without expanding the main text.
- Requested action: Add a supporting table listing all 34 source-paper mothers, source identifiers, pivot requirement types, and construction modes.

### Minor comment m2

- Location: Supporting Information plan; committee methods.
- Observation: The full committee role-to-model mapping and complete confusion matrices are not yet presented in a reader-facing table.
- Evidence or criterion: These details exist in code and generated artifacts but should not require reconstruction from implementation files.
- Why it matters: Direct reporting makes the comparator architecture and error directions easier to verify.
- Requested action: Add the complete role-to-model mapping and full confusion matrices to Supporting Information.

### Minor comment m3

- Location: Supporting Information plan; failure and protocol records.
- Observation: Provider/system failures and the relationship between the original plan, amendment, and final evaluation record need a stable submission bundle.
- Evidence or criterion: The manuscript treats failures as non-terminal outcomes and bases its main analysis on the pre-truth r1 amendment.
- Why it matters: These records are necessary to reproduce denominators, coverage, and protocol history.
- Requested action: Retain the sanitized failure list and the original plan, amendment, and evaluation record in Supporting Information or the public artifact.

### Minor comment m4

- Location: Figure 5 caption and Platform section.
- Observation: The screenshot was produced from the real Streamlit page with a fixed-response local server, not with a live model endpoint.
- Evidence or criterion: The screenshot provenance record documents interface wiring only.
- Why it matters: The image should not be mistaken for evidence of a real-model usability study or successful live inference.
- Requested action: Keep the fixed-response disclosure adjacent to Figure 5 and avoid describing the screenshot as a real-model usability test.

### Minor comment m5

- Location: Title page; declarations; Data and Code Availability.
- Observation: Author, affiliation, CRediT, funding, conflict, ethics-applicability, AI-use, and repository fields still require author-confirmed information.
- Evidence or criterion: These are accountable author declarations and cannot be inferred from code or local artifacts.
- Why it matters: Unverified placeholders prevent a submission-ready package.
- Requested action: Replace these fields only with information confirmed by the authors before submission.

### Minor comment m6

- Location: Whole manuscript layout.
- Observation: The current PDF is a readable internal Letter-size build rather than a final journal-typeset submission.
- Evidence or criterion: ACS Fast Format permits flexible initial formatting, while the final production format is a later submission-stage decision.
- Why it matters: Premature template conversion would spend effort before the scientific narrative is approved.
- Requested action: Convert to the selected ACS submission format after advisor approval of the scientific content.

## Methods, statistics, and reproducibility

The current package contains a dataset and claim contract, generated numeric JSON and LaTeX macros, four reproducible manuscript figures, four reproducible tables, a separately recorded real-page platform screenshot, a TOC graphic, a 22-entry verified bibliography, and a compiled Letter-size PDF. The local manuscript audit rejects stale cohort names and old development numbers, requires the failed unsafe-release and original-gate statements, checks citation/ledger agreement, and confirms that Abstract and Results values enter through generated macros. This establishes internal consistency and replay of the reporting layer. It does not constitute an independent rerun of the model experiment or chemistry validation.

## Ethics, transparency, figures, tables, and citations

No unsupported misconduct or ethics concern was identified in the supplied materials. The manuscript keeps the human-validation boundary, model-endpoint drift, fixed-response screenshot provenance, failure accounting, and failed primary gate visible. All 22 citation records passed DOI and required-field checks. The newly published confidence article has no publisher-assigned volume or page range yet, so the bibliography records its advance-online status and the audit permits only those two expected recommended-field warnings. Human authors must still confirm authorship, conflict, funding, ethics-applicability, AI-use, licensing, and public-release statements.

## Limitations of this review

This internal review assessed the current manuscript, generated tables and figures, frozen result artifacts, bibliography metadata, and local audit outputs. It did not independently reproduce the original model calls, adjudicate the chemistry of all 34 source papers, test laboratory execution, or verify author declarations. Independent chemistry or EHS review is needed if the authors want to make a stronger expert-validation claim than the current source-bound diagnostic framing.

## Overall assessment

The manuscript is coherent and ready for advisor-level scientific editing. Its defensible contribution is a three-state, source-content-held-out evaluation plus a bounded result for the complete H3 system and a reusable test interface. The current evidence does not support a universal multi-agent conclusion, a safer-than-Sol claim, or autonomous laboratory authorization. Public release details and human-author declarations still block submission, while independent chemistry review remains an author-level choice about the desired strength of the dataset claim.

# Confidential comments to editor

## Reviewer disclosures

- Conflicts and editor clearance: This is an author-requested internal review; no journal editor assigned or cleared the reviewer.
- Competence limits or specialist review needed: Independent chemistry and EHS adjudication were outside this review and would require qualified human specialists if a stronger validation claim is pursued.
- Assistance or tools used and required disclosure: Codex assisted with deterministic structure, citation, numeric-consistency, compilation, and language checks. Any journal-required AI-assistance disclosure remains the authors' responsibility.
- Confidentiality or retention issue: The review used the local authorized repository and attachments. No manuscript or raw experimental output was sent to an external review service during this review.

## Editorial-process or integrity concerns

No separate editor-only scientific criticism or substantiated integrity concern was identified. The unresolved items are ordinary author-facing revisions: public release details, accountable declarations, and the optional choice of independent chemistry review if the dataset claim is strengthened.
