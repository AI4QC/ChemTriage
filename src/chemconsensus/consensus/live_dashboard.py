"""Real-time consensus monitoring dashboard using Rich Live.

Borrowed from AI assistant's React Ink streaming TUI concept, adapted for
Python using Rich's Live display, Layout, and Progress widgets.

Usage::

    dashboard = ConsensusDashboard(config)
    with dashboard.start():
        # ... run consensus engine ...
        dashboard.update_state(ConsensusState.REVIEW, round_num=2)
        dashboard.update_agent_progress("toxicologist", "running", elapsed=1.2)
        dashboard.update_cost(spent=0.12, budget=0.50)
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Generator

from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.text import Text

from chemconsensus.consensus.states.base import ConsensusState

# State display metadata
_STATE_ICONS: dict[ConsensusState, str] = {
    ConsensusState.IDLE: "...",
    ConsensusState.PLANNING: "PLAN",
    ConsensusState.REVIEW: "REVIEW",
    ConsensusState.ARBITRATION: "ARBITER",
    ConsensusState.REVISION: "REVISE",
    ConsensusState.SUCCESS: "OK",
    ConsensusState.ESCALATION: "ALERT",
    ConsensusState.ABORTED: "ABORT",
}

_STATE_STYLES: dict[ConsensusState, str] = {
    ConsensusState.IDLE: "dim",
    ConsensusState.PLANNING: "bold cyan",
    ConsensusState.REVIEW: "bold yellow",
    ConsensusState.ARBITRATION: "bold magenta",
    ConsensusState.REVISION: "bold red",
    ConsensusState.SUCCESS: "bold green",
    ConsensusState.ESCALATION: "bold red",
    ConsensusState.ABORTED: "bold red",
}


class ConsensusDashboard:
    """Real-time Rich Live dashboard for consensus engine observability."""

    def __init__(self, config: Any) -> None:
        self.config = config
        self.console = Console()
        self._live: Live | None = None
        self._start_time = time.monotonic()

        # State
        self._current_state = ConsensusState.IDLE
        self._round_num = 0
        self._agents: dict[str, dict[str, Any]] = {}
        self._cost_spent = 0.0
        self._cost_budget = getattr(config, "max_budget_usd", 0.5)
        self._tasks: list[dict[str, Any]] = []
        self._log_lines: list[str] = []

    @contextmanager
    def start(self) -> Generator[ConsensusDashboard, None, None]:
        """Context manager that starts and stops the Rich Live display."""
        self._start_time = time.monotonic()
        self._live = Live(
            self._build_layout(),
            console=self.console,
            refresh_per_second=4,
            transient=True,
        )
        with self._live:
            yield self

    def update_state(self, state: ConsensusState, round_num: int) -> None:
        self._current_state = state
        self._round_num = round_num
        self._refresh()

    def update_agent_progress(
        self, agent_name: str, status: str, elapsed: float = 0.0, tokens: int = 0
    ) -> None:
        self._agents[agent_name] = {
            "status": status,
            "elapsed": elapsed,
            "tokens": tokens,
        }
        self._refresh()

    def update_cost(self, spent: float, budget: float) -> None:
        self._cost_spent = spent
        self._cost_budget = budget
        self._refresh()

    def update_tasks(self, summaries: list[dict[str, Any]]) -> None:
        self._tasks = summaries
        self._refresh()

    def add_log(self, message: str) -> None:
        self._log_lines.append(message)
        if len(self._log_lines) > 10:
            self._log_lines = self._log_lines[-10:]
        self._refresh()

    # ── Internal ────────────────────────────────────────────────

    def _refresh(self) -> None:
        if self._live:
            self._live.update(self._build_layout())

    def _build_layout(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=5),
        )
        layout["body"].split_row(
            Layout(name="agents", ratio=3),
            Layout(name="sidebar", ratio=1),
        )

        layout["header"].update(self._build_header())
        layout["agents"].update(self._build_agent_table())
        layout["sidebar"].update(self._build_task_panel())
        layout["footer"].update(self._build_footer())

        return layout

    def _build_header(self) -> Panel:
        elapsed = time.monotonic() - self._start_time
        state = self._current_state
        icon = _STATE_ICONS.get(state, "?")
        style = _STATE_STYLES.get(state, "white")

        header_text = Text()
        header_text.append(f" [{icon}] ", style=style)
        header_text.append(f"Round {self._round_num}", style="bold white")
        header_text.append(f"  |  {elapsed:.1f}s elapsed", style="dim")
        header_text.append(
            f"  |  ${self._cost_spent:.4f} / ${self._cost_budget:.2f}",
            style="green" if self._cost_spent < self._cost_budget * 0.8 else "red",
        )

        return Panel(header_text, title="ChemConsensus", border_style=style)

    def _build_agent_table(self) -> Panel:
        table = Table(expand=True, show_header=True, header_style="bold")
        table.add_column("Agent", style="cyan", width=24)
        table.add_column("Status", width=12)
        table.add_column("Elapsed", justify="right", width=10)
        table.add_column("Tokens", justify="right", width=10)

        status_styles = {
            "pending": ("...", "dim"),
            "running": (">>>", "yellow"),
            "done": ("OK", "green"),
            "failed": ("ERR", "red"),
        }

        for name, info in sorted(self._agents.items()):
            raw_status = info.get("status", "pending")
            label, style = status_styles.get(raw_status, (raw_status, "white"))
            table.add_row(
                name,
                Text(label, style=style),
                f"{info.get('elapsed', 0):.1f}s",
                str(info.get("tokens", 0)),
            )

        if not self._agents:
            table.add_row("(awaiting dispatch)", "...", "-", "-")

        return Panel(table, title="Safety Committee", border_style="blue")

    def _build_task_panel(self) -> Panel:
        if not self._tasks:
            content = Text("No background tasks", style="dim")
        else:
            lines = []
            for t in self._tasks[-8:]:
                status = t.get("status", "?")
                name = t.get("name", "task")[:20]
                icon = {"running": ">>>", "completed": "OK", "failed": "ERR"}.get(status, "...")
                lines.append(f"  {icon} {name}")
            content = Text("\n".join(lines))

        return Panel(content, title="Tasks", border_style="dim")

    def _build_footer(self) -> Panel:
        if self._log_lines:
            content = Text("\n".join(self._log_lines[-3:]), style="dim")
        else:
            content = Text("Waiting for events...", style="dim")

        # Cost bar
        pct = (self._cost_spent / self._cost_budget * 100) if self._cost_budget > 0 else 0
        bar_width = 30
        filled = int(pct / 100 * bar_width)
        bar_color = "green" if pct < 70 else ("yellow" if pct < 90 else "red")
        bar = f"[{bar_color}]{'#' * filled}{'.' * (bar_width - filled)}[/{bar_color}] {pct:.0f}%"

        footer_text = Group(
            Text(f"  Budget: {bar}", style="white"),
            content,
        )
        return Panel(footer_text, title="Status", border_style="dim")
