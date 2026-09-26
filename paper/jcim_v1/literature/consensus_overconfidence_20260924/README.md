# Consensus, abstention, and overconfidence literature corpus

This local corpus was assembled from the papers linked in
`/Users/nagato/Desktop/lit_mechanisms_20260909.html` for the ChemTriage
manuscript revision on 24 September 2026. It supports the interpretation of
the fixed committee's errors on records whose reference action is to request
missing evidence.

The directory contains 17 publicly accessible papers:

- `pdfs/` stores the downloaded full-text PDFs.
- `text/` stores `pdftotext` extracts used for local search and close reading.
- `manifest.tsv` records bibliographic identity, source URL, publication
  status, and the role of each paper in the synthesis.

The papers fall into four connected groups:

1. calibration and abstention, including the effect of post-training and
   reasoning on unwarranted definitiveness;
2. refusal representations, which separate task understanding from the final
   refusal action;
3. multi-agent conformity and sycophancy, which can turn disagreement into an
   incorrect consensus;
4. aggregation and error correlation, which explain why more reviewers do not
   automatically preserve minority evidence.

The corpus is used as mechanism literature. The ChemTriage confusion matrices
remain the evidence for the observed chemical-review behavior. The papers do
not establish the internal cause of the closed models used in ChemTriage.
Mechanism statements in the manuscript are therefore written as testable
explanations and linked to concrete follow-up experiments.

All files were obtained from public arXiv, PMLR, or ACL Anthology endpoints.
The local copies are retained for research reading and citation verification;
copyright and redistribution remain governed by each source.
