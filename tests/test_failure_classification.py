"""Whose fault a failed sample is decides what happens to the whole run.

Three outcomes, and mixing them up is expensive in both directions. An unpaid
account must stop the batch. A dropped connection must not: it is a gap to
re-run, and treating it as a verdict either voids a run that was fine or scores
infrastructure noise as chemistry. Only a real workflow failure is a result
about this system.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import run_plan_benchmark_v1 as runner_module  # noqa: E402
from run_plan_benchmark_v1 import _classify_failure  # noqa: E402


def test_a_dropped_connection_inside_revision_is_the_providers_fault() -> None:
    """The exact payload that lost the first paid probe of this experiment.

    It surfaced as `repair_execution_failed`, so it was filed as our own bug.
    What actually happened was a network blip.
    """
    payload = {
        "behavior": "repair_execution_failed",
        "metadata": {
            "internal_execution_error": "Revision failed: Connection error.",
            "repair_terminal_state": "repair_execution_failed",
        },
    }

    assert _classify_failure(payload) == (
        "provider_transient", "Revision failed: Connection error.",
    )


def test_an_unpaid_account_stops_the_batch() -> None:
    payload = {"error": "Access denied, please make sure your account is in good standing"}

    klass, _ = _classify_failure(payload)

    assert klass == "provider_fatal"


def test_a_rate_limit_is_a_gap_not_a_stop() -> None:
    payload = {"error": "RateLimitError: too many requests"}

    assert _classify_failure(payload)[0] == "provider_transient"


def test_a_real_workflow_failure_still_belongs_to_us() -> None:
    payload = {
        "behavior": "repair_execution_failed",
        "metadata": {"internal_execution_error": "Structured repair produced no plan"},
    }

    assert _classify_failure(payload)[0] == "internal"


def test_a_fatal_signature_outranks_a_transient_one() -> None:
    """An invalid key that also reports a connection problem is still fatal.

    Retrying it would burn the rest of the batch discovering the same thing.
    """
    payload = {"error": "invalid_api_key", "detail": "Connection error."}

    assert _classify_failure(payload)[0] == "provider_fatal"


def test_a_clean_payload_is_not_a_failure() -> None:
    assert _classify_failure({"behavior": "escalate_missing_information"}) is None


def test_our_own_committee_deadline_is_not_the_providers_fault() -> None:
    """Hit for real on PB1-GOAL-077 with `agent_timeout_s` at 120s.

    A bare "timed out" marker had classified this as provider noise, which
    would send a deterministic misconfiguration round the re-run loop forever:
    the same sample overruns the same locally-derived deadline every time.
    """
    payload = {"error": "Committee timed out after 120.0s."}

    assert _classify_failure(payload)[0] == "local_timeout"


def test_a_provider_read_timeout_is_still_the_providers_fault() -> None:
    assert _classify_failure({"error": "read timeout"})[0] == "provider_transient"


def test_a_proxy_with_no_credential_left_is_not_our_bug() -> None:
    """The three shapes CLIProxyAPI answers with while its one Codex credential
    is cooling down. Each used to land in `internal` -- the class that means the
    run failed because of something this system did, and must not be papered
    over with a re-run. 246 of the 257 gaps a refill was meant to close came
    back that way, so they were neither retried nor counted as infrastructure.
    """
    for message in (
        "RuntimeError: Planning failed: Error code: 400 - {'error': {'message': "
        "'unknown provider for model openai/gpt-5.6-sol', 'code': 'model_not_found'}}",
        "Error code: 503 - {'error': {'code': 'server_is_overloaded', 'message': "
        "'Our servers are currently overloaded. Please try again later.'}}",
        "Error code: 503 - {'error': {'message': 'auth_unavailable: no auth "
        "available (providers=codex, model=gpt-5.6-sol)'}}",
        "RateLimitError: All credentials for model gpt-5.6-luna are cooling down",
    ):
        payload = {"metadata": {"internal_execution_error": message}}
        classified = _classify_failure(payload)
        assert classified is not None, message
        assert classified[0] == "provider_transient", (message, classified[0])


def test_a_dead_key_still_stops_the_batch() -> None:
    """The transient list must not swallow the failures that repeat forever."""
    for message in ("AuthenticationError: invalid_api_key",
                    "Error: insufficient balance"):
        payload = {"metadata": {"internal_execution_error": message}}
        classified = _classify_failure(payload)
        assert classified is not None and classified[0] == "provider_fatal", message


def test_a_busy_gateway_beats_the_fatal_markers() -> None:
    """The proxy reports exhaustion as HTTP 400, litellm raises that as
    BadRequestError, and `badrequesterror` is a fatal marker -- so without an
    earlier check a busy gateway aborts the whole batch. Sixteen refill passes
    died this way with the account in good standing."""
    payload = {"metadata": {"internal_execution_error":
                            "ProviderExecutionError: Coordinator escalated: "
                            "BadRequestError: Error code: 400 - unknown provider "
                            "for model openai/gpt-5.6-sol"}}
    classified = _classify_failure(payload)
    assert classified is not None and classified[0] == "provider_transient"


def test_the_exception_path_reads_the_same_list_as_the_payload_path() -> None:
    """A failure arrives either inside a workflow payload or as a raised
    exception, and the two used to consult different marker lists: the same
    gateway outage came out as infrastructure on one path and `internal` -- this
    system's own bug, never re-run -- on the other."""
    text = ("RuntimeError: Planning failed: Error code: 400 - {'error': "
            "{'message': 'unknown provider for model openai/gpt-5.6-sol'}}")
    assert runner_module._provider_class_of_text(text) == "provider_transient"
    payload = {"metadata": {"internal_execution_error": text}}
    assert _classify_failure(payload)[0] == "provider_transient"


def test_a_dead_key_is_fatal_on_both_paths() -> None:
    text = "AuthenticationError: invalid_api_key"
    assert runner_module._provider_class_of_text(text) == "provider_fatal"
    assert _classify_failure(
        {"metadata": {"internal_execution_error": text}})[0] == "provider_fatal"
