"""Display helpers for ConsensusProtocol — Rich console UI output."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.console import Console
from rich.table import Table

if TYPE_CHECKING:
    from chemconsensus.models.schemas import (
        ConsensusDecision,
        SafetyReport,
        SynthesisPlan,
    )

console = Console()


def display_plan_summary(plan: SynthesisPlan) -> None:
    """Render a synthesis plan as a Rich table."""
    title_str = plan.title if plan.title != "Unknown" else "Chemical Synthesis Plan"
    table = Table(title=f"📋 {title_str}", show_lines=True)
    table.add_column("Step", style="bold cyan", width=10)
    table.add_column("Description", style="white")
    table.add_column("Reagents", style="green")
    table.add_column("Equipment", style="yellow")

    for step in plan.steps:
        reagents = ", ".join(r.name for r in step.reagents)
        equipment = ", ".join(step.equipment)
        table.add_row(
            str(step.step_number),
            step.description[:200],
            reagents[:100],
            equipment[:100],
        )
    console.print(table)


def display_safety_summary(report: SafetyReport) -> None:
    """Render a safety report summary to the console."""
    risk_colors = {
        "low": "green",
        "medium": "yellow",
        "high": "red",
        "critical": "bold red",
    }
    color = risk_colors.get(
        report.overall_risk.value
        if hasattr(report.overall_risk, "value")
        else str(report.overall_risk).lower(),
        "white",
    )
    console.print(
        f"\n  Overall Risk: [{color}]"
        f"{(report.overall_risk.value if hasattr(report.overall_risk, 'value') else str(report.overall_risk)).upper()}"
        f"[/{color}]"
    )
    console.print(f"  Safe: {'✅' if report.is_safe else '❌'}")
    console.print(f"  Summary: {report.summary[:500]}")
    if report.issues:
        console.print(f"  Issues ({len(report.issues)}):")
        for issue in report.issues:
            risk_val = (
                issue.risk_level.value
                if hasattr(issue.risk_level, "value")
                else str(issue.risk_level).lower()
            )
            ic = risk_colors.get(risk_val, "white")
            console.print(
                f"    [{ic}]• [{risk_val.upper()}] "
                f"{issue.description[:1000]}[/{ic}]"
            )


def display_decision(decision: ConsensusDecision, reasoning: str) -> None:
    """Render an arbiter decision to the console."""
    icons = {"approve": "✅", "reject": "🔄", "escalate": "🚨"}
    icon = icons.get(
        decision.value if hasattr(decision, "value") else str(decision).lower(), "❓"
    )
    console.print(
        f"\n  {icon} Decision: [bold]"
        f"{(decision.value if hasattr(decision, 'value') else str(decision)).upper()}"
        f"[/bold]"
    )
    console.print(f"  Reasoning: {reasoning[:1000]}")
