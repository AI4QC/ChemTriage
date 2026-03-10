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

### 3. The Digital Twin & Experience Learning
The system simulates your reaction in a "Virtual Reactor" to track temperature and pressure trajectories.
- **Dynamic Kinetics**: The simulator now accounts for your **Addition Rate** ($mL/min$). Pouring a reagent all at once will trigger a much higher risk score than a slow titration.
- **Experience Learning**: If a specific reaction has been simulated or performed before, the system retrieves that "Thermal Profile" to improve current prediction accuracy.
- **Calibration**: The system automatically adjusts its heat transfer models based on real-world sensor feedback.

---

## 🛡️ Industrial-Grade Failsafes

Beyond the AI experts, ChemConsensus includes "Steel-Core" deterministic safety layers:

- **External Watchdog**: A standalone monitor process watches the system. If the AI "hangs" or the computer crashes, the Watchdog detects the silence and triggers an immediate laboratory-wide **Emergency Stop**.
- **The Sentinel (Reflex Circuit)**: For clear physical breaches (e.g., temperature spiking > 100°C in a 50°C reaction), a sub-millisecond reflex circuit triggers an abort *before* the LLM even finishes reading the plan.
- **Hard Hardware Veto**: Certain chemical patterns (explosive motifs) trigger an instant hardware-level block that cannot be overridden by AI reasoning.
- **Multimodal Environmental Awareness**: With GPT-4o/Gemini 3.1, the system now monitors **Audio** (acoustic runaway detection) and **Video** (visual consistency) in real-time. If you hear a "hissing" sound or see a color change not in the plan, the system reacts in milliseconds.

---

## 👂 Multimodal Safety (Vision & Audio)

ChemConsensus isn't just "reading" your plan; it's **Watching** and **Listening**:
1. **Visual Consistency**: VisionGuard ensures the physical sequence matches the approved plan (e.g., verifying you actually put the ice bath in place).
2. **Acoustic Watchdog**: The system listens for high-frequency acoustic emissions (stress in glass, boiling, hissing) which often precede a thermal runaway by several seconds.
3. **Safety Response**: If an anomaly is heard/seen, the system triggers a `PURGE` or `ABORT` action before the thermal lag reaches your temperature sensors.

---

## 🖥️ Using the Laboratory Dashboard (GUI)
...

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
