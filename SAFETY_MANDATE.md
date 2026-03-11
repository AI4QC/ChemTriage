# 🧪 ChemConsensus: Lab Deployment Safety Mandate (HKUST)

## ⚠️ CRITICAL DISCLAIMER

This system is an **Autonomous Safety Alignment Tool**. While it employs a multi-agent adversarial framework and physical physics simulation (Digital Twin), it is **NOT** a replacement for professional safety oversight.

**Deployment at HKUST or any research facility REQUIRES a qualified safety officer to review all final "APPROVED" plans.**

---

**🛡️ Safety Outcome: Defense-in-Depth**

The system ensures your safety via three layers of protection:

1. **MECHANISTIC VETO (Physics First)**: If our physics engine detects an explosion-prone molecular motif (like Azides or Peroxides), it triggers a **Hard Veto**. This is fixed in science and cannot be argued away.
2. **ADVERSARIAL CONSENSUS (Expert Debate)**: Your plan is reviewed by cross-disciplinary AI agents. If any expert feels there is a risk, the system favors caution.
3. **HARDWARE KILL-SWITCH & WATCHDOG**: If a real-world sensor breaches safety limits (Temp > 80°C), or if the **Distributed Watchdog** detects a software hang, an emergency stop signal is sent to immediately abort the process.

---

* **Mitigation, Not Just Rejection**: If a step is flagged as risky, the system directs the Planner to **add mitigation steps** (e.g., "Add ice-bath cooling") rather than simply vetoing.
* **Monte Carlo Variance Control**: Safety reviews are now backed by **10-iteration simulation variance checks**. Rejections are only upheld if the risk is statistically significant across multiple physical trajectories.
* **Closed-Loop Calibration**: The `DigitalTwin` adapts to your specific reactor's heat transfer mass through its automated experience archival protocol.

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
* Ensure the emergency stop is correctly mapped to your reactor's actual safety valves.
* Regularly review the `data/thermo/experience` folder to audit the system's "learned" behaviors.

## 🌌 CURRENT SYSTEM BOUNDARIES (Truth in Governance)

To prevent **Automation Bias** and ensure rigorous oversight, users must acknowledge the following inherent limitations of ChemConsensus:

1.  **Simulation Fidelity**: Our Digital Twin uses non-linear parametric models (physics_engine.json). While robust, it is an approximation. **High-viscosity polymerization and non-Newtonian multiphase flows** may exceed the predictive accuracy of current algorithms.
2.  **Cognitive "Red-Teaming" Gap**: LLMs (GPT/Claude) are probabilistic. While we employ adversarial consensus, a sufficiently sophisticated **chain-of-adversary prompt** may still bypass safety agents. Real-world structural chemistry remains the ultimate arbiter.
3.  **Hardware Integrity Reliance**: The `Sentinel` and `Watchdog` layers depend on the integrity of your lab sensors. **Failing to calibrate hardware** or ignoring sensor drift renders digital safety layers impotent. 
4.  **Synergistic Complexity**: While SMARTS rules capture known explosive motifs, the combinatorial explosion of "reagent + environment + catalyst" interactions means certain **novel synergistic risks** may pass as "benign" in LiteMode.

---

**Status: Logic-Hardened. Physics-Parametric. Watchdog-Verified. Transparency-Ensured.**
