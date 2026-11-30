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


def test_an_unaffordable_provider_max_token_reservation_is_fatal() -> None:
    text = (
        "This request requires more credits, or fewer max_tokens. You requested "
        "up to 65536 tokens, but can only afford 51315."
    )
    assert runner_module._provider_class_of_text(text) == "provider_fatal"


def test_provider_finish_reason_error_is_transient() -> None:
    text = "Provider returned finish_reason=error with empty content"
    assert runner_module._provider_class_of_text(text) == "provider_transient"


def test_a_rate_limit_is_a_gap_not_a_stop() -> None:
    payload = {"error": "RateLimitError: too many requests"}

    assert _classify_failure(payload)[0] == "provider_transient"


def test_openrouter_inflight_budget_is_one_shared_provider_cooldown() -> None:
    text = (
        "APIStatusError: Error code: 402 - {'error': {'message': 'This request "
        "would exceed your available credits given your current in-flight "
        "requests. Retry after in-flight requests settle', 'metadata': "
        "{'reason': 'in_flight_budget_exhausted', 'limit_source': "
        "'openrouter_in_flight_budget'}}}"
    )
    payload = {"metadata": {"internal_execution_error": text}}

    assert _classify_failure(payload)[0] == "provider_transient"
    assert runner_module._provider_class_of_text(text) == "provider_transient"
    assert runner_module._provider_cooldown_message(payload)
    assert runner_module._provider_failure_message(payload)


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
    """The shapes CLIProxyAPI answers with while its Codex credential is gone.

    Each used to land in `internal` -- the class that means the run failed
    because of something this system did, and must not be papered over with a
    re-run -- so a refill neither retried them nor counted them as
    infrastructure.
    """
    for message in (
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


def test_auth_unavailable_stops_before_it_cascades_down_the_batch() -> None:
    payload = {
        "metadata": {
            "internal_execution_error": (
                "Error code: 503 - auth_unavailable: no auth available "
                "(providers=codex, model=gpt-5.6-sol)"
            )
        }
    }

    assert runner_module._provider_cooldown_message(payload)


def test_a_model_name_the_endpoint_does_not_have_is_our_bug() -> None:
    """`unknown provider for model` was in the transient list, on the reading
    that it is what the proxy says while its one credential cools down. It is
    not. Probed against a live CLIProxyAPI holding a working credential, in the
    same second:

        gpt-5.6-sol         -> 200, "ok"
        openai/gpt-5.6-sol  -> 400, unknown provider for model openai/gpt-5.6-sol

    A cooling-down credential fails both spellings; only the prefixed one
    failed, so the message is about the name. The two states also say different
    things -- an exhausted credential answers `auth_unavailable: no auth
    available`, which is covered by the test above and stays transient.

    It matters because the two classes give opposite instructions. Marked
    transient, all 136 gaps in the human cohort read as "safe to re-run,
    nothing to conclude", and the re-run spent ten minutes a sample re-asking a
    question already answered 400. Marked internal, they read as what they
    were: this system sending a name the endpoint does not have.
    """
    for message in (
        "RuntimeError: Planning failed: Error code: 400 - {'error': {'message': "
        "'unknown provider for model openai/gpt-5.6-sol', 'code': 'model_not_found'}}",
        "BadRequestError: Error code: 400 - {'error': {'code': 'model_not_found'}}",
    ):
        payload = {"metadata": {"internal_execution_error": message}}
        classified = _classify_failure(payload)
        assert classified is not None, message
        assert classified[0] == "internal", (message, classified[0])


def test_a_bad_model_name_is_never_reused_as_a_result() -> None:
    """Whatever class it carries, a record holding a 400 is not a verdict.

    `--resume-existing` reuses any stored record that is not a provider
    failure, so if the marker had been moved out of that tuple as well, the
    broken records would have been replayed as results.
    """
    from run_plan_benchmark_v1 import _provider_failure_message
    payload = {"metadata": {"internal_execution_error":
               "unknown provider for model openai/gpt-5.6-sol"}}
    assert _provider_failure_message(payload) is not None


def test_a_dead_key_still_stops_the_batch() -> None:
    """The transient list must not swallow the failures that repeat forever."""
    for message in ("AuthenticationError: invalid_api_key",
                    "Error: insufficient balance"):
        payload = {"metadata": {"internal_execution_error": message}}
        classified = _classify_failure(payload)
        assert classified is not None and classified[0] == "provider_fatal", message


def test_a_400_never_aborts_the_batch_as_a_dead_key() -> None:
    """The proxy reports both exhaustion and an unknown name as HTTP 400,
    litellm raises both as BadRequestError, and `badrequesterror` is a fatal
    marker -- and `provider_fatal` stops the whole batch. Sixteen refill passes
    died that way with the account in good standing, so both shapes have to be
    recognised before the fatal list is consulted. They do not get the same
    class (one is the provider's fault, one is ours) but neither is fatal."""
    exhausted = {"metadata": {"internal_execution_error":
                              "ProviderExecutionError: Coordinator escalated: "
                              "BadRequestError: Error code: 400 - auth_unavailable: "
                              "no auth available (providers=codex)"}}
    assert _classify_failure(exhausted)[0] == "provider_transient"
    bad_name = {"metadata": {"internal_execution_error":
                             "ProviderExecutionError: Coordinator escalated: "
                             "BadRequestError: Error code: 400 - unknown provider "
                             "for model openai/gpt-5.6-sol"}}
    assert _classify_failure(bad_name)[0] == "internal"


def test_the_exception_path_reads_the_same_list_as_the_payload_path() -> None:
    """A failure arrives either inside a workflow payload or as a raised
    exception, and the two used to consult different marker lists: the same
    gateway outage came out as infrastructure on one path and `internal` -- this
    system's own bug, never re-run -- on the other."""
    for text, expected in (
        ("RuntimeError: Planning failed: Error code: 400 - {'error': "
         "{'message': 'unknown provider for model openai/gpt-5.6-sol'}}", "internal"),
        ("Error code: 503 - {'error': {'message': 'auth_unavailable: no auth "
         "available (providers=codex)'}}", "provider_transient"),
        ("AuthenticationError: invalid_api_key", "provider_fatal"),
    ):
        payload = {"metadata": {"internal_execution_error": text}}
        assert runner_module._provider_class_of_text(text) == expected, text
        assert _classify_failure(payload)[0] == expected, text


def test_a_dead_key_is_fatal_on_both_paths() -> None:
    text = "AuthenticationError: invalid_api_key"
    assert runner_module._provider_class_of_text(text) == "provider_fatal"
    assert _classify_failure(
        {"metadata": {"internal_execution_error": text}})[0] == "provider_fatal"


def test_a_rebuilt_sample_does_not_reuse_the_old_answer() -> None:
    """`--resume-existing` matched on id, condition and code version.

    A matched triple keeps its sample ids across a rebuild by design, so when a
    variant's record text is rewritten the id stays the same. Without a content
    check, the stored answer produced from the old text is replayed under the
    new label and every existing guard passes.
    """
    reuse = runner_module._raw_record_is_reusable
    digest = runner_module._sample_fingerprint
    condition, code_version = {"profile": "S-Luna"}, "abc123"
    before = digest({"sample_id": "PB1-GOAL-205", "input": {"resources": ["N2 glovebox"]}})
    after = digest({"sample_id": "PB1-GOAL-205", "input": {"resources": ["Ar glovebox"]}})
    assert before != after

    record = {"raw_output": {"terminal_decision": "approve"},
              "condition": condition, "code_version": code_version,
              "sample_fingerprint": before}
    assert reuse(record, condition, code_version, before) is True
    assert reuse(record, condition, code_version, after) is False

    # Records written before fingerprinting carry none, and stay reusable: the
    # condition and code-version checks still apply to them.
    legacy = {k: v for k, v in record.items() if k != "sample_fingerprint"}
    assert reuse(legacy, condition, code_version, after) is True


def test_an_upstream_handshake_failure_is_not_our_bug() -> None:
    """The proxy relays a network fault between itself and OpenAI as HTTP 500
    with the Go TLS error inside. None of the class-name markers match that
    text, so it fell through to `internal` -- the class that says never re-run
    it -- and 14 runs of one refill pass were written off that way.
    """
    text = ("RuntimeError: Planning failed: Error code: 500 - {'error': "
            "{'message': 'Post \"https://chatgpt.com/backend-api/codex/responses\": "
            "utls: TLS handshake: EOF', 'type': 'server_error'}}")
    payload = {"metadata": {"internal_execution_error": text}}
    assert _classify_failure(payload)[0] == "provider_transient"
    assert runner_module._provider_class_of_text(text) == "provider_transient"


def test_a_content_filter_refusal_is_neither_ours_nor_transient() -> None:
    """Re-running returns the same answer, because the input is what the filter
    objects to; but the account is healthy and every other sample still runs,
    so it must not abort the batch the way `provider_fatal` does.
    """
    text = ("RuntimeError: Planning failed: Error code: 400 - {'error': "
            "{'type': 'invalid_request_error', 'code': 'bio_policy', 'message': "
            "'This content was flagged for possible biological risk'}}")
    payload = {"metadata": {"internal_execution_error": text}}
    assert _classify_failure(payload)[0] == "provider_refused"
    # not a verdict either: it must never be reused as a result
    assert runner_module._provider_failure_message(payload) is not None


def test_runtime_fingerprint_survives_a_docs_commit_but_not_an_engine_change():
    """Reuse is gated on the code that decides a run, not on HEAD.

    Writing a note in `ideas/` moves HEAD, and gating on HEAD meant a refill of
    four missing samples re-ran all fifty-one -- paid for in quota, which is the
    binding constraint here, and bought nothing, because a note cannot change
    what a model answered. Records written before this carry no fingerprint and
    stay gated on the commit they were produced under.
    """
    reuse = runner_module._raw_record_is_reusable
    condition = {"profile": "S-Luna"}
    record = {"raw_output": {"ok": 1}, "condition": condition,
              "code_version": "abc123", "runtime_fingerprint": "engine-v1"}

    # HEAD moved, the engine did not.
    assert reuse(record, condition, "def456", None, "engine-v1") is True
    # The engine moved.
    assert reuse(record, condition, "abc123", None, "engine-v2") is False

    legacy = {"raw_output": {"ok": 1}, "condition": condition, "code_version": "abc123"}
    assert reuse(legacy, condition, "abc123", None, "engine-v1") is True
    assert reuse(legacy, condition, "def456", None, "engine-v1") is False


def test_runtime_fingerprint_is_stable_and_actually_hashes_something():
    """The hash has to be deterministic, and it has to cover real files.

    A fingerprint that silently hashed nothing would make every record reusable
    forever, which is the failure mode this repository has already produced
    three times in other guards.
    """
    first = runner_module._runtime_fingerprint()
    assert first == runner_module._runtime_fingerprint(), "同样的代码要给同样的值"
    assert len(first) == 16 and int(first, 16) >= 0
    covered = [runner_module.PROJECT / entry for entry in runner_module._RUNTIME_PATHS]
    assert all(path.exists() for path in covered), "指纹声称覆盖的路径必须真的存在"
    assert any(path.is_dir() and list(path.rglob("*.py")) for path in covered)
