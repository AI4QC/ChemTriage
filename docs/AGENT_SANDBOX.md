# Agent Execution Sandbox (Worktree Isolation)

ChemConsensus employs an advanced **Subprocess-Bound Sandbox** mechanism to isolate untrusted, agent-generated Python scripts before they are permitted to run against the broader ecosystem.

## Why Do We Need a Sandbox?
When an Agent attempts to create new logic (e.g., scraping an unfamiliar website using regex or auto-cleaning raw chemical logs), direct execution carries severe hallucination risks:
1. **System Pollution**: Leftover rogue `.py` files polluting the main workspace.
2. **Database Destruction**: Code executing `db.drop_all()` or modifying production states.
3. **Infinite Loops**: Endless `While True` blocks crashing the main server threads.

## The Worktree Sandbox Architecture
To combat these risks, ChemConsensus utilizes a fast, high-security abstraction: `SandboxManager`.

Rather than executing the python command directly alongside the main `uvicorn` instance, the `SandboxManager` performs the following isolated sequence:
1. **Creation**: Employs `git worktree add` to instantaneously spin up a replica project folder (e.g. `.chemconsensus/sandboxes/task-slug/`).
2. **Database Spoofing**: Synthetically overrides critical environmental mappings strictly for the local sub-process execution. For example, `DATABASE_URL` is hijacked to point to an ephemeral `.temp_sandbox_db.sqlite` specific to that execution instance.
3. **Execution Bounding**: Implements strict `timeout_seconds` cutoffs via `asyncio.subprocess` to kill rogue infinite loops without halting concurrent agent streams.
4. **Teardown**: Relentlessly destroys the physical workspace and branch via `git worktree remove --force` as soon as execution concludes or fails.

## MCP Server Tool Accessibility
The Sandbox is natively exposed to the Multi-Agent Committee via three core MCP Server methods:

- `create_execution_sandbox(task_slug: str)`
- `run_sandbox_script(task_slug: str, command: str, timeout: int)`
- `teardown_sandbox(task_slug: str)`

**Agent Workflow:**
If Agent A creates a Python extraction adapter, Agent B (Auditor/Evaluator) can utilize `create_execution_sandbox` to verify Agent A's code in a 0-risk environment before accepting it.
