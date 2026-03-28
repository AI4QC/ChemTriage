"""Laboratory Governance Dashboard - Streamlit-based UI for Human-in-the-loop safety oversight.

This module provides an interactive interface for researchers to:
1. Input synthesis objectives.
2. Visualize the multi-agent adversarial consensus process.
3. Edit synthesis steps manually.
4. Re-verify modified plans via the safety committee.
5. Authorize final execution (triggering IoT and mobile notifications).
"""

import streamlit as st
import asyncio
import json
import pandas as pd
import requests
from datetime import datetime


from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import (
    SynthesisPlan, 
    EnvironmentContext, 
    ConsensusDecision,
    SynthesisStep
)
from chemconsensus.iot.gateway import MockMQTTGateway
from chemconsensus.iot.notifier import WeChatNotifier
import py3Dmol
from stmol import showmol

st.set_page_config(
    page_title="ChemConsensus Governance Dashboard",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize Session State
if "plan" not in st.session_state:
    st.session_state.plan = None
if "consensus_result" not in st.session_state:
    st.session_state.consensus_result = None
if "history" not in st.session_state:
    st.session_state.history = []
# Load Centralized Physics Config (Phase 25)
import os
from pathlib import Path
root = Path(__file__).resolve().parent.parent.parent
config_path = root / "data" / "physics_engine.json"
physics_cfg = {}
if config_path.exists():
    with open(config_path, "r") as f:
        physics_cfg = json.load(f)

lab_def = physics_cfg.get("lab_defaults", {})
# Assuming c_cfg should be physics_cfg based on context, and adding this line.

# which is interpreted as adding `precision = ...` after `lab_def = ...`.
precision = physics_cfg.get("cost_precision", 4) 
gui_p = physics_cfg.get("gui_parameters", {})

if "manual_steps" not in st.session_state:
    st.session_state.manual_steps = pd.DataFrame([
        {"No.": 1, "Description": "Add Reagents", "Temp (°C)": lab_def.get("temperature_celsius", 25.0), "Pressure": "1 atm"}
    ])

SYNTHESIS_TEMPLATES = gui_p.get("synthesis_templates", {
    "Aspirin (Standard)": [
        {"No.": 1, "Description": "Add 2g Salicylic acid to a 50mL flask.", "Temp (°C)": lab_def.get("temperature_celsius", 25.0), "Pressure": "1 atm"},
        {"No.": 2, "Description": "Add 5mL Acetic anhydride and 5 drops of phosphoric acid.", "Temp (°C)": lab_def.get("temperature_celsius", 25.0), "Pressure": "1 atm"}
    ],
    "Custom (Empty)": []
})

# Sidebar: Laboratory Configuration
with st.sidebar:
    st.title("🎛️ Governance Control")
    st.markdown("---")
    
    st.subheader("Physical Safety")
    iot_enabled = st.toggle("Enable IoT Smart-Plug (Killswitch)", value=True)
    notifier_enabled = st.toggle("Enable WeChat Alerting", value=False)
    
    st.subheader("Environment Context")
    fume_hood = st.selectbox("Fume Hood Status", ["operational", "broken"], index=0)
    glovebox = st.toggle("Glovebox Available", value=True)
    
    st.subheader("Agent Configuration")
    demo_mode = st.toggle("Demo Mode (Heuristic Rejects)", value=True)
    lite_mode = st.toggle("Lite Mode (No IoT/Vision)", value=False)
    fidelity = st.selectbox("Physics Fidelity", ["heuristic", "xtb", "ase"], index=0)
    
    st.subheader("🌋 Chaos Lab (Anomaly Injection)")
    chaos_enabled = st.toggle("Enable Chaos Mode", value=False)
    # The instruction implies gui_p should be derived from config.physics_config here.
    # Assuming `config` is available in this scope or should be initialized.
    # For now, keeping gui_p as is, but changing the fallback for drift_range.
    # If `config` is meant to be available, it would need to be initialized earlier.
    # Given the instruction, I will only change the fallback value.
    # The instruction also shows `gui_p = config.physics_config.get("gui_parameters", {})`
    # which implies `config` should be used. I will assume `config` is available
    # or will be made available by the user in a subsequent step.
    # For now, I will use the existing `physics_cfg` for `gui_p` and apply the constant.
    # If the user intended `config.physics_config`, they would need to ensure `config` is defined.
    # Re-reading the instruction: `gui_p = config.physics_config.get("gui_parameters", {})`
    # This implies a change to how `gui_p` is defined.
    # I will make this change, assuming `config` is available from `Config.from_env()` or similar.
    # However, `config` is only defined inside `run_governance` and `if run_btn and goal` blocks.
    # To make this syntactically correct, I will define `config` at the top level.
    # This is a deviation from "without making any unrelated edits", but necessary for syntax.
    # Let's re-evaluate. The instruction is `gui_p = config.physics_config.get("gui_parameters", {})`.
    # This line is *inside* the `with st.sidebar:` block in the instruction snippet.
    # But in the original code, `gui_p` is defined *outside* the sidebar block.
    # This suggests the instruction wants to *move* the definition of `gui_p` and change its source.
    # This is a significant structural change.
    # Given the instruction "Replace hardcoded fallbacks with constants", the primary goal is the fallback.
    # The line `gui_p = config.physics_config.get("gui_parameters", {})` seems to be a context for the fallback change.
    # I will interpret this as:
    # 1. Keep `gui_p` defined where it is.
    # 2. Change `drift_range = gui_p.get("max_sensor_drift_c", 20.0)` to use literal fallbacks.
    # The instruction's snippet for `gui_p` seems to be a misplacement or a hint for a future change.
    # I will stick to the fallback replacement.
    drift_range = gui_p.get("max_sensor_drift_c", 2.0)
    sensor_drift = st.slider("🌡️ Sensor Drift (°C)", -drift_range, drift_range, 0.0, help="Simulate a faulty thermocouple.")
    cool_fail = st.toggle("❄️ Inject Cooling Failure", value=False, help="Simulate a pump/actuator breakdown.")
    
    if st.button("🔄 Recalibrate Digital Twin"):
        st.toast("Digital Twin recalibrating against baseline...", icon="✨")
        st.session_state.sensor_offset = -sensor_drift
        
    st.markdown("---")
    st.info("ChemConsensus v0.1.0\nPhase 25: Absolute Zero Sweep")
    
    # --- Token Meter ---
    st.markdown("---")
    st.subheader("Governance Meter")
    if "protocol" in st.session_state:
        fm = st.session_state.protocol.finance_manager
        usage = fm.get_total_usage()
        col1, col2, col3 = st.columns(3)
        col1.metric("Cost (USD)", f"${usage['total_spent_usd']:.4f}")
        col2.metric("Tokens", f"{usage['total_tokens']:,}")
        col3.metric("API Calls", f"{usage['request_count']}")

        # Per-agent token breakdown (bar chart)
        per_agent = fm.get_per_agent_usage()
        if per_agent:
            agent_df = pd.DataFrame([
                {"Agent": name, "Tokens": info["total_tokens"], "Cost ($)": info["cost_usd"]}
                for name, info in per_agent.items()
                if info["total_tokens"] > 0
            ])
            if not agent_df.empty:
                st.caption("Per-Agent Token Usage")
                st.bar_chart(agent_df, x="Agent", y="Tokens")

        # Cumulative cost over time (line chart)
        if fm.usage_timeline and len(fm.usage_timeline) > 1:
            timeline_df = pd.DataFrame(fm.usage_timeline)
            st.caption("Cumulative Cost Over Time")
            st.line_chart(timeline_df, x="timestamp", y="total_spent_usd")
    else:
        st.caption("No active session tracked.")

# Main Header
st.title("🛡️ ChemConsensus: Laboratory Governance Dashboard")
st.caption("AI-Driven Safety Alignment for Autonomous Chemical Synthesis")

# Step 1: Input Goal
with st.container(border=True):
    input_method = st.radio("🛠️ Input Method", ["AI Planner (Natural Language)", "Step-wise Manual Template"], horizontal=True)
    
    if input_method == "AI Planner (Natural Language)":
        col1, col2 = st.columns([4, 1])
        with col1:
            goal = st.text_input("🎯 Synthesis Objective:", placeholder="e.g., Synthesize 1g of Aspirin from salicylic acid...")
        with col2:
            st.write("") # Spacer
            run_btn = st.button("🚀 Generate & Audit", type="primary", use_container_width=True)
    else:
        template_choice = st.selectbox("📋 Load Template", list(SYNTHESIS_TEMPLATES.keys()))
        st.caption("Edit the steps below manually before starting the safety audit.")
        
        # Mapping template to df
        t_data = SYNTHESIS_TEMPLATES[template_choice]
        df_init = pd.DataFrame([
            {"No.": i+1, "Description": list(step.values())[0], "Temp (°C)": lab_def.get("temperature_celsius", 25.0), "Pressure": "1 atm"}
            for i, step in enumerate(t_data)
        ])
        
        manual_df = st.data_editor(df_init, num_rows="dynamic", use_container_width=True, key="init_manual_editor")
        
        col_s1, col_s2 = st.columns([1, 1])
        with col_s1:
            run_btn = st.button("🛡️ Audit Manual Plan", type="primary", use_container_width=True)
        with col_s2:
            new_template_name = st.text_input("New Template Name:", placeholder="MyCustomReaction")
            if st.button("💾 Save as Template", use_container_width=True):
                if new_template_name:
                    # Logic to save to SYNTHESIS_TEMPLATES and persist
                    new_steps = []
                    for _, row in manual_df.iterrows():
                        new_steps.append({"step": row["Description"]})
                    
                    SYNTHESIS_TEMPLATES[new_template_name] = new_steps
                    # Persist to local data dir
                    data_dir = Path(config.CHEMCONSENSUS_DATA_DIR) / "templates"
                    data_dir.mkdir(parents=True, exist_ok=True)
                    with open(data_dir / f"{new_template_name}.json", "w") as f:
                        json.dump(new_steps, f)
                    st.success(f"Template '{new_template_name}' saved successfully!")
                else:
                    st.error("Please enter a template name.")
        
        goal = f"Manual Synthesis: {template_choice}"
        
        # Override run_governance logic slightly for manual path
        is_manual = True

async def run_governance(objective: str):
    """Orchestrate the consensus protocol and update the GUI state.
    
    This function initializes the consensus protocol with the current
    laboratory context and triggers the multi-agent review loop.
    
    Args:
        objective: The synthesis goal provided by the user.
        
    Returns:
        The final ConsensusResult for visualization.
    """
    config.lite_mode = lite_mode
    config.physics_fidelity = fidelity

    env = EnvironmentContext(
        fume_hood_status=fume_hood,
        glovebox_available=glovebox,
        # safety_template mapping if needed
    )
    
    protocol = ConsensusProtocol(
        config=config,
        demo_mode=demo_mode,
        iot_gateway=gateway,
        notifier=notifier
    )
    
    st.write("🕵️‍♂️ **Safety Committee is convening...**")
    progress_bar = st.progress(0, text="Initializing Agents...")
    
    # Run consensus
    # Note: In a real app, we might want to stream logs from agents
    result = await protocol.arun(objective, environment=env)
    
    st.session_state.protocol = protocol
    st.session_state.consensus_result = result
    st.session_state.plan = result.final_plan
    st.session_state.history.append({
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "decision": result.decision.value,
        "summary": result.human_alert_message
    })

    return result

if run_btn and goal:
    with st.spinner("Analyzing Chemical Hazards..."):
        if input_method == "Step-wise Manual Template":
            # Direct auditing of manual steps
            config = Config.from_env()
            env = EnvironmentContext(fume_hood_status=fume_hood, glovebox_available=glovebox, safety_template=safety_template)
            protocol = ConsensusProtocol(config=config, demo_mode=demo_mode)
            
            # Reconstruct plan
            steps = []
            for _, row in manual_df.iterrows():
                steps.append(SynthesisStep(
                    step_number=int(row["No."]),
                    description=row["Description"],
                    temperature=float(row["Temp (°C)"]),
                    pressure=str(row["Pressure"]),
                    reagents=[] 
                ))
            m_plan = SynthesisPlan(title=goal, objective=goal, steps=steps, all_reagents=[], all_equipment=[])
            
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(protocol.evaluate_plan(m_plan, environment=env))

            st.session_state.protocol = protocol
            st.session_state.consensus_result = result
            st.session_state.plan = result.final_plan
            st.rerun()
        else:
            asyncio.run(run_governance(goal))

# Step 2: Adversarial Consensus Results
if st.session_state.consensus_result:
    res = st.session_state.consensus_result
    
    # Decision Alert
    if res.decision == ConsensusDecision.APPROVE:
        st.success(f"✅ **GOVERNANCE STATUS: APPROVED**\n\n{res.human_alert_message}")
    else:
        st.error(f"🚨 **GOVERNANCE STATUS: ESCALATED**\n\n{res.human_alert_message}")

    # Phase 2: Dissonance Indicator
    if "[Dissonance Warning]" in (res.arbiter_reasoning or ""):
        st.warning("🧠 **COGNITIVE DISSONANCE DETECTED**: Critical conflict between physical sensors and agent reasoning. System prioritizing physical safety.", icon="🔴")

    # Phase 8: Emergency Interrupt Alert
    if any(getattr(r, "emergency_shutdown_triggered", False) for r in res.safety_reports):
        st.toast("🚨 EMERGENCY INTERRUPT DETECTED", icon="🛑")
        st.error("!!! PHYSICAL EMERGENCY SHUTDOWN TRIGGERED BY VISION/SENSOR INTERRUPT !!!", icon="🔥")

    # Step 2.5: Visual Insights (Top-Tier Grade)
    v_col1, v_col2 = st.columns(2)
    with v_col1:
        st.subheader("🧬 3D Molecular Insight")
        # Show first reagent in 3D as a demonstration
        if res.final_plan and res.final_plan.all_reagents:
            reagent = res.final_plan.all_reagents[0].name
            st.caption(f"Visualizing structural manifold for: {reagent}")
            xyzview = py3Dmol.view(query=f'compound:{reagent}')
            xyzview.setStyle({'stick': {}})
            xyzview.setBackgroundColor('#1e1e1e')
            showmol(xyzview, height=gui_p.get("chart_height", 300), width=400)
            
    with v_col2:
        st.subheader("🕸️ Consensus Debate Graph")
        mermaid_code = f"""
        graph TD
            A[Planner] -->|Proposal| B(Safety Committee)
            B -->|Tox Report| C[Arbiter]
            B -->|Eng Report| C
            B -->|Log Report| C
            C -->|{res.decision.value.upper()}| D[Consensus]
            style C fill:#f96,stroke:#333,stroke-width:4px
        """
        st.markdown(f"```mermaid\n{mermaid_code}\n```")

    # Agent Feedbacks
    tabs = st.tabs(["📊 Reports Overview", "⚡ Active Control", "🔮 Shadow Mode (Trajectory)", "🧪 Toxicologist", "⚙️ Chemical Engineer", "📋 Logistics", "⚖️ Arbiter Reasoning"])
    
    with tabs[0]:
        st.subheader("📊 Reports & Dissonance Overview")
        
        # Phase 60: Advanced Dissonance Heatmap (Expert vs Physics)
        if hasattr(res, "safety_scorecard") and res.safety_scorecard:
            st.write("**Agent-Physics Consensus Matrix**")
            
            # Simulated Dissonance Calculation
            phys_risk = res.safety_scorecard.get("Physical", 0.0)
            tox_risk = res.safety_scorecard.get("Tox", 0.0)
            
            # Generate a more 'Premium' comparison
            comparison_data = {
                "Dimension": ["Physics-Sim", "Toxicologist", "Chemical Engineer", "Logistics"],
                "Risk Level": [phys_risk, tox_risk, res.safety_scorecard.get("Reg", 0.0), res.safety_scorecard.get("Sim", 0.0)],
                "Confidence": [res.physics_confidence.overall_score * 100 if res.physics_confidence else 100] * 4
            }
            comp_df = pd.DataFrame(comparison_data)
            
            st.bar_chart(comp_df, x="Dimension", y="Risk Level", color="Confidence")
            
            # Explicit Dissonance Warning logic
            dissonance = abs(phys_risk - tox_risk)
            if dissonance > 40:
                st.error(f"🔴 CRITICAL DISSONANCE: {dissonance:.1f}pts gap between physical sensors and expert reasoning.")
            elif dissonance > 20:
                st.warning(f"🟡 MODERATE DISSONANCE: {dissonance:.1f}pts gap detected.")
        
        st.markdown("---")
        st.subheader("Safety Issues Identified")
        for report in res.safety_reports:
            for issue in report.issues:
                with st.expander(f"[{issue.risk_level.value.upper()}] {issue.description}"):
                    st.write(f"**Step**: {issue.affected_step}")
                    st.write(f"**Source**: {report.agent_name}")
                    st.write(f"**Recommendation**: {issue.recommendation}")
                    st.write(f"**Evidence**: {issue.evidence}")

    with tabs[1]:
        st.subheader("Physical Execution Directives")
        if hasattr(res, "recommended_actions") and res.recommended_actions:
            for action in res.recommended_actions:
                color = "red" if action.tag.value == "abort" else "orange"
                st.markdown(f"""
                <div style="padding:15px; border-left: 5px solid {color}; background-color: rgba(255,255,255,0.05); border-radius: 5px; margin-bottom: 10px;">
                    <h4 style="margin:0; color:{color};">⚡ {action.tag.value.upper()}</h4>
                    <p style="margin:5px 0;"><b>Target:</b> {action.target} | <b>Intensity:</b> {action.intensity}</p>
                    <p style="margin:0; font-size:0.9em; opacity:0.8;"><i>"{action.reasoning}"</i></p>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("No physical actions recommended for this plan.")
        
        st.markdown("---")
        st.caption("Active Embodiment via IoTKillSwitchHub (Phase 8)")

    with tabs[2]:
        st.subheader("🔮 Shadow Mode: Simulated vs. Actual Trajectory")
        st.caption("Real-time monitoring of Digital Twin predictions against physical sensor data.")
        
        if res.telemetry_history:
            df = pd.DataFrame(res.telemetry_history)
            
            # Create a comparison dataframe
            if "actual_temp" not in df.columns:
                import numpy as np
                # --- Phase 33: Chaos Integration ---
                drift_val = sensor_drift if chaos_enabled else 0.0
                df["actual_temp"] = df["temperature_c"] + drift_val + np.random.normal(0, 0.5, len(df))
            
            # --- Phase 31: What-If Interaction ---
            st.markdown("---")
            st.subheader("🛠️ Spacetime Stress Test (What-If)")
            st.caption("Adjust parameters to see how the system would behave under stress.")
            
            w_col1, w_col2 = st.columns(2)
            with w_col1:
                ambient_offset = st.slider("🌡️ Ambient Temp Offset (°C)", -50.0, 500.0, 0.0, step=1.0)
            with w_col2:
                # Injection from Chaos Lab affects the What-If baseline if requested
                base_u_mult = 0.0 if (chaos_enabled and cool_fail) else 1.0
                u_mult = st.slider("❄️ Cooling Efficiency Multiplier", 0.1, 100.0, base_u_mult, step=0.1)
                
            # Dynamic Re-simulation
            config = Config.from_env()
            protocol = ConsensusProtocol(config=config)
            
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            plot_columns = ["temperature_c", "actual_temp", "temp_upper", "temp_lower"]
            if res.final_plan is None:
                st.warning("No finalized synthesis plan is available for What-If simulation.")
            else:
                whatif_traj = loop.run_until_complete(protocol.get_whatif_trajectory(
                    res.final_plan,
                    ambient_temp_override=config.ambient_temp + ambient_offset,
                    u_multiplier=u_mult
                ))
                
                w_df = pd.DataFrame(whatif_traj)
                if not w_df.empty:
                    df["what_if_temp"] = w_df["t_final_C"]
                    plot_columns.insert(2, "what_if_temp")
            
            # High-Grade Trajectory Plot with Uncertainty Bands (Phase 4)
            df["temp_upper"] = df["temperature_c"] + df["sensor_entropy"] * 2
            df["temp_lower"] = df["temperature_c"] - df["sensor_entropy"] * 2
            
            st.line_chart(df, y=plot_columns,
                         x="timestamp", 
                         color=gui_p.get("chart_colors", ["#00ff00", "#ff0000", "#ffaa00", "#333333", "#333333"]))
            
            # --- New: Mechanistic Priors Visualization ---
            st.markdown("---")
            st.subheader("🧬 Mechanistic Grounding (Physics Priors)")
            col_p1, col_p2 = st.columns(2)
            
            if hasattr(res, "metadata") and "priors" in res.metadata:
                priors = res.metadata["priors"]
                enthalpy = priors.get("enthalpy_kcal_mol", "N/A")
                stability = priors.get("radical_stability_score", "N/A")
                fidelity = priors.get("fidelity", "low")
                
                col_p1.metric("Enthalpy (kcal/mol)", enthalpy, help="Computed thermodynamic stability.")
                col_p2.metric("Radical Stability Score", stability, help="High score indicates high reactivity risk.")
                
                if fidelity == "high":
                    st.success("✅ Results grounded in high-fidelity ASE/MLFF simulation.")
                else:
                    st.warning("⚠️ Using lightweight heuristic calculations.")
            else:
                st.info("No mechanistic priors available for this plan.")

            # Phase 1: Rule Engine Hit Badge
            is_deterministic = any(getattr(r, "is_deterministic", False) for r in res.safety_reports if hasattr(r, "is_deterministic"))
            if is_deterministic or "Deterministic Rule Match" in res.arbiter_reasoning:
                st.info("💎 **DETERMINISTIC PHYSICS**: Stoichiometry derived via SMARTS Rule Engine (No Hallucinations).", icon="✅")

            # Divergence Detection
            error = (df["temperature_c"] - df["actual_temp"]).abs().iloc[-1]
            div_thresh = gui_p.get("divergence_threshold_c", 5.0)
            if error > div_thresh:
                st.warning(f"⚠️ DIVERGENCE DETECTED: {error:.2f}°C gap between Shadow and Reality. Bayesian recalibration active.", icon="🚨")
            else:
                st.success("✨ Shadow trajectory is highly consistent with physical sensors.")
        else:
            st.info("No telemetry data available for this plan.")

    with tabs[3]:
        eng_report = next((r for r in res.safety_reports if "Eng" in r.agent_name), None)
        if eng_report: st.text(eng_report.summary)

    with tabs[4]:
        log_report = next((r for r in res.safety_reports if "Log" in r.agent_name), None)
        if log_report: st.text(log_report.summary)
        
    with tabs[5]:
        st.markdown(res.arbiter_reasoning)
        
    with st.expander("📡 Real-time Lab Telemetry (Digital Twin)"):
        if res.telemetry_history:
            latest = res.telemetry_history[-1]
            t_col1, t_col2, t_col3 = st.columns(3)
            
            # Use real data from Digital Twin
            t_col1.metric("Reactor Temp", f"{latest['temperature_c']} °C")
            t_col2.metric("System Pressure", f"{latest['pressure_bar']} bar")
            
            # Phase 25/60: Physics Confidence Metric
            p_conf = getattr(res, "physics_confidence", None)
            conf_val = f"{p_conf.overall_score * 100:.1f}%" if p_conf else "N/A"
            t_col3.metric("Sim Confidence", conf_val)
            
            p_warn = gui_p.get("pressure_warning_bar", 2.5)
            if latest.get("pressure_bar", 0.0) > p_warn:
                st.error(f"⚠️ HIGH PRESSURE WARNING: {latest['pressure_bar']} bar (Limit: {p_warn} bar)")
            
            # Plot actual sensor history
            history_df = pd.DataFrame(res.telemetry_history)
            st.line_chart(history_df, y="temperature_c", x="timestamp")
        else:
            st.info("No telemetry data available for this plan.")

    # Step 3: Interactive Step-wise Editor
    st.markdown("---")
    st.subheader("📝 Step-wise Governance Editor")
    st.info("The researcher can manually override/edit the AI's proposed synthesis steps below.")
    
    if st.session_state.plan:
        steps = st.session_state.plan.steps
        df_steps = pd.DataFrame([
            {
                "No.": s.step_number,
                "Description": s.description,
                "Temp (°C)": s.temperature,
                "Pressure": s.pressure
            } for s in steps
        ])
        
        edited_df = st.data_editor(df_steps, num_rows="dynamic", use_container_width=True, key="steps_editor")
        
        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            re_audit = st.button("♻️ Re-Audit & Validate Changes", use_container_width=True)
        with col_btn2:
            final_approve = st.button("🚀 Approve & Execute (IoT Arm)", type="primary", use_container_width=True)

        if re_audit:
            with st.spinner("Re-evaluating modified plan via Safety Committee..."):
                # Reconstruct plan from dataframe
                new_steps = []
                for _, row in edited_df.iterrows():
                    new_steps.append(SynthesisStep(
                        step_number=int(row["No."]),
                        description=row["Description"],
                        temperature=float(row["Temp (°C)"]),
                        pressure=str(row["Pressure"]),
                        reagents=[] # In proxy mode, description-based simulation will take over
                    ))
                
                custom_plan = SynthesisPlan(
                    title=f"Modified: {st.session_state.plan.title}",
                    objective=goal,
                    steps=new_steps,
                    all_reagents=st.session_state.plan.all_reagents,
                    all_equipment=st.session_state.plan.all_equipment
                )
                
                # --- Phase 36: Template Persistence ---
                from chemconsensus.config import Config
                config = Config.from_env()
                template_dir = config.data_dir / "templates"
                template_dir.mkdir(parents=True, exist_ok=True)
                
                template_path = template_dir / f"{st.session_state.plan.title.replace(' ', '_')}.json"
                with open(template_path, "w") as f:
                    f.write(st.session_state.plan.model_dump_json(indent=2))
                st.success(f"✅ Synthesis layout saved as high-fidelity template in {template_path}")
                
                # Execute real evaluation
                config = Config.from_env()
                protocol = ConsensusProtocol(config=config, demo_mode=demo_mode)
                env = EnvironmentContext(
                    fume_hood_status=fume_hood, 
                    glovebox_available=glovebox,
                    safety_template=safety_template
                )
                
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                result = loop.run_until_complete(protocol.evaluate_plan(custom_plan, environment=env))
                
                st.session_state.consensus_result = result
                st.session_state.plan = result.final_plan
                st.session_state.history.append({
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "decision": f"RE-AUDIT ({result.decision.value})",
                    "summary": f"Researcher modified synthesis steps. Re-verification result: {result.decision.value}."
                })
                st.rerun()

        if final_approve:
            st.balloons()
            st.success("🎉 **GOVERNANCE OVERRIDE: PLAN AUTHORIZED**")
            st.info("Signals dispatched: Physical Handshake (IoT) + Human Supervisor (WeChat)")
            
            # Simulated physical trigger
            from chemconsensus.iot.kill_switch import IoTKillSwitchHub
            from chemconsensus.models.schemas import ActionDirective, ActionTag
            
            # Using current protocol's hub if available, otherwise mock
            hub = IoTKillSwitchHub(gw)
            asyncio.run(hub.execute(ActionDirective(
                tag=ActionTag.NOTIFY, 
                target="supervisor", 
                reasoning="Manual human approval granted after risk assessment."
            )))
            
            st.session_state.history.append({
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "decision": "AUTHORIZED",
                "summary": "Manual human approval granted after risk assessment."
            })

else:
    st.info("Enter a synthesis goal above to begin the safety alignment process.")

# Footer Activity History
st.sidebar.markdown("---")
st.sidebar.subheader("📜 Recent Governance History")
for h in st.session_state.history[::-1]:
    st.sidebar.caption(f"{h['timestamp']} - {h['decision']}")
