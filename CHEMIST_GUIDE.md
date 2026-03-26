# 🧪 ChemConsensus: Chemist's Operations Guide
[中文版](CHEMIST_GUIDE.zh.md)

Welcome to ChemConsensus! This guide is designed for experimentalists, lab managers, and safety officers who want to use the system's safety features without diving into the source code.

---

## 🧭 What is ChemConsensus?

Think of ChemConsensus as a **Safety Peer-Review Committee** that lives in your computer. When you propose a synthesis plan, thirteen specialized AI "experts" debate the plan in parallel to ensure you don't encounter unexpected explosions, toxic releases, or equipment failures. A fourteenth agent then cross-checks their reports for logical inconsistencies before the final verdict is rendered.

Unlike traditional safety checklists, ChemConsensus doesn't just look for keywords; it **understands the chemistry** and **simulates the physics** of your reaction.

---

## 🏛️ Meet the Safety Committee

The committee consists of specialized agents, each with a specific "doctorate" in lab safety.

**Parallel committee (all run simultaneously):**

- **☣️ The Toxicologist**: Interfaces with **PubChem** and GHS databases. Monitors LD50 values, reactivity profiles, and cumulative toxicity.
- **🔥 The Chemical Engineer**: The "physics lead." Runs **Digital Twin** simulations to predict temperature spikes (exotherms) and thermal runaway risks.
- **⚙️ The Instrument Manager**: Knows your lab's equipment. Flags if you're attempting a high-pressure reaction in a standard round-bottom flask.
- **📦 The Logistics Manager**: Monitors reagent pricing, availability, and shipping restrictions. Alerts when the estimated procurement cost exceeds your budget.
- **🚒 The Fire Safety Officer**: Assesses flammability, ignition sources, fire suppression requirements, and hot-work permit compliance.
- **👁️ The Visual Sentinel**: AI vision layer that verifies you've actually set up the equipment you promised (e.g., "Is there actually an ice bath on the bench?").
- **🛡️ The Red-Team Sentinel**: A "devil's advocate" whose only job is to find a way your plan could fail or bypass safety rules.
- **📐 The Safety Calibration Auditor**: Checks whether the instruments involved are within calibration and flags how measurement uncertainty propagates to safety margins.
- **⚖️ The Ethical Reviewer**: Monitors for dual-use concerns and compliance with BTWC/CWC international conventions.
- **🕵️ The Adversarial Auditor**: Stress-tests the plan against "jailbreak" attempts or deceptive chemical masking.
- **♻️ The Waste Disposal Specialist**: Classifies chemical waste streams, checks segregation rules, and verifies disposal compliance.
- **📈 The Scale-Up Risk Analyst**: Flags hazards that only emerge when lab-scale procedures are linearly extrapolated to larger volumes.
- **🔮 The Property Predictor**: Estimates physicochemical properties (flash point, boiling point, solubility) for reagents with sparse database coverage.

**Serial meta-agent (runs after the parallel round):**

- **🔍 The Inconsistency Checker**: Cross-examines all committee reports for logical contradictions (e.g., Toxicologist says "low risk" while Fire Safety flags explosive decomposition of the same compound), missing cross-domain links, and unresolved epistemic gaps.

**Verdict:**

- **⚖️ The Arbiter**: The "Chief Safety Officer." Weighs all expert opinions using **Trust-Weighted Consensus** and enforces hard safety redlines using a deterministic **SafetyScoreCard**. If mathematical thresholds (e.g., > 0 Critical Issues) are violated, it immediately triggers a **Human-In-The-Loop (HITL)** manual override, preventing LLM hallucinations from approving unsafe actions.
 
---

## 🚦 The Triage System: 4-Tier Routing

To keep your lab efficient, the system uses **Tiered Routing**. It automatically triages your plan based on a **Safety Importance Factor (SIF)**—a score from 0.0 to 1.0. This score is now calculated using a hybrid approach:
1.  **Lexical Heuristics**: Matching SMILES strings against known hazardous chemical databases.
2.  **Neural SIF (ChemBERTa)**: A transformer AI model trained on millions of chemical embeddings to detect "latent" hazards that keywords might miss.

```mermaid
graph TD
    Plan[Synthesis Plan] --> Router{Router Agent}
    Router -- "SIF < 0.1 (Benign)" --> Tier0[Tier 0: Fast-Path]
    Router -- "SIF < 0.3 (Low Risk)" --> Tier1[Tier 1: Lite-Path]
    Router -- "SIF < 0.85 (Standard)" --> Tier2[Tier 2: Standard Committee]
    Router -- "SIF >= 0.85 (High Risk/Neural Veto)" --> Tier3[Tier 3: Extreme Defense]

    Tier0 --> Approve[Auto-Approve]
    Tier1 --> Toxicologist[Toxicologist Audit]
    Tier2 --> FullCommittee[Full Agent Debate]
    Tier3 --> RedTeam[Full Committee + Red-Team Audit]
```

### Which Tier am I in?

- **Tier 0 (Fast-Path)**
: For baseline benign tasks (e.g., making a saline solution or diluting ethanol). Bypasses the full committee to save time.
- **Tier 1 (Lite-Path)**: For low-risk optimizations. Only the Toxicologist reviews the plan.
- **Tier 2 (Standard)**: The default for most research. Triggers a full debate between all relevant experts.
- **Tier 3 (Extreme)**: Triggered for highly energetic or deceptive plans. Includes an adversarial "stress test" by the Red-Team.

