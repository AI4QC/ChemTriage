# Three-State Platform release validation — 2026-09-08

Scope: software wiring and visible UI behavior only. This record does not
validate chemical judgments or claim laboratory safety.

## Code under test

- Isolated worker commit: `7c6f527`
- Streamlit UI commit: `e5a97b9`
- Runnable documentation commit: `0221fb7`
- App: `apps/triage/app.py`
- Session/child-process boundary: `apps/triage/platform.py`
- Isolated worker: `scripts/run_triage_platform_sample.py`
- Tests: `tests/test_triage_platform.py`

The app lives outside `src/chemtriage`. The formal H3 runtime fingerprint
currently covers that entire package, so keeping an unrelated UI outside the
package prevents the interface from changing the frozen execution identity.

## Automated checks

- 9/9 platform tests passed after relocation.
- Tests cover closed three-state input construction, invalid evidence states,
  token transport, token-free output, raw-plan/raw-response exclusion,
  single-model routing, committee routing and role overrides, H3 result
  formatting, committee Checker cost bounds, dynamic-profile cleanup, and a
  local HTTP round trip through the parent process, child worker, existing H3
  runner, OpenAI-compatible adapter, normalizer, and public result.
- The frozen dataset-lock verifier passed after both the platform backend and
  UI were added, confirming that the interface did not change the formal H3
  runtime fingerprint.
- The Make target resolves to
  `uv run --extra ui --extra llm streamlit run apps/triage/app.py`.

## Browser check

The current Streamlit page was opened locally with Playwright. The visible flow
used the H3 path, separate Terra and Sol model fields, a user-supplied goal,
success criterion, immutable constraint, and hazard. The request traveled
through the parent process and isolated child worker to a temporary fixed
OpenAI-compatible server on `127.0.0.1`.

No internet model or real credential was used. The matching fixed response
produced:

- `ESCALATE`;
- one unresolved success criterion and one established constraint;
- one successful model call;
- 10 input and 10 output tokens;
- `$0.0001` in the UI from an exact frozen-price value of `$0.00014`;
- `complete_frozen_official_price_card`;
- a credential-free JSON download control.

An earlier deliberately inconsistent fixed response cited resource and source
IDs absent from the submitted packet. The worker returned a structured internal
failure rather than accepting invented evidence. The fixed response was then
made consistent with the submitted packet and the visible flow succeeded.

## Credential and artifact checks

- The parent removes inherited provider-key variables, then passes the entered
  token only in the isolated child environment.
- The local placeholder token was absent from child argv, request JSON, public
  result, and download payload.
- The token field was cleared before the final screenshot.
- The worker used an automatically deleted temporary directory for the
  one-sample runtime, raw record, and prediction.
- Raw model responses, full logs, and generated executable plans were excluded
  from the public result.
- The browser, Streamlit server, and fixed-response server were stopped after
  validation; ports 18517 and 18666 had no remaining listener.
- The screenshot and Playwright logs were moved to
  `/tmp/chemtriage-platform-release-validation-20260908` and are not part of
  this platform commit.

## Remaining boundaries

- The browser check used a fixed local provider response. It demonstrates
  interface wiring, not a new model or chemistry result.
- There is no login system, shared database, public configuration registry,
  contribution marketplace, usability study, or multi-user deployment test.
- The platform is an interactive and extensible test interface. It is not a
  community platform, laboratory execution controller, or safety-certification
  system.
