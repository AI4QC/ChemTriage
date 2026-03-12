# 👑 ChemConsensus: Governance & Safety Policy Explainer

[中文版](GOVERNANCE_EXPLAINER.zh.md)

This document is intended for **Lab Managers, Safety Officers, and Principal Investigators**. It explains how to audit and adjust the safety "posture" of the autonomous lab without modifying the source code.

---

## 🏛️ The "Absolute Zero" Governance Architecture

ChemConsensus operates on the principle that safety policies must be human-readable and human-editable. We avoid "hard-coding" safety thresholds in the software logic. Instead, the AI committee derives its "morality" from external configuration files.

### 1. `governance.json`: The Policy Layer
This file defines the **Lab Rules**. Change this file to adjust how strict the AI agents are.

| Parameter | Type | Description |
|-----------|------|-------------|
| `max_allowed_exotherm_c` | Float | The maximum temperature rise allowed for a single step. |
| `max_power_density_w_ml` | Float | The maximum volumetric heat generation rate. |
| `safety_skepticism_level` | 0.0-1.0 | How much the Arbiter trusts the Planner relative to the Critics. |
| `is_master_mode` | Boolean | If true, relaxes "nuisance" flags for highly experienced users. |

### 2. `physics_engine.json`: The Science Layer
This file defines the **Physical Reality**. It contains the chemical constants and hazard motifs the system uses for simulation.

- **SMARTS Hazard Motifs**: Defines the molecular substructures that trigger an automatic "Mechanistic Veto."
- **Enthalpy Benchmarks**: Reference data for heat-of-reaction checks.
- **Cooling Coefficients**: Defines how fast your specific reactor can dissipate heat.

---

## 🚦 Tuning the Router: SIF & Triage

The **Safety Importance Factor (SIF)** is the "urgency" score for a synthesis plan. It determines which committee tier is activated.

$$SIF = \sum (Hazard\_Weight \times Concentration)$$

### How to Adjust SIF Sensitivity
In `governance.json`, you can modify the **SIF Weights** for different hazard categories (GHS):

- **Increasing the weight of "Flammability"** will make the system more likely to trigger Tier 2 (Full Committee) for solvent-heavy reactions.
- **Lowering the "Complexity" weight** allows experienced chemists to bypass full audits for routine but multi-step synthesis.

---

## 🛡️ Trust-Weighted Arbitration (TWA)

When agents disagree (e.g., the Toxicologist says "Yes" but the Engineer says "No"), the **Arbiter** uses TWA to break the tie.

- **Reputation Scores**: Each agent has a reputation based on its historical accuracy against the `DigitalTwin` physics simulation.
- **Domain Priority**: For a "Thermal Runaway" flag, the Chemical Engineer's "vote" carries 1.5x the weight of the Logistics Manager's vote.

---

## 🆘 Emergency Protocols

### The Hardware Watchdog
The system communicates with the lab's programmable logic controllers (PLCs).
1. **Pulse Heartbeat**: Every second, the AI sends a "pulse."
2. **Auto-Abort**: If the PLC stops receiving the pulse (software crash), it is programmed to automatically close gas valves and switch off heating mantles.

---

## 📈 Audit Workflow for Safety Officers

1. **Review Configs**: Regularly check `data/physics/governance.json` to ensure thresholds match the current lab ventilation/cooling capacity.
2. **Inspect Decision Logs**: Look at the `ConsensusReasoning` field in the audit logs. It provides a plain-English explanation of why certain plans were rejected.
3. **Calibrate the Digital Twin**: Compare the simulated exotherms against real sensor data. If the AI is consistently too cautious, increase the `cooling_efficiency` factor in the config.

---

**Status: Decentralized. Auditable. Physics-Anchored.**
