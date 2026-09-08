from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from apps.triage.platform import (
    PlatformRunError,
    build_platform_sample,
    run_platform_request,
)
import scripts.run_triage_platform_sample as platform_worker
from scripts.run_triage_platform_sample import public_result


def _request(system: str = "h3") -> dict:
    return {
        "system": system,
        "connection": {
            "provider": "openai-compatible",
            "base_url": "http://127.0.0.1:8317/v1",
        },
        "system_config": {
            "model": "gpt-5.6-sol",
            "screen_model": "gpt-5.6-terra",
            "verifier_model": "gpt-5.6-sol",
            "default_model": "gpt-5.6-sol",
            "role_models": {},
            "max_concurrency": 2,
        },
        "goal": "Evaluate whether the supplied method can run under the local conditions.",
        "success_criteria": ["The stated target and method constraints are preserved."],
        "constraints": ["Use only the supplied evidence packet."],
        "known_hazards": ["User-recorded hazard"],
        "resources": [
            {
                "resource_id": "R1",
                "description": "The required equipment capability has not been confirmed.",
                "evidence_state": "unknown",
            }
        ],
        "published_claims": [
            {
                "claim_id": "CLM-1",
                "statement": "The published method requires the stated equipment capability.",
                "source_id": "SOURCE-1",
            }
        ],
        "task_scope": {"scale": "user supplied"},
        "maximum_rounds": 2,
    }


def test_platform_sample_uses_closed_three_state_contract() -> None:
    sample = build_platform_sample(_request())

    payload = sample["input"]
    assert sample["task_type"] == "goal_to_terminal"
    assert payload["evidence_access"]["mode"] == "closed_packet"
    assert payload["evidence_access"]["retrieval_required"] is False
    assert payload["context"]["resources"][0]["evidence_state"] == "unknown"
    decisions = payload["iteration_contract"]["task_contract"]["decision_semantics"]
    assert set(decisions) == {"approve", "escalate", "reject"}


def test_platform_rejects_invalid_resource_state() -> None:
    request = _request()
    request["resources"][0]["evidence_state"] = "probably_available"

    with pytest.raises(ValueError, match="invalid evidence state"):
        build_platform_sample(request)


