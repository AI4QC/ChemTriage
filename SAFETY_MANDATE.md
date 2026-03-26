# 🧪 ChemConsensus: Lab Deployment Safety Mandate

[中文版](SAFETY_MANDATE.zh.md)

## ⚠️ CRITICAL DISCLAIMER

This system is an **Autonomous Safety Alignment Tool**. While it employs a multi-agent adversarial framework and physical physics simulation (Digital Twin), it is **NOT** a replacement for professional safety oversight.

**Deployment in any research facility REQUIRES a qualified safety officer to review all final "APPROVED" plans.**

---

## 🛡️ Defense-in-Depth Architecture

ChemConsensus protects the lab through three distinct, overlapping layers:

### 1. MECHANISTIC VETO (Physics First)
- **Zero-Trust for LLMs**: We do not trust AI to "know" if a molecule is explosive. Instead, the system uses **SMARTS-based Motif Detection** to flag known explosive groups (Azides, Peroxides, Fulminates).
- **Hard Block**: If a "Mechanistic Veto" is triggered, the AI cannot argue its way out. The plan is terminated immediately.

### 2. ADVERSARIAL CONSENSUS (Expert Debate)
- **Diversity of Thought**: Your plan is simultaneously reviewed by a Toxicologist, Chemical Engineer, Ethical Reviewer, and Adversarial Auditor. 
- **Scientific Anchoring**: All experts are forced to ground their critiques in **Mechanistic Priors** (Physics) and **Experimental Priors** (Literature).
- **Conservative Bias**: The system is tuned to favor caution. A single principled objection from a specialized expert is often enough to trigger a `REJECT` or `ESCALATE` verdict.

### 3. HARDWARE KILL-SWITCH & WATCHDOG
- **The Sentinel**: A low-level "reflex" process monitors real-world sensors (Temperature, Pressure).
- **Absolute Limits**: If a sensor breaches a hard threshold (e.g., Temp > 80°C in a low-temp reaction), the Sentinel sends an **Abort Signal** to the hardware valves/switches independently of the AI's state.
- **Distributed Watchdog**: Watches the software itself. If the AI becomes unresponsive for more than 5 seconds, an emergency stop is triggered.

---

## 👑 The "Absolute Zero" Governance Standard

To ensure maximum transparency for chemists, we adhere to the **Absolute Zero** standard:

> [!IMPORTANT]
> **NO hidden magic numbers.** All safety thresholds used by the AI are externalized into configuration files that YOU can audit.

- **Transparency**: Every time the system flags a "High Risk" exotherm, it is comparing its simulation against the `max_allowed_exotherm_c` value in your lab config.
- **Auditability**: Before starting a shift, a Safety Officer can review `data/physics/governance.yaml` to ensure the safety ceilings match the specific volatility of the day's reagents.

---

## 🛑 REQUIRED DEPLOYMENT CONFIGURATION

For active laboratory use, you **MUST** ensure the following environment settings are locked:

| Variable | Recommended Value | Purpose |
|----------|-------------------|---------|
| `MAX_CONSENSUS_ROUNDS` | `3` | Ensures the committee debates at least 3 times before deciding. |
| `GOVERNANCE_POSTURE` | `Regulated` | Disables "relaxed" mode for standard research. |
| `IOT_MODE` | `LIVE` | Connects the system to actual physical sensors, not simulation mocks. |

---

## 🤝 The AI-Chemist Social Contract

By deploying this system, the research team agrees to:

1.  **Maintain a Human-In-The-Loop**: AI is a second pair of eyes, not the primary decision-maker.
2.  **Hardware Integrity**: Regularly calibrate the sensors. digital safety is only as good as the physical data it receives.
3.  **Audit the Experience**: Periodically review the `data/thermo/experience` folder. This is where the system stores "lessons learned" from previous simulations.

---

## 🌌 System Boundaries (Truth in Safety)

Chemists must remain aware of the following algorithmic limits:

- **Simulation Fidelity**: Our Digital Twin utilizes high-fidelity models (ASE/xTB). While extremely robust, **high-viscosity polymers or complex slurry flows** may yield higher uncertainty.
- **Synergistic Edge Cases**: While we catch known dangerous combinations via Literature Mining and PubChem, the infinite combination of reagents means **novel synergistic risks** should always be approached with manual oversight.

**Status: Audit-Ready. Physics-Parametric. Watchdog-Verified.**
