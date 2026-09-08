# ChemTriage Three-State Test Platform

The platform is a separate Streamlit entry point for comparing three review paths on one closed evidence packet:

- a single model;
- a configurable expert committee;
- the H3 evidence-preserving router.

It does not replace or modify the frozen benchmark runners or their recorded results.

## Run locally

Start the app with the UI and LLM extras from the repository root:

```bash
uv run --extra ui --extra llm streamlit run apps/triage/app.py
```

The page opens at Streamlit's displayed local URL, normally `http://localhost:8501`.

The implementation and browser-level MVP checks are recorded in [Three-State Platform MVP validation](TRIAGE_PLATFORM_VALIDATION_20260907.md).

## What the first version supports

- session-only API token entry;
- provider and base-URL selection;
- model selection for the single-model path;
- separate screen and verifier models for H3;
- a default committee model plus per-role overrides and a concurrency setting;
- experiment goal, success criteria, immutable constraints, task scope, known hazards, local resources, and published-method claims;
- approve, escalate, or reject output;
- H3's per-obligation evidence ledger, or the structured issues returned by the other paths;
- successful calls, token use, elapsed time, frozen official-price cost status, and failure metadata;
- JSON export of configuration and result.

## Credential and data handling

The token is held by the current Streamlit session and passed to one isolated child process through its environment. It is not placed in the child command line or request JSON. The child uses a temporary directory for the one-sample runtime and raw artifacts; that directory is deleted when the process exits. The downloadable result excludes the token, raw model response, full execution logs, and generated executable plan.

The worker removes inherited provider-key environment variables before setting the session token. It does not use OpenRouter automatically. An OpenAI-compatible base URL is whatever the user explicitly enters; the default is the local CLIProxyAPI address used by this project.

## Cost interpretation

The displayed dollar value uses the protocol-frozen official rates only for the known Sol, Terra, and Luna model IDs. A custom model without a frozen rate is reported as `unavailable_unpriced_model`, not zero cost.

The committee creates an ephemeral Inconsistency Checker that is absent from the runner's ordinary usage snapshot. The platform recovers completed Checker calls from the in-memory log. When the response includes explicit token counts, they are added to calls, tokens, and cost. When a native-adapter response confirms completion but does not expose token counts, the platform reports the dollar value as `lower_bound_checker_tokens_unavailable`.

## Boundaries

- This is a research and comparison interface, not a safety certification system.
- It does not authorize or execute laboratory work and has no IoT execution control.
- External evidence retrieval is disabled. A missing decision-critical fact must remain unknown.
- Custom model or committee configurations are interactive platform runs, not part of the frozen H3 held-out experiment.
- There is no account system, shared database, or public contribution marketplace in this version.
- Call it an interactive and extensible test platform. Do not call it a community platform until a real contribution and reproduction path exists.
