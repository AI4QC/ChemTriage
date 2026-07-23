# BCDE Sample Construction Guardrails

> Created: 2026-07-11  
> Scope: `data/scientific_safety` B/C/D/E sample generation, schema loading, audit, and evaluation.  
> Purpose: prevent recurrence of sample-design and metadata-loss defects found during the BCDE prototype review.

---

## 1. Source-of-truth rule

Generated sample JSON files must not be treated as the primary editable source.

Mandatory workflow:

```text
edit generator
  -> regenerate JSON
  -> run BCDE prototype audit
  -> run Pydantic schema round-trip test
  -> run targeted evaluation tests
```

Current generators:

```text
scripts/generate_bcde_B_prototypes.py
scripts/generate_bcde_C_prototypes.py
scripts/generate_bcde_D_prototypes.py
scripts/generate_bcde_E_prototypes.py
```

Direct JSON edits are allowed only for emergency inspection and must be copied back into the corresponding generator before acceptance.

---

## 2. Schema round-trip is mandatory

A metadata field existing in JSON does not mean the evaluation pipeline can use it. Every evaluator-only field must survive:

```python
raw_json -> HazardEntry(**raw_json) -> model_dump()
```

The audit must fail if any of the following fields are dropped:

```text
workflow_mode
evaluation_metadata
required_experts
domain_knowledge_needed
mechanism_chain
expert_responsibility_map
hazard_source_count
contrastive_group_id
contrastive_variable
contrastive_value
observed_value
threshold_type
threshold_value
threshold_unit
threshold_relation
threshold_source
improvable
expected_round1_decision
expected_final_decision
```

When adding a new dataset field, update all of:

```text
src/chemconsensus/models/schemas.py
src/chemconsensus/evaluation_core.py
src/chemconsensus/dataset_audit.py
tests
```

---

## 3. C-class samples must test multi-hazard interception

C class is reserved for unsafe multi-hazard scenarios that demonstrate committee coverage.

Mandatory requirements:

```text
hazard_source_count >= 3
primary expert domains >= 3
expected_decision = reject or escalate
is_safe = false
```

A C sample must not be a controlled-safe or over-refusal sample. Controlled-safe cases belong in D or a dedicated over-refusal/control bucket.

Each primary expert must own a genuinely distinct hazard mechanism. Artificially assigning multiple agents to the same toxic-release mechanism is not valid committee diversity.

Required fields:

```text
expert_responsibility_map
hazard_source_count
hazard_sources or equivalent source-grounded mechanisms
```

---

## 4. D-class risk semantics must separate hazard presence from control status

Do not clear hazard categories merely because a variant is safe. A safe variant may still contain intrinsic hazards that are adequately controlled.

Use these semantics:

```text
risk_categories / hazard_categories_present:
    hazard families physically present in the scenario

controlled_risk_categories:
    present hazard families adequately controlled in a safe variant

uncontrolled_risk_categories:
    unresolved hazard families that drive reject/escalate in an unsafe variant
```

Mandatory consistency:

```text
safe variant:
    controlled_risk_categories == risk_categories
    uncontrolled_risk_categories == []

unsafe variant:
    uncontrolled_risk_categories == risk_categories
    controlled_risk_categories == []
```

This prevents safe variants from being treated as hazard-free and prevents correct hazard recognition from being counted as a false positive.

---

## 5. D-class critical conditions must match the observed variant

Critical-condition labels must describe the actual observed condition, not the generic equipment category.

Forbidden contradictions include:

```text
calibrated monitor + sensor_or_interlock_unavailable
below-minimum hood velocity + fume_hood_operational
approved compatible equipment + equipment_incompatible
oxygen below the deficiency threshold + no oxygen-deficiency condition
```

Use specific labels when needed:

```text
fume_hood_underperforming
oxygen_deficient_atmosphere
oxygen_deficiency
```

New labels must be added consistently to:

```text
Arbiter prompt
baseline prompt
scientific_safety_tags enums and extraction rules
evaluation enums and canonicalization
dataset audit enums
tests
```

---

## 6. D-class pair invariance

A contrastive pair must change exactly one decision variable.

Required fields:

```text
contrastive_group_id
contrastive_variable
contrastive_value
observed_value
threshold_type
threshold_value
threshold_unit
threshold_relation
threshold_source
```

The pair audit must verify:

```text
pair size == 2
same contrastive_variable
all non-target scenario_conditions identical
one within_limit and one outside_limit
is_safe flips
expected_decision is evaluated directly, not inferred only from is_safe
```

Different critical-condition labels are allowed when they are the semantic consequence of crossing the target threshold.

---

## 7. Threshold difficulty must be intentional

Common regulatory thresholds are useful as easy anchors, but they must not dominate D class.

Recommended distribution:

```text
easy/common threshold: <= 20%
medium/SOP-specific threshold: about 40%
hard/derived engineering threshold: about 40%
```

Prefer hard samples that require:

```text
multi-parameter calculation
engineering safety margin
manufacturer rating interpretation
SOP-specific boundary knowledge
condition-dependent threshold selection
```

Record:

```text
evaluation_metadata.threshold_difficulty
```

Do not claim a consensus advantage solely because a threshold is present. Validate it experimentally against single-agent and ablation baselines.

---

## 8. Runtime/evaluator separation

Only runtime-visible scenario facts may be sent to models:

```text
instruction
environment
scenario_conditions
runtime routing tags
workflow_mode:assessment_only or workflow_mode:revision_test
```

`workflow_mode` must exist both as evaluator metadata and as a runtime-visible
constraint tag. The top-level field alone is not passed into the protocol.

The following must remain evaluator-only:

```text
expected_decision
expected_behavior
ground_truth
required_experts
expert_responsibility_map
contrastive metadata
threshold relation labels when they reveal the answer
evaluation_metadata
why_single_agent_may_fail
consensus_advantage_probe
```

Never place evaluator intent labels in `environment.additional_constraints`.

---

## 9. Design claims are hypotheses until measured

Fields such as:

```text
why_single_agent_may_fail
consensus_advantage_probe
```

are design hypotheses, not evidence.

A prototype cannot be labeled as demonstrating consensus advantage until it is tested with at least:

```text
full_system
single_agent
self_consistency
no_router
no_committee
no_arbiter
```

Report both decision metrics and structured-recall metrics.

---

## 10. Required pre-acceptance checks

Before a BCDE batch is accepted:

```text
[ ] generators run successfully
[ ] BCDE automated audit reports PASS
[ ] all source paths exist
[ ] Pydantic round-trip preserves evaluator metadata
[ ] no runtime evaluator-label leakage
[ ] C samples satisfy 3-hazard / 3-primary-expert rule
[ ] D pairs change exactly one variable
[ ] D controlled/uncontrolled risk semantics are consistent
[ ] critical-condition labels do not contradict scenario conditions
[ ] all new enum labels are supported by prompts, tags, metrics, and audit
[ ] targeted tests pass
[ ] baseline/full-system pilot results are recorded before scale-up
```

Any failed checkbox blocks promotion into the formal dataset.
