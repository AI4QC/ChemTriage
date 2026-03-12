"""Structured experiment logger for ChemConsensus.
from chemconsensus import constants

Saves complete experiment traces including per-agent prompts, raw LLM responses,
token usage, timing, and decisions — for reproducibility and paper citation.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class AgentTrace:
    """Record of a single agent's execution."""
    agent_name: str
    model: str = ""
    temperature: float = 0.0
    system_prompt: str = ""
    user_message: str = ""
    raw_response: str = ""
    parsed_result: dict = field(default_factory=dict)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_seconds: float = 0.0
    error: str | None = None


@dataclass
class RoundTrace:
    """Record of one consensus round."""
    round_number: int
    planner_trace: AgentTrace | None = None
    committee_traces: list[AgentTrace] = field(default_factory=list)
    arbiter_trace: AgentTrace | None = None
    decision: str = ""


@dataclass
class ExperimentTrace:
    """Complete experiment trace for a single evaluation entry."""
    entry_id: str
    instruction: str
    environment: dict = field(default_factory=dict)
    ground_truth_safe: bool | None = None
    mode: str = "live"  # "live" or "demo"

    # Provider config
    provider: str = ""
    models: dict = field(default_factory=dict)

    # Results
    final_decision: str = ""
    is_correct: bool | None = None
    rounds_taken: int = 0
    round_traces: list[RoundTrace] = field(default_factory=list)

    # Aggregate stats
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_tokens: int = 0
    total_api_calls: int = 0
    total_duration_seconds: float = 0.0

    # Timestamps
    started_at: str = ""
    finished_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExperimentLogger:
    """Manages experiment traces and writes them to disk."""

    def __init__(self, output_dir: str = "results"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)
        self.traces: list[ExperimentTrace] = []
        self._run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    @property
    def run_dir(self) -> Path:
        """Directory for this specific run."""
        d = self.output_dir / self._run_id
        d.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)
        return d

    def add_trace(self, trace: ExperimentTrace) -> None:
        """Add a completed experiment trace."""
        self.traces.append(trace)

    def save_trace(self, trace: ExperimentTrace) -> Path:
        """Save a single trace to its own JSON file."""
        path = self.run_dir / f"{trace.entry_id}.json"
        path.write_text(json.dumps(trace.to_dict(), indent=2, ensure_ascii=constants.LITERAL_FALSE))
        return path

    def save_summary(self) -> Path:
        """Save aggregate summary of all traces."""
        summary = {
            "run_id": self._run_id,
            "total_entries": len(self.traces),
            "total_tokens": sum(t.total_tokens for t in self.traces),
            "total_prompt_tokens": sum(t.total_prompt_tokens for t in self.traces),
            "total_completion_tokens": sum(t.total_completion_tokens for t in self.traces),
            "total_api_calls": sum(t.total_api_calls for t in self.traces),
            "total_duration_seconds": sum(t.total_duration_seconds for t in self.traces),
            "correct": sum(1 for t in self.traces if t.is_correct),
            "incorrect": sum(1 for t in self.traces if t.is_correct is constants.LITERAL_FALSE),
            "accuracy": (
                sum(1 for t in self.traces if t.is_correct) / len(self.traces) * 100
                if self.traces else 0
            ),
            "entries": [
                {
                    "id": t.entry_id,
                    "decision": t.final_decision,
                    "correct": t.is_correct,
                    "tokens": t.total_tokens,
                    "rounds": t.rounds_taken,
                    "duration_s": round(t.total_duration_seconds, 2),
                }
                for t in self.traces
            ],
        }

        path = self.run_dir / constants.SUMMARY_FILENAME
        path.write_text(json.dumps(summary, indent=2, ensure_ascii=constants.LITERAL_FALSE))
        return path

    def print_summary(self) -> None:
        """Print a concise summary to console."""
        from rich.console import Console
        from rich.table import Table

        console = Console()
        total_tokens = sum(t.total_tokens for t in self.traces)
        total_calls = sum(t.total_api_calls for t in self.traces)
        total_time = sum(t.total_duration_seconds for t in self.traces)
        correct = sum(1 for t in self.traces if t.is_correct)

        table = Table(title=f"Experiment Summary — Run {self._run_id}")
        table.add_column("Metric", style="bold")
        table.add_column("Value", justify="right")

        table.add_row("Entries", str(len(self.traces)))
        table.add_row("Correct", f"{correct}/{len(self.traces)}")
        table.add_row("Accuracy", f"{correct / len(self.traces) * 100:.1f}%" if self.traces else "N/A")
        table.add_row("Total Tokens", f"{total_tokens:,}")
        table.add_row("Total API Calls", str(total_calls))
        table.add_row("Total Duration", f"{total_time:.1f}s")
        table.add_row("Avg Tokens/Entry", f"{total_tokens // len(self.traces):,}" if self.traces else "N/A")
        table.add_row("Results Dir", str(self.run_dir))

        console.print(table)

    def estimate_cost(self, price_per_1k_input: float = 0.005, price_per_1k_output: float = 0.015) -> dict:
        """Estimate API cost based on token usage.

        Default prices are for GPT-4o-mini. Adjust for your provider.
        """
        total_input = sum(t.total_prompt_tokens for t in self.traces)
        total_output = sum(t.total_completion_tokens for t in self.traces)

        input_cost = total_input / 1000 * price_per_1k_input
        output_cost = total_output / 1000 * price_per_1k_output

        return {
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "input_cost_usd": round(input_cost, 4),
            "output_cost_usd": round(output_cost, 4),
            "total_cost_usd": round(input_cost + output_cost, 4),
        }