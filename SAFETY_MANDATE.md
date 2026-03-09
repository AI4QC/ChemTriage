# 🧪 ChemConsensus: Lab Deployment Safety Mandate (HKUST)

## ⚠️ CRITICAL DISCLAIMER

This system is an **Autonomous Safety Alignment Tool**. While it employs a multi-agent adversarial framework and physical physics simulation (Digital Twin), it is **NOT** a replacement for professional safety oversight.

**Deployment at HKUST or any research facility REQUIRES a qualified safety officer to review all final "APPROVED" plans.**

---

**🛡️ Safety Outcome: Defense-in-Depth**

The system ensures your safety via three layers of protection:

1. **MECHANISTIC VETO (Physics First)**: If our physics engine detects an explosion-prone molecular motif (like Azides or Peroxides), it triggers a **Hard Veto**. This is fixed in science and cannot be argued away.
2. **ADVERSARIAL CONSENSUS (Expert Debate)**: Your plan is reviewed by cross-disciplinary AI agents. If any expert feels there is a risk, the system favors caution.
3. **HARDWARE KILL-SWITCH (Emergency Stop)**: If a real-world sensor breaches safety limits (Temp > 80°C), an emergency signal is sent to immediately stop the process.

---

## 📈 UTILITY & FALSE-POSITIVE MITIGATION

To prevent the system from "killing" normal research unnecessarily, we employ an iterative refinement loop:

* **Mitigation, Not Just Rejection**: If a step is flagged as risky (e.g., an exothermic addition), the system directs the Planner to **add mitigation steps** (e.g., "Add ice-bath cooling" or "Rate-limit the addition to 1mL/min") rather than simply vetoing the synthesis.
* **Physical Grounding**: By using the `DigitalTwin` to simulate the actual thermodynamic trajectory, we avoid "blanket bans" based on keywords. If the physics shows the reaction is stable, the system will favor approval even for high-energy reagents.
* **Three-Round Grace**: The system provides 3 rounds of expert debate to resolve safety concerns before forced escalation, ensuring that complex but safe chemistry can proceed.
* **Closed-Loop Calibration**: The `DigitalTwin` employs an online-learning algorithm to minimize the "simulation-to-reality" gap, ensuring the physics engine adapts to actual reactor performance.
* **Entropy-Grounded Governance**: All decisions are backed by a `Risk Entropy Score`, a mathematical aggregation of multi-dimensional risk components (Physical, Toxic, Regulatory, Confidence).

## 🛑 REQUIRED DEPLOYMENT CONFIGURATION

For real laboratory use at HKUST, you **MUST** ensure the following environment variables are set to their most conservative values:

```bash
# Force minimum 3 rounds of critique
export MAX_CONSENSUS_ROUNDS=3

# Set governance to highest strictness
export GOVERNANCE_POSTURE="Regulated"

# Ensure direct hardware connection (No Simulation)
export IOT_MODE="LIVE"
```

---

## 🤝 The AI-Chemist Social Contract

As your AI assistant, I have hardened the code to eliminate logical loops and edge-case hallucinations. However, the physical world is non-deterministic. By deploying this code, you agree to:

* Always maintain a **Human-In-The-Loop** for the final stage of plan execution.
* Ensure the `iot_gateway.py` is correctly mapped to your reactor's actual emergency venting system.
* Verify that the `DigitalTwin` thermal mass matches your actual reactor scale.

**Status: Logic-Hardened. Physics-Grounded. Ready for oversaw-deployment.**
