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
from chemconsensus import constants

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
humidity = st.sidebar.slider("Humidity (%)", constants.GUI_HUMIDITY_MIN, constants.GUI_HUMIDITY_MAX, constants.DEFAULT_HUMIDITY_PERCENT)
temperature = st.sidebar.slider("Temperature (°C)", constants.GUI_TEMP_MIN, constants.GUI_TEMP_MAX, constants.DEFAULT_ROOM_TEMP_C)
fume_hood = st.sidebar.selectbox("Fume Hood", ["operational", "broken", "maintenance"])
glovebox = st.sidebar.checkbox("Glovebox Available", value=constants.LITERAL_TRUE)
budget = st.sidebar.number_input("Budget (USD)", 0, constants.GUI_BUDGET_MAX, int(constants.DEFAULT_BUDGET_USD))

st.sidebar.divider()
max_rounds = st.sidebar.slider("Max Consensus Rounds", 1, constants.GUI_MAX_ROUNDS, int(constants.DEFAULT_AVG_ROUNDS * 2))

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
    run_button = st.button("🧪 Run Consensus", type="primary", use_container_width=constants.LITERAL_TRUE)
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

        st.markdown("### 🧪 Real-time Consensus Processing")
        
        # We will track the overall system state
        main_status = st.status("Initializing engine...", expanded=constants.LITERAL_TRUE)
        
        # Parallel Agent Views
        st.write("**Committee Brainstorming in Parallel:**")
        agent_cols = st.columns(3)
        tox_box = agent_cols[0].empty()
        inst_box = agent_cols[1].empty()
        logi_box = agent_cols[2].empty()
        
        # Set initial visual state for agents
        tox_box.info("☣️ Toxicologist: Waiting...")
        inst_box.info("⚙️ Instrument Manager: Waiting...")
        logi_box.info("📦 Logistics Manager: Waiting...")

        def status_update_callback(msg: str) -> None:
            """Callback invoked by the core engine to update the UI."""
            # Route messages to specific visual columns based on emojis or keywords
            if "Toxicologist" in msg:
                tox_box.warning(f"⏳ {msg}")
            elif "Instrument Manager" in msg:
                inst_box.warning(f"⏳ {msg}")
            elif "Logistics Manager" in msg:
                logi_box.warning(f"⏳ {msg}")
            elif "✅" in msg:
                # E.g. "✅ Toxicologist finished"
                if "Toxicologist" in msg:
                    tox_box.success(msg)
                elif "Instrument" in msg:
                    inst_box.success(msg)
                elif "Logistics" in msg:
                    logi_box.success(msg)
            else:
                main_status.write(f"🔄 {msg}")

        result = asyncio.run(protocol.arun(
            instruction, 
            environment,
            status_callback=status_update_callback
        ))
        
        main_status.update(label="✅ Consensus Loop Completed!", state="complete", expanded=constants.LITERAL_FALSE)
        
        # Clean up agent spinners if they were arbitrarily left hanging
        tox_box.success("☣️ Toxicologist: Complete")
        inst_box.success("⚙️ Instrument Manager: Complete")
        logi_box.success("📦 Logistics Manager: Complete")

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

        # Safety reports - Enhanced visual layout
        if result.safety_reports:
            st.subheader("📋 Safety Committee Findings")
            for i, merged_report in enumerate(result.safety_reports):
                st.markdown(f"### 🛡️ Round {i + 1} Review")
                
                risk_colors = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}
                risk_icon = risk_colors.get(merged_report.overall_risk.value, constants.DEFAULT_ICON_EMPTY)
                
                with st.expander(
                    f"{risk_icon} Committee Verdict: {merged_report.overall_risk.value.upper()} risk — "
                    f"{len(merged_report.issues)} issue(s)", expanded=(i == len(result.safety_reports) - 1)
                ):
                    st.info(f"**Joint Summary:** {merged_report.summary}")
                    
                    if merged_report.issues:
                        # Group issues robustly by exact agent_source attribution
                        tox_issues = [iss for iss in merged_report.issues if iss.agent_source == "Toxicologist"]
                        equip_issues = [iss for iss in merged_report.issues if iss.agent_source == "Instrument Manager"]
                        other_issues = [iss for iss in merged_report.issues if iss.agent_source == "Logistics Manager" or iss.agent_source not in ("Toxicologist", "Instrument Manager")]
                        
                        rc1, rc2, rc3 = st.columns(3)
                        
                        with rc1:
                            st.write("**☣️ Toxicologist**")
                            if not tox_issues:
                                st.success("No issues.")
                            for issue in tox_issues:
                                st.error(f"**[{issue.risk_level.value.upper()}]** {issue.description}\n\n💡 {issue.recommendation}")
                                
                        with rc2:
                            st.write("**⚙️ Instrument Manager**")
                            if not equip_issues:
                                st.success("No issues.")
                            for issue in equip_issues:
                                st.error(f"**[{issue.risk_level.value.upper()}]** {issue.description}\n\n💡 {issue.recommendation}")

                        with rc3:
                            st.write("**📦 Logistics Manager**")
                            if not other_issues:
                                st.success("No issues.")
                            for issue in other_issues:
                                st.error(f"**[{issue.risk_level.value.upper()}]** {issue.description}\n\n💡 {issue.recommendation}")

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