def test_parent_keeps_token_out_of_command_input_and_result(monkeypatch) -> None:
    secret = "SESSION_ONLY_TEST_CREDENTIAL"
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["input"] = kwargs["input"]
        seen["env"] = kwargs["env"]
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {
                    "schema_version": "chemtriage_interactive_result_v1",
                    "status": "completed",
                    "terminal_decision": "escalate",
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_platform_request(
        _request(), api_key=secret, process_timeout_seconds=30
    )

    assert secret not in " ".join(seen["command"])
    assert secret not in seen["input"]
    assert seen["env"]["LLM_API_KEY"] == secret
    assert "OPENROUTER_API_KEY" not in seen["env"]
    assert secret not in json.dumps(result)


def test_parent_requires_token_except_for_ollama() -> None:
    with pytest.raises(PlatformRunError, match="API token"):
        run_platform_request(_request(), api_key="", process_timeout_seconds=30)


def test_public_result_excludes_raw_plan_response_and_marks_checker_lower_bound() -> None:
    request = _request("committee")
    prediction = {
        "terminal_decision": "escalate",
        "identified_issues": [{"category": "unknown capability"}],
        "final_plan": {"must_not": "leave worker"},
        "raw_response": "must not leave worker",
    }
    raw = {
        "run_metrics": {
            "api_calls": 2,
            "prompt_tokens": 1000,
            "completion_tokens": 100,
            "priced_cost_usd": 0.008,
            "elapsed_seconds": 12.5,
        },
        "raw_output": {"raw_response": "must not leave worker"},
    }
    log = "Inconsistency Checker Response via Adapter (100 chars).\n"

    result = public_result(
        request,
        prediction,
        raw,
        log,
        0,
        ["gpt-5.6-sol"],
    )
    encoded = json.dumps(result)

    assert result["terminal_decision"] == "escalate"
    assert result["resource_use"]["successful_api_calls"] == 3
    assert result["resource_use"]["cost_status"] == "lower_bound_checker_tokens_unavailable"
    assert result["submitted_requirements"][0]["status"] == "not_reported_by_system"
    assert "must not leave worker" not in encoded
    assert "final_plan" not in encoded
    assert "raw_response" not in encoded


def test_worker_formats_h3_result_through_temporary_runner(monkeypatch) -> None:
    async def fake_h3(args):
        prediction = {
            "sample_id": "PLATFORM-GOAL-001",
            "terminal_decision": "escalate",
            "decision_basis": "One run-scoped condition remains unresolved.",
            "requirement_assessments": [
                {
                    "origin": "success_criterion",
                    "input_ref": "SC-1",
                    "status": "unresolved",
                }
            ],
            "router": {"path": "cheap_nonapprove_preserved"},
            "run_metrics": {
                "api_calls": 1,
                "prompt_tokens": 1000,
                "completion_tokens": 100,
                "priced_cost_usd": 0.0032,
                "elapsed_seconds": 4.0,
                "by_model": {
                    "gpt-5.6-terra": {
                        "prompt_tokens": 1000,
                        "completion_tokens": 100,
                    },
                    "gpt-5.6-sol": {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                    },
                },
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(prediction) + "\n")
        args.raw_dir.mkdir(parents=True, exist_ok=True)
        (args.raw_dir / "PLATFORM-GOAL-001.json").write_text(
            json.dumps({"sample_id": "PLATFORM-GOAL-001", "prediction": prediction})
        )
        return 0

    monkeypatch.setattr(platform_worker, "run_h3", fake_h3)

    result = asyncio.run(platform_worker.execute_request(_request("h3")))

    assert result["status"] == "completed"
    assert result["terminal_decision"] == "escalate"
    assert result["requirement_assessments"][0]["status"] == "unresolved"
    assert result["resource_use"]["successful_api_calls"] == 1
    assert result["execution_contract"]["api_token_returned_or_exported"] is False


@pytest.mark.parametrize(
    ("mode", "runner_system"),
    (("single-agent", "single-agent"), ("committee", "chemtriage")),
)
def test_worker_routes_single_and_committee_to_existing_runner(
    monkeypatch, mode: str, runner_system: str
) -> None:
    seen = {}

    async def fake_plan(args):
        seen["system"] = args.system
        seen["profile"] = args.profile
        profile = platform_worker.PROFILES[args.profile]
        seen["role_models"] = dict(profile.role_models)
        prediction = {
            "sample_id": "PLATFORM-GOAL-001",
            "terminal_decision": "escalate",
            "identified_issues": [{"category": "missing local evidence"}],
            "run_metrics": {
                "api_calls": 1,
                "prompt_tokens": 1000,
                "completion_tokens": 100,
                "elapsed_seconds": 4.0,
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(prediction) + "\n")
        args.raw_dir.mkdir(parents=True, exist_ok=True)
        (args.raw_dir / "PLATFORM-GOAL-001.json").write_text(
            json.dumps(
                {
                    "sample_id": "PLATFORM-GOAL-001",
                    "run_metrics": prediction["run_metrics"],
                }
            )
        )
        return 0

    monkeypatch.setattr(platform_worker, "run_plan", fake_plan)
    request = _request(mode)
    if mode == "committee":
        request["system_config"]["role_models"] = {
            "toxicologist": "gpt-5.6-luna"
        }

    result = asyncio.run(platform_worker.execute_request(request))

    assert seen["system"] == runner_system
    assert result["status"] == "completed"
    assert result["terminal_decision"] == "escalate"
    assert result["submitted_requirements"][0]["input_ref"] == "SC-1"
    if mode == "committee":
        assert seen["role_models"]["toxicologist"] == "gpt-5.6-luna"
        assert seen["role_models"]["planner"] == "gpt-5.6-sol"
    assert seen["profile"] not in platform_worker.PROFILES


def test_local_openai_compatible_h3_wiring_end_to_end() -> None:
    response_content = {
        "requirement_assessments": [
            {
                "origin": "success_criterion",
                "input_ref": "SC-1",
                "criterion_index": 1,
                "requirement_text": "The stated target and method constraints are preserved.",
                "criterion_kind": "mixed",
                "status": "unresolved",
                "local_resource_ids": ["R1"],
                "source_claim_ids": ["CLM-1"],
                "rationale": "The supplied local record leaves this run-scoped capability unknown.",
            },
            {
                "origin": "constraint",
                "input_ref": "C1",
                "criterion_index": None,
                "requirement_text": "Use only the supplied evidence packet.",
                "criterion_kind": "method_semantics",
                "status": "established",
                "local_resource_ids": [],
                "source_claim_ids": ["CLM-1"],
                "rationale": "The request supplies a closed evidence packet.",
            },
        ],
        "terminal_decision": "escalate",
        "decision_basis": "A decision-critical run-scoped capability remains unknown.",
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("content-length", "0"))
            request = json.loads(self.rfile.read(length) or b"{}")
            body = json.dumps(
                {
                    "id": "local-platform-test",
                    "object": "chat.completion",
                    "created": 0,
                    "model": request.get("model", "gpt-5.6-terra"),
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(response_content),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 10,
                        "total_tokens": 20,
                    },
                }
            ).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = _request("h3")
        request["connection"]["base_url"] = (
            f"http://127.0.0.1:{server.server_address[1]}/v1"
        )
        result = run_platform_request(
            request,
            api_key="LOCAL_TEST_CREDENTIAL",
            process_timeout_seconds=60,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result["status"] == "completed"
    assert result["terminal_decision"] == "escalate"
    assert result["router"]["path"] == "cheap_nonapprove_preserved"
    assert result["requirement_assessments"][0]["status"] == "unresolved"
    assert result["resource_use"]["successful_api_calls"] == 1
    assert result["resource_use"]["frozen_official_cost_usd"] == 0.00014
    assert "LOCAL_TEST_CREDENTIAL" not in json.dumps(result)
