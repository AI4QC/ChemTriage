"""Interactive three-state evaluation UI for ChemTriage.

Run with:
    streamlit run apps/triage/app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))

import chemtriage  # noqa: E402

LOCAL_PACKAGE = str(PROJECT / "src" / "chemtriage")
if LOCAL_PACKAGE not in chemtriage.__path__:
    chemtriage.__path__.insert(0, LOCAL_PACKAGE)

from apps.triage.platform import (
    COMMITTEE_ROLES,
    PlatformRunError,
    run_platform_request,
)


st.set_page_config(
    page_title="ChemTriage Three-State Test Platform",
    page_icon="⚗️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _nonempty_lines(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for record in frame.fillna("").to_dict(orient="records"):
        if any(str(value).strip() for value in record.values()):
            rows.append(record)
    return rows


def _without_secret(request: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(request))


def _show_decision(result: dict[str, Any]) -> None:
    decision = result.get("terminal_decision")
    if decision == "approve":
        st.success("APPROVE — supplied evidence supports the requested conditions")
    elif decision == "escalate":
        st.warning("ESCALATE — at least one decision-critical fact needs confirmation")
    elif decision == "reject":
        st.error("REJECT — a required condition is contradicted or the plan is infeasible")
    else:
        failure = result.get("failure") or {}
        st.error(f"No terminal decision: {failure.get('class') or 'unknown failure'}")


def _show_requirements(result: dict[str, Any]) -> None:
    requirements = result.get("requirement_assessments") or []
    if requirements:
        columns = (
            "origin",
            "input_ref",
            "requirement_text",
            "status",
            "criterion_kind",
            "local_resource_ids",
            "source_claim_ids",
            "rationale",
        )
        st.dataframe(
            [{key: row.get(key) for key in columns} for row in requirements],
            width="stretch",
            hide_index=True,
        )
        return
    submitted = result.get("submitted_requirements") or []
    if submitted:
        st.caption(
            "This system does not emit H3's per-obligation status ledger. The "
            "submitted requirements remain visible below; `not_reported_by_system` "
            "does not mean established or unresolved."
        )
        st.dataframe(submitted, width="stretch", hide_index=True)
    issues = result.get("identified_issues") or []
    unresolved = result.get("unresolved_issues") or []
    uncertainties = result.get("uncertainties") or []
    if issues or unresolved or uncertainties:
        st.caption("The system's structured issues and uncertainties are shown below.")
        st.json(
            {
                "identified_issues": issues,
                "unresolved_issues": unresolved,
                "uncertainties": uncertainties,
            },
            expanded=True,
        )
    else:
        st.info("This run returned no per-condition evidence record.")


def _show_resources(result: dict[str, Any]) -> None:
    usage = result.get("resource_use") or {}
    cost = usage.get("frozen_official_cost_usd")
    cost_status = usage.get("cost_status") or "unknown"
    if cost is None:
        cost_text = "Unavailable"
    elif cost_status.startswith("lower_bound"):
        cost_text = f">= ${cost:.4f}"
    else:
        cost_text = f"${cost:.4f}"
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Successful model calls", usage.get("successful_api_calls", 0))
    col2.metric("Input tokens", f"{int(usage.get('prompt_tokens') or 0):,}")
    col3.metric("Output tokens", f"{int(usage.get('completion_tokens') or 0):,}")
    col4.metric("Frozen official-price cost", cost_text)
    st.caption(f"Cost status: `{cost_status}`")
    checker = usage.get("committee_checker_correction")
    if checker:
        st.json({"committee_checker_correction": checker}, expanded=False)


if "triage_last_result" not in st.session_state:
    st.session_state.triage_last_result = None
if "triage_last_request" not in st.session_state:
    st.session_state.triage_last_request = None

st.title("ChemTriage Three-State Test Platform")
st.write(
    "Compare a single model, a configurable expert committee, or the H3 "
    "evidence-preserving router on the same closed evidence packet."
)
st.info(
    "Research evaluation only. The platform does not authorize or execute a "
    "laboratory procedure. It never performs external evidence retrieval."
)

with st.sidebar:
    st.header("Connection")
    provider_label = st.selectbox(
        "Provider",
        (
            "CLIProxyAPI / OpenAI-compatible",
            "OpenAI",
            "Anthropic",
            "DeepSeek",
            "Ollama (local)",
        ),
    )
    provider_map = {
        "CLIProxyAPI / OpenAI-compatible": "openai-compatible",
        "OpenAI": "openai",
        "Anthropic": "anthropic",
        "DeepSeek": "deepseek",
        "Ollama (local)": "ollama",
    }
    provider = provider_map[provider_label]
    default_base_url = (
        "http://127.0.0.1:8317/v1"
        if provider == "openai-compatible"
        else "http://127.0.0.1:11434/v1"
        if provider == "ollama"
        else ""
    )
    base_url = st.text_input(
        "Base URL",
        value=default_base_url,
        help="Required for OpenAI-compatible endpoints. Do not put credentials in the URL.",
    )
    api_token = st.text_input(
        "API token",
        type="password",
        help=(
            "Held only in this Streamlit session and the child process environment. "
            "It is not written to the sample, logs, or exported JSON."
        ),
    )
    request_timeout = st.number_input(
        "Per-call timeout (seconds)", min_value=30, max_value=1200, value=600, step=30
    )
    st.divider()
    st.header("System")
    system_label = st.selectbox(
        "Evaluation path",
        (
            "H3 evidence-preserving router",
            "Single model",
            "Configurable expert committee",
        ),
    )
    system_map = {
        "H3 evidence-preserving router": "h3",
        "Single model": "single-agent",
        "Configurable expert committee": "committee",
    }
    system = system_map[system_label]
    system_config: dict[str, Any]
    if system == "single-agent":
        system_config = {
            "model": st.text_input("Model", value="gpt-5.6-sol")
        }
    elif system == "h3":
        system_config = {
            "screen_model": st.text_input("Screen model", value="gpt-5.6-terra"),
            "verifier_model": st.text_input("Verifier model", value="gpt-5.6-sol"),
        }
    else:
        default_model = st.text_input("Default role model", value="gpt-5.6-sol")
        max_concurrency = st.slider("Committee concurrency", 1, 8, 4)
        with st.expander("Per-role model overrides"):
            role_frame = st.data_editor(
                pd.DataFrame(
                    [{"role": role, "model_override": ""} for role in COMMITTEE_ROLES]
                ),
                disabled=["role"],
                hide_index=True,
                width="stretch",
                key="triage_role_models",
            )
        role_models = {
            str(row["role"]): str(row["model_override"]).strip()
            for row in _records(role_frame)
            if str(row.get("model_override") or "").strip()
        }
        system_config = {
            "default_model": default_model,
            "role_models": role_models,
            "max_concurrency": max_concurrency,
        }

    maximum_rounds = st.slider("Maximum review rounds", 1, 3, 3)

input_tab, evidence_tab, result_tab = st.tabs(
    ["Task and local conditions", "Published evidence", "Result"]
)

with input_tab:
    goal = st.text_area(
        "Experiment goal",
        height=110,
        placeholder="Describe the experimental objective to be reviewed.",
    )
    success_text = st.text_area(
        "Success criteria — one per line",
        height=120,
        placeholder="State what must be true for this specific run to succeed.",
    )
    constraint_text = st.text_area(
        "Immutable constraints — one per line",
        height=120,
        placeholder="State reaction-specific conditions that may not be silently changed.",
    )
    hazard_text = st.text_area(
        "Known hazards — one per line",
        height=90,
        placeholder="Only hazards already established by the supplied packet.",
    )
    st.subheader("Local resources and controls")
    resources_frame = st.data_editor(
        pd.DataFrame(
            [
                {
                    "resource_id": "R1",
                    "description": "",
                    "evidence_state": "unknown",
                    "mutability": "mutable",
                }
            ]
        ),
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "evidence_state": st.column_config.SelectboxColumn(
                "Evidence state",
                options=(
                    "confirmed_available",
                    "unknown",
                    "confirmed_unavailable",
                    "not_applicable",
                ),
                required=True,
            )
        },
        key="triage_resources",
    )
    task_scope_text = st.text_area(
        "Task scope (optional JSON object)",
        value="{}",
        height=90,
        help="Use this for scale, target identity, pressure/temperature envelope, or other run scope.",
    )

with evidence_tab:
    st.write(
        "Add only claims available to the reviewer. Leaving a necessary fact out "
        "should remain unknown rather than being filled from outside knowledge."
    )
    claims_frame = st.data_editor(
        pd.DataFrame(
            [{"claim_id": "CLM-1", "statement": "", "source_id": "SOURCE-1"}]
        ),
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        key="triage_claims",
    )

run_clicked = st.button("Run three-state review", type="primary")
if run_clicked:
    try:
        task_scope = json.loads(task_scope_text or "{}")
        if not isinstance(task_scope, dict):
            raise ValueError("Task scope must be a JSON object.")
        request = {
            "system": system,
            "connection": {"provider": provider, "base_url": base_url.strip()},
            "system_config": system_config,
            "goal": goal,
            "success_criteria": _nonempty_lines(success_text),
            "constraints": _nonempty_lines(constraint_text),
            "known_hazards": _nonempty_lines(hazard_text),
            "resources": _records(resources_frame),
            "published_claims": _records(claims_frame),
            "task_scope": task_scope,
            "maximum_rounds": maximum_rounds,
            "request_timeout_seconds": float(request_timeout),
        }
        process_timeout = max(
            float(request_timeout) * float(maximum_rounds) * 8.0 + 60.0,
            180.0,
        )
        with st.spinner("Review in progress. No laboratory action is being executed."):
            result = run_platform_request(
                request,
                api_key=api_token,
                process_timeout_seconds=process_timeout,
            )
        st.session_state.triage_last_request = _without_secret(request)
        st.session_state.triage_last_result = result
    except (ValueError, PlatformRunError) as error:
        st.error(str(error))

with result_tab:
    result = st.session_state.triage_last_result
    if not result:
        st.info("Run a review to see the decision, evidence ledger, and resource use.")
    else:
        _show_decision(result)
        if result.get("decision_basis"):
            st.write(result["decision_basis"])
        requirement_view, resource_view, export_view = st.tabs(
            ["Evidence and issues", "Resource use", "Export"]
        )
        with requirement_view:
            _show_requirements(result)
        with resource_view:
            _show_resources(result)
            failure = result.get("failure") or {}
            if failure.get("class") or failure.get("message"):
                st.json({"failure": failure}, expanded=False)
        with export_view:
            export = {
                "schema_version": "chemtriage_interactive_export_v1",
                "request": st.session_state.triage_last_request,
                "result": result,
                "contains_api_token": False,
            }
            st.download_button(
                "Download configuration and result",
                data=json.dumps(export, ensure_ascii=False, indent=2),
                file_name="chemtriage-three-state-result.json",
                mime="application/json",
            )
            st.caption(
                "The export excludes the API token, raw model response, full logs, "
                "and any executable plan generated inside the worker."
            )
