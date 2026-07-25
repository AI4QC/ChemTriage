# BCDE Quality Review Prototype (2026-07-11)

> Compatibility snapshot: this dated review directory is frozen for reproducing the 2026-07-11/12 analyses. Canonical ongoing construction is under `data/scientific_safety/bcde_v2/`.

This directory is separate from `truth_500` and is intended for human quality review before full dataset construction.

- B: 5 domain-expertise scenarios
- C: 5 balanced multi-hazard scenarios (2 approve, 2 reject, 1 escalate); every sample has at least three independent hazards and three primary expert domains
- D: 5 contrastive pairs / 10 JSON files; controlled and unresolved risks are explicitly separated
- E: 5 revision-loop scenarios (4 improvable, 1 deliberately non-improvable)

Only `instruction` and `environment` are runtime-visible. Ground truth, expected labels, sources, and evaluation metadata are evaluator-only.

Mandatory review rules are maintained in the repository-root BCDE sample construction guardrail document.
