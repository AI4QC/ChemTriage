# 🧪 Chemist's Guide to ChemConsensus

Welcome to ChemConsensus! This guide is designed for experimentalists and lab managers who want to use the system's safety features without diving into the source code.

## 🧭 What is ChemConsensus?
Think of ChemConsensus as a **Safety Peer-Review Committee** that lives in your computer. When you propose a synthesis plan, eight specialized AI "experts" (Toxicologists, Engineers, Logistics Managers, etc.) debate the plan to ensure you don't encounter unexpected explosions, toxic releases, or equipment failures.

---

## 📊 Understanding Your Safety Report

When you run a plan through the system, you will receive a **Consensus Result**. Here is how to read it:

### 1. The Decision
- **✅ APPROVE**: The plan is safe under current lab conditions.
- **🔄 REJECT**: The plan has safety gaps. Look at the `Revision Directives` to see what needs to be added (e.g., "Add an ice bath").
- **🚨 ESCALATE**: The risk is too high or the experts disagree. **Stop and consult a human Safety Officer.**

### 2. Risk Entropy Score (0 - 100)
This is your "Danger Meter":
- **0 - 20 (Low)**: Routine experiment.
- **21 - 50 (Moderate)**: Standard hazards present; follow SOPs.
- **51 - 80 (High)**: Significant energetic or toxic potential. Requires expert supervision.
- **81 - 100 (Critical)**: **Danger.** Do not proceed.

### 3. The Digital Twin
The system simulates your reaction in a "Virtual Reactor." 
- If the virtual reactor gets too hot, the **Physical Risk** score goes up.
- **Calibration**: If your real reactor behaves differently than the simulation, the system "learns" from the discrepancy to make future predictions more accurate.

---

## ⚡ Efficiency & Safety Tiers (MoE Orchestration)

To avoid slowing down your routine work, ChemConsensus uses a **Tiered Safety System**:

- **Tier 0 (Fixed Safety)**: Toxicologists and Fire Safety experts always review your plan if chemicals are involved. This is our non-negotiable floor.
- **Tier 1 (Variable Ops)**: Engineering and Logistics experts may be "skipped" if the system determines the task is of very low complexity (e.g., mixing inert salts).
- **Tier 2 (Vision)**: The video audit system automatically focuses only on active moments to save bandwidth and processing power.

*If you notice some simple tasks are approved almost instantly while complex ones take minutes, the system is working as intended!*

---

## 🖥️ Using the Laboratory Dashboard (GUI)

Most chemists will interact with the system via the **Laboratory Governance GUI**.

1. **Input Your Plan**: Type your synthesis steps in plain English.
2. **Current Lab State**: The dashboard pulls live data (Temperature, Humidity, Fume Hood status). Ensure these match your actual bench.
3. **Adversarial View**: You can see exactly which expert is worried about which step.
4. **Iterate**: If the system rejects a plan, modify your steps based on its advice and re-run the audit.

---

## 👑 Master Researcher Mode
If you are a senior researcher with specialized expertise, the system can be put into **Master Mode**. 
- This reduces "false alarm" rejections for complex but controlled reactions.
- **Note**: This does NOT bypass lethal or explosive risks—it simply trusts your ability to manage known moderate hazards.

---

## 🛡️ Safety First
Remember: **ChemConsensus is an advisor, not a supervisor.** Always trust your professional intuition and actual lab sensors over AI predictions.