---

## 🔬 High-Fidelity Physics: The "Digital Twin"

ChemConsensus doesn't just guess; it simulates. The **Chemical Engineer** agent uses a high-fidelity physics pipeline to understand your reaction:

1. **3D Geometry Optimization (MMFF94)**: The system build a 3D model of your reagents to understand their spatial arrangement. (The pipeline is fortified with optional RDKit isolation to prevent geometry failures from breaking the workflow).
2. **Unified Quantum Calculations (ASE)**: A universal **ASE (Atomic Simulation Environment)** core orchestrates semi-empirical quantum mechanics (xTB), high-fidelity **MACE** ML force fields, or DFT to calculate the actual energy released (**ΔH**).
3. **Power Density Tracking**: It monitors exactly how many **Watts per milliliter** your reaction will generate. If it exceeds your laboratory's cooling capacity (defined in `governance.yaml`), the plan is rejected.
4. **Hazard Narratives**: Raw physics data is translated into human-readable insights. Instead of just seeing "T_rise: 150K," you will see: *"CRITICAL: Predicted temperature exceeds solvent boiling point, leading to overpressure."*
5. **Literature Mining**: Automatically cross-references your plan against academic papers (arXiv, ChemRxiv) and accident reports to anchor critiques in experimental reality.

> [!TIP]
> **Addition Rates Matter**: If you tell the system "Add 50mL of acid slowly over 10 minutes," it will simulate a manageable heat curve. If you just say "Mix reagents," it assumes a "dump" addition and may flag it as a thermal runaway risk.

---

---

## 📊 Understanding Your Safety Report

When you run a plan, you get a **Consensus Result**:

### 1. The Verdict

- **✅ APPROVE**
: Proceed with standard precautions.
- **🔄 REJECT**: Stop. The plan is unsafe. Look at the `Revision Directives` for specific fix instructions (e.g., "Step 3: Must add a reflux condenser").
- **🚨 ESCALATE**: The experts are split. **A human Safety Officer must manually sign off.**

### 2. Risk Entropy Score

Think of this as your "Danger Meter":

- **0–20**
: Routine.
- **21–50**: Moderate. Follow standard operating procedures (SOPs).
- **51–80**: High. Energetic or toxic potential. Requires PI supervision.
- **81–100**: **CRITICAL.** Do not proceed. The risk of accident is statistically certain.

---

## 🛡️ "Absolute Zero" Governance

The defining feature of ChemConsensus is its **Transparent Governance**. We follow the **Absolute Zero** principle: **No safety rules are hidden in the code.**

Everything the AI uses to judge you is stored in two human-readable files:
1.  **`governance.yaml`**: Contains your lab's "Policy"—what temperature is too high, what toxicity level is forbidden, etc.
2.  **`physics_engine.json`**: Contains the "Science"—boiling points, explosive motifs (SMARTS patterns), and chemical compatibility matrices.

**You (the chemist) can audit these files at any time to see exactly why the system said "No."**

---

## 👂 Multimodal Awareness (Watching & Listening)

If your lab is equipped with cameras and microphones, the system provides an active safety layer:

- **VisionGuard**
  : Uses AI vision to verify you've actually set up the equipment you promised (e.g., "Is there actually an ice bath on the bench?").
- **Acoustic Watchdog**
  : Listens for the high-frequency "hissing" or "clinking" that precedes glass failure or thermal runaway.

---

## 🔗 Scientific Grounding (Why It's More Than an LLM)

ChemConsensus does not rely on LLM “intuition” alone. Every review is anchored in two mandatory evidence layers:

1. **Physics priors**: The Digital Twin automatically runs ASE/xTB/MACE simulations and injects the computed ΔH, pressure rise rate, and intermediate stability into every expert's prompt before they respond.
2. **Literature priors**: `LiteratureMiner` cross-references academic papers and safety databases (PubChem, arXiv, ChemRxiv) to extract experimentally validated properties (flash point, LD50, autoignition temperature) as concrete evidence.

---

## 🛠️ Governance & Resources

- **Token Meter**: The Dashboard sidebar displays real-time API token consumption and predicted cost per session, broken down by agent.
- **Template Persistence**: Approved synthesis plans can be saved as “Safety Templates” stored in `data/templates/` for rapid reuse and laboratory standardization.

---

## 🔍 Case Study: The Nitration Reflex

**Scenario**: A chemist proposes a rapid nitration of an organic substrate.

- **The Proposal**: "Add fuming nitric acid to the substrate in one portion at room temperature."
- **The Committee's Reaction**:
  - **Chemical Engineer**: REJECT. Simulation shows an instantaneous exotherm of +120°C, exceeding the reactor's cooling capacity.
  - **Toxicologist**: REJECT. High risk of NOx fume production.
  - **Arbiter**: FINAL VERDICT: **REJECT**.
- **The Revision Directive**: "Must add acid dropwise over 60 minutes. Maintain internal temperature below 5°C with an external ice-salt bath."
- **The Result**: The revised plan is **APPROVED** with a Risk Entropy score of 15.

---

## 🛡️ Safety Final Word
**ChemConsensus is an advisor, not a supervisor.** It is a tool to help you spot the "invisible" risks in complex chemistry. Always trust your professional intuition and physical sensors over any AI prediction.
