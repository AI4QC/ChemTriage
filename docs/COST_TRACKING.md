# ChemConsensus Cost Tracking & Budget Wall

ChemConsensus implements an enterprise-grade cost-control mechanism known as the **Budget Wall**. This system protects laboratory environments from incurring runaway API costs due to high-concurrency node voting, infinite agent loops, or LLM hallucination during mass PubChem parsing.

## Overview

The Budget Wall achieves cost-control by carefully measuring token usages via our `LiteLLM` AI gateway integration. It guarantees high-fidelity, cross-model tracking, complete with prompt caching analytics.

### Features
- **Global Constraints**: Set an overarching budget for single sessions.
- **Granular Token Breakdowns**: Monitors Input, Output, Cache Reads, and Cache Creations respectively.
- **Session Persistence**: Costs are saved to a local JSON file (`.chemconsensus_costs.json`) so restarts of the Python scripts do not reset your bill counters mid-exploration.
- **Helper Isolation**: Automatically tags and segments metrics for routing models (`claude-haiku`, `Qwen`) vs consensus-generation models (`gpt-4-turbo`, `claude-sonnet-3.5`).

## Configuration Details

You can configure the system through your `.env` file or environment variables to tune the tracker to your laboratory's scale:

| Variable | Default | Description |
|---|---|---|
| `MAX_BUDGET_USD` | `0.5` | The total dollar amount limit (USD) before a `BudgetExceededError` halts execution. |
| `COST_TRACKING_ENABLED` | `true` | Boolean flag to enable or disable telemetry and the Budget Wall entirely. |
| `COST_TRACKING_FILE` | `.chemconsensus_costs.json` | Relative path storing the active session costs to survive crashes. |

**Example `.env` config:**
```env
MAX_BUDGET_USD=5.0
COST_TRACKING_ENABLED=true
COST_TRACKING_FILE="/tmp/chemconsensus_audit_cost.json"
```

## How It Works

1. During system boot, `CostTracker` reads any historical costs from the tracking file.
2. Every LLM response routed through the LiteLLM gateway intercepts the native `usage` statistics.
3. Those metrics are pushed to the telemetry system to calculate true monetary cost instantly.
4. If `total_cost_usd` exceeds `MAX_BUDGET_USD`, a `BudgetExceededError` is deliberately thrown, triggering a safe pipeline halt.

### Reading the CLI Output
When your job finishes (or errors), you will see formatted telemetry:
```text
Total cost:            $0.0150
Usage by model:
  claude-haiku-20251001 (Advisor)  10,000 input, 250 output, 1,000 cache read, 0 cache write ($0.0050)
  gpt-4-turbo                      20,000 input, 500 output, 0 cache read, 0 cache write ($0.0100)
```

## Troubleshooting & Resetting Budgets

### Recovering from `BudgetExceededError`
If your script logs `BudgetExceededError: Budget Wall hit! Total cost (...) exceeds maximum allowed budget (...)`:
1. **Audit your operations**: Ensure the script has not stuck in a cycle. Review the generated CLI formatted cost block.
2. **Increase the Budget**: If the consumption is expected (eg., large target database run), increase the `MAX_BUDGET_USD` parameter inside your configuration payload to allow processing to continue.
3. **Reset the Budget**: If you wish to deliberately clear out accumulated historical cost logic for a fresh crawl session, simply delete the tracking file (by default: `.chemconsensus_costs.json`) via terminal:
   ```bash
   rm .chemconsensus_costs.json
   ```
   Or utilize the exposed Python utility:
   ```python
   from chemconsensus.telemetry.cost_tracker import reset_global_tracker
   reset_global_tracker()
   ```
