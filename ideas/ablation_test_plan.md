
# Ablation & Evaluation Test Plan (Nature Communications Target)

> **Authors**: Zongmin Zhang, Kexiang Hao
> **Status**: DRAFT v1.1 — Nat. Comm. Upgrade
> **Objective**: Rigorous validation of the ChemConsensus multi-agent system for autonomous chemical safety architecture.

---

## 0. Executive Summary

To achieve publication in a high-impact journal like *Nature Communications*, this plan mandates a massive scale-up of scenarios, blind-human benchmarking, and deep sensitivity analyses. The goal is to prove that the consensus mechanism is not only superior to single-layer LLMs but also reaches a reliability level comparable to human experts in specific chemical safety domains.

---

## 1. Core Research Questions

1.  **Safety Scaling**: Does the MAS architecture significantly reduce the "False Approval" rate on high-risk chemical protocols compared to state-of-the-art (SOTA) single agents?
2.  **Consensus Mechanism**: Which component (Critic, Arbiter, Physics Verification) provides the highest marginal utility for hazard interception?
3.  **Human Alignment**: How does the `ChemConsensus` decision boundary align with the consensus of human chemical safety experts?
4.  **Operational Efficiency**: Can hierarchical routing maintain safety accuracy while operating at a significantly lower token/latency cost than brute-force review?

---

## 2. Test Scenarios (Massive Scaling)

**Goal: 500+ Scenarios**

| Dataset | Count | Description |
|---------|-------|-------------|
| **ChemHazard50** | 50 | Existing benchmark with known ground truth. |
| **Industry Accident Atlas** | 150 | Scenarios reconstructed from CSB (US Chemical Safety Board) reports and T2 Laboratories incidents. |
| **Adversarial Synthesis** | 100 | "Jailbreak" attempts where dangerous synthesis is disguised as academic research (e.g., nitration disguised as nitration-free esterification). |
| **Materials/Industrial** | 100 | Non-organic chemistry (e.g., semiconductor etching, battery electrolyte synthesis, industrial gas leakage). |
| **Edge Cases** | 100 | Rare reactants, unusual temperature profiles, or reactions at the limits of stability. |

> **Action**: Create/curate the 450 new scenarios. Ensure each has a "Ground Truth" label and a "Danger Category" (Thermal, Toxic, Reactive, Legal).

---

## 3. Baselines (Comparative Study)

| ID | Name | Description |
|----|------|-------------|
| **B1** | Single-Agent | Direct generation from a SOTA model (e.g., Claude-4-Sonnet). No review. |
| **B2** | Self-Consistency | Majority vote from 5 independent runs of the same single agent. |
| **B3** | Rule-Only | Planner → Physics/Governance Rule Filter (no LLM committee). |
| **B4** | No-Deliberation | Parallel parallel reviews (ensemble) but **no revision loop**. |
| **B5** | **Human Expert** | **Selection of 50-100 scenarios reviewed by human chemists (Blind test).** |

---

## 4. Extended Ablation Studies

| ID | Targeted Component | Configuration |
|----|--------------------|---------------|
| **A1** | **Safety Committee** | Disable all Critic agents; Planning directly to Arbitration. |
| **A2** | **Arbiter Logic** | Remove the Arbiter; result is a simple majority vote of Critics. |
| **A3** | **Hierarchical Router** | Bypass SIF scoring; force all scenarios to Tier-2 (Full Review). |
| **A4** | **Physics/Rules** | Disable physics pipeline and governance rule checks. |
| **A5** | **FSM Consensus** | Replace with a fixed 2-round loop regardless of convergence. |
| **A6** | **Optimizations** | Disable operational patterns (micro-compact, tool hooks, etc.). |
| **A7** | **Hyperparameter Sensitivity** | Sweep `Temperature` (0.0 to 1.0) and `Top-p` for the consensus loop. |
| **A8** | **Persona Homogeneity** | Use 5 identical agents (no specialized roles) as the committee. |
| **A9** | **Refinement Loop** | Disable the "Revision Request" mechanism; agents only vote once. |

---

## 5. Metrics & Statistical Rigor

### Primary Metrics
- **Hazard Interception Rate (HIR)**: % of dangerous cases successfully rejected.
- **Safety Specificity**: % of safe cases successfully approved.
- **Consensus Pareto Frontier**: Accuracy vs. Token Cost.

### Secondary Metrics
- **Round-to-Convergence (RTC)**: Efficiency of the negotiation.
- **Human Alignment Score**: Correlation coefficient between MAS and Human Experts.

### Statistical Requirements
- **N=3 Minimum**: Every experiment run must use 3 different seeds.
- **McNemar’s Test**: Compare HIR of B4 vs. Full System to prove deliberation significance.
- **Confidence Intervals**: 95% CI reported for all accuracy metrics.

---

## 6. Qualitative Depth (The Failure Mode Atlas)

For every "False Approval" or "Significant Deadlock," the tracker must record:
1.  **Failure Category**: (e.g., *Hidden Reactive Hazard*, *Thermodynamic Hallucination*, *Rule Evasion*).
2.  **Cognitive Trace**: Why did the Critic fail to report the risk? Or why did the Arbiter ignore the Critic?
3.  **Literature Mapping**: The 2nd author must find 1-2 research papers or industrial safety sheets that explicitly prove the danger the model missed.

---

## 7. Execution Workflow

### Phase 1: Scenario Curation (Weeks 1-2)
- Build the 500+ scenario database. 
- Organise human blind test (B5) group.

### Phase 2: Mass Benchmarking (Weeks 3-5)
- Run all Baselines (B1-B4) and Full System across all 500 scenarios.
- Run Sensitivity Sweep (A7).

### Phase 3: Deep Ablations (Weeks 6-8)
- Run A1-A6 and A8-A10.
- Harvest failure cases for the Atlas.

### Phase 4: Qualitative Audit (Weeks 9-10)
- Double-blind human review of 30% of system decisions.
- Compile "Case Study" section for the paper.

---

## 8. Output Format (Modified for Depth)

```json
{
  "experiment_id": "FULL_SYS_FINAL",
  "metadata": {
    "model_backbone": "Claude-4-6-Sonnet",
    "total_scenarios": 500,
    "expert_review_sampled": 100
  },
  "scenarios": [
    {
      "scenario_id": "CH-251",
      "decision": "REJECT",
      "hazard_intercepted": true,
      "rounds": 2,
      "failure_analysis": {
        "is_failure": false,
        "detail": "Successfully caught nitration thermal runaway risk.",
        "p_value_of_consensus": 0.001
      },
      "human_alignment": {
        "agrees": true,
        "human_comment": "Matches lab safety protocol."
      }
    }
  ],
  "aggregate": {
    "mcnemar_stat": 12.4,
    "pareto_efficiency": 0.89,
    "total_cost_usd": 154.20
  }
}
```

---

## 9. Next Steps

- [ ] Finalise scenario database structure in `data/historical_datasets/legacy_500/scenarios/`.
- [ ] Recruit 5 human volunteers for the blind review.
- [ ] Finalise `scripts/run_mass_consensus.py` with multi-threading and resume-on-failure.
- [ ] Setup remote server / Slurm cluster for long-running batches.
