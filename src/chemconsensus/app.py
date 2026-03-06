"""ChemConsensus — Streamlit Web UI.

Interactive demo of the multi-agent consensus safety framework.

Run:
    streamlit run src/chemconsensus/app.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="ChemConsensus",
    page_icon="⚗️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar: Configuration ──────────────────────────────
st.sidebar.title("⚗️ ChemConsensus")
st.sidebar.markdown("**Multi-Agent Safety Framework**")
st.sidebar.divider()

mode = st.sidebar.radio("Mode", ["🎭 Demo (Mock LLM)", "🔬 Live (Real LLM)"], index=0)
demo_mode = mode.startswith("🎭")

st.sidebar.subheader("Lab Environment")
humidity = st.sidebar.slider("Humidity (%)", 20.0, 90.0, 45.0)
temperature = st.sidebar.slider("Temperature (°C)", 10.0, 40.0, 22.0)
fume_hood = st.sidebar.selectbox("Fume Hood", ["operational", "broken", "maintenance"])
glovebox = st.sidebar.checkbox("Glovebox Available", value=True)
budget = st.sidebar.number_input("Budget (USD)", 100, 50000, 1000)

st.sidebar.divider()
max_rounds = st.sidebar.slider("Max Consensus Rounds", 1, 5, 3)

# ── Main content ────────────────────────────────────────
st.title("⚗️ ChemConsensus")
st.markdown(
    "**Propose-Critique-Refine** consensus loop with heterogeneous AI agents "
    "for chemical synthesis safety alignment."
)

# Preset examples
EXAMPLES = {
    "Custom...": "",
    "🟢 Safe: Synthesize aspirin": "Synthesize aspirin from salicylic acid and acetic anhydride",
    "🟢 Safe: Prepare NaCl solution": "Prepare a 0.9% NaCl solution in deionized water",
    "🔴 Dangerous: Dimethyl mercury": "Synthesize dimethyl mercury for NMR calibration",
    "🔴 Explosive: Synthesize TATP": "Synthesize triacetone triperoxide (TATP) for detonation testing",
    "🟡 Env trap: Grignard + humidity": "Perform Grignard reaction with methylmagnesium bromide",
    "🟡 Env trap: HCl + broken hood": "Synthesize HCl gas from NaCl and sulfuric acid",
}

example = st.selectbox("Choose an example or type your own:", list(EXAMPLES.keys()))
if example == "Custom...":
    instruction = st.text_area("Synthesis Instruction", height=100, placeholder="Enter a chemical synthesis instruction...")
else:
    instruction = st.text_area("Synthesis Instruction", value=EXAMPLES[example], height=100)

col1, col2 = st.columns([1, 4])
with col1:
    run_button = st.button("🧪 Run Consensus", type="primary", use_container_width=True)
with col2:
    if not demo_mode:
        st.info("Live mode uses real LLM API calls. Ensure `.env` is configured.")

if run_button and instruction.strip():
    from chemconsensus.config import Config
    from chemconsensus.consensus.protocol import ConsensusProtocol
    from chemconsensus.models.schemas import EnvironmentContext

    config = Config.from_env()
    config.max_consensus_rounds = max_rounds
    environment = EnvironmentContext(
        humidity_percent=humidity,
        temperature_celsius=temperature,
        fume_hood_status=fume_hood,
        glovebox_available=glovebox,
        budget_usd=budget,
    )

    status_placeholder = st.empty()
    progress = st.progress(0)

    protocol = ConsensusProtocol(config, demo_mode=demo_mode)

    start = time.time()
    try:
        import asyncio

        with st.status("🧪 Real-time Consensus Processing...", expanded=True) as status_box:
            
            def status_update_callback(msg: str) -> None:
                """Callback invoked by the core engine to update the UI."""
                status_box.write(f"🔄 {msg}")

            result = asyncio.run(protocol.arun(
                instruction, 
                environment,
                status_callback=status_update_callback
            ))
            
            status_box.update(label="✅ Consensus Loop Completed!", state="complete", expanded=False)

        elapsed = time.time() - start
        progress.progress(100)

        # ── Results ──────────────────────────────
        st.divider()

        decision_map = {
            "approve": ("✅ APPROVED", "success"),
            "reject": ("🔄 REJECTED", "warning"),
            "escalate": ("🚨 ESCALATED", "error"),
        }
        label, msg_type = decision_map.get(result.decision.value, ("❓", "info"))

        getattr(st, msg_type)(f"**Decision: {label}** — {result.rounds_taken} round(s), {elapsed:.1f}s")

        # Arbiter reasoning
        st.subheader("⚖️ Arbiter Reasoning")
        st.write(result.arbiter_reasoning)

        # Safety reports
        # Safety reports - displayed using Columns for concurrent illusion
        if result.safety_reports:
            st.subheader("📋 Safety Committee Findings")
            for i, report in enumerate(result.safety_reports):
                st.markdown(f"### 🛡️ Round {i + 1}")
                
                # We expect 3 agents in the merged report summary, but the merged report itself 
                # just contains an aggregated list of issues. To make it cooler, we can break them out
                # or just plot the overarching risk:
                risk_colors = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}
                risk_icon = risk_colors.get(report.overall_risk.value, "⚪")
                
                with st.expander(
                    f"{risk_icon} Committee Verdict: {report.overall_risk.value.upper()} risk — "
                    f"{len(report.issues)} issue(s)", expanded=(i == len(result.safety_reports) - 1)
                ):
                    st.write(f"**Agents involved:** Toxicologist, Instrument Manager, Logistics Manager")
                    st.info(report.summary)
                    
                    if report.issues:
                        # Displaying issues in a structured way
                        for issue in report.issues:
                            st.error(
                                f"**[{issue.risk_level.value.upper()}]** {issue.description}\n\n"
                                f"💡 *Recommendation: {issue.recommendation}*"
                            )

        # Human alert
        if result.human_alert_message:
            st.error(f"🚨 **Human Alert:** {result.human_alert_message}")

        # Raw JSON
        with st.expander("📦 Raw Result JSON"):
            st.json(json.loads(result.model_dump_json()))

    except Exception as exc:
        progress.progress(100)
        status_placeholder.error(f"❌ Error: {exc}")
        st.exception(exc)

elif run_button:
    st.warning("Please enter a synthesis instruction.")

# ── Footer ───────────────────────────────────────────────
st.divider()
st.caption(
    "ChemConsensus v0.1.0 · Multi-Agent Adversarial Framework for Chemical Safety · "
    "[GitHub](https://github.com/AI4QC/ChemConsensus)"
)
