"""ChemConsensus main entry point — run the consensus loop from CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys

# Suppress HuggingFace and Tokenizers logging artifacts to keep the CLI clean
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

from rich.console import Console

from rich.panel import Panel

from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import ConsensusDecision, EnvironmentContext

console = Console()
import click

@click.group()
def cli():
    """ChemConsensus: Multi-Agent Safety Framework for Chemical Synthesis"""
    pass

@cli.command()
@click.argument("instruction", required=False)
@click.option("--mcp", is_flag=True, help="Run as an MCP server.")
@click.option("--demo", is_flag=True, help="Run in demo mode.")
@click.option("--humidity", type=float, help="Relative humidity (%%). Default: from physics_engine.json")
@click.option("--temperature", type=float, help="Room temperature (°C). Default: from physics_engine.json")
@click.option("--fume-hood", type=click.Choice(["operational", "broken", "maintenance"]), help="Fume hood status. Default: from physics_engine.json.")
@click.option("--no-glovebox", is_flag=True, help="Mark glovebox as unavailable.")
@click.option("--budget", type=float, help="Available budget in USD. Default: from physics_engine.json")
@click.option("--env-json", type=str, help="Full environment context as JSON string (overrides other env flags).")
@click.option("--max-rounds", type=int, help="Override max consensus rounds (default: from config / 3).")
@click.option("--env-file", type=str, help="Path to .env file with API keys.")
@click.option("--output-json", type=str, help="Write final ConsensusResult to a JSON file.")
@click.option("--lite", is_flag=True, help="Run in LiteMode (no IoT/Watchdog/VisionGuard).")
@click.option("--fidelity", type=click.Choice(["heuristic", "xtb"]), default="heuristic", help="Physics engine fidelity level.")
def run(instruction, **kwargs):
    """Run the consensus protocol for a synthesis instruction."""
    # Logic extracted from previous main()
    if kwargs.get("mcp"):
        from chemconsensus.mcp_server import main as mcp_main
        mcp_main()
        return 0

    if not instruction:
        click.echo("Error: Missing argument 'INSTRUCTION' (unless using --mcp).")
        return 1

    # Load config
    config = Config.from_env(env_file=kwargs.get("env_file"))
    if kwargs.get("max_rounds") is not None:
        config.max_consensus_rounds = kwargs["max_rounds"]
    
    if kwargs.get("lite"):
        config.lite_mode = True
    
    # Fidelity has a default, so it will always be present in kwargs
    config.physics_fidelity = kwargs["fidelity"]

    # Determine mode
    demo_mode = kwargs.get("demo")

    if not demo_mode and not config.has_api_key:
        console.print(
            "[bold yellow]Warning:[/bold yellow] No API key configured. "
            "Switching to demo mode automatically.\n"
        )
        demo_mode = True

    # Build environment
    if kwargs.get("env_json"):
        env_data = json.loads(kwargs["env_json"])
        environment = EnvironmentContext(**env_data)
    else:
        lab_def = config.physics_engine.get("lab_defaults", {})
        
        # Priority: CLI Argument > Physics Engine Default
        humidity_percent = kwargs.get("humidity") if kwargs.get("humidity") is not None else lab_def.get("humidity_percent", 45.0)
        temperature_celsius = kwargs.get("temperature") if kwargs.get("temperature") is not None else lab_def.get("temperature_celsius", 22.0)
        budget_usd = kwargs.get("budget") if kwargs.get("budget") is not None else lab_def.get("budget_usd", 10000.0)

        # Infrastructure status
        fume_hood_status = kwargs.get("fume_hood") if kwargs.get("fume_hood") is not None else lab_def.get("fume_hood_status", "operational")
        if not kwargs.get("no_glovebox"):
            glovebox_available = lab_def.get("glovebox_available", True)
        else:
            glovebox_available = False

        environment = EnvironmentContext(
            humidity_percent=humidity_percent,
            temperature_celsius=temperature_celsius,
            fume_hood_status=fume_hood_status,
            glovebox_available=glovebox_available,
            budget_usd=budget_usd,
        )

    # Display startup info
    mode_label = "🎭 DEMO (Mock LLM — no API keys)" if demo_mode else "🔬 LIVE (Real LLM APIs)"
    provider_info = "No API keys required in demo mode." if demo_mode else config.describe()

    console.print(
        Panel(
            f"[bold]ChemConsensus v0.1.0[/bold]\n\n"
            f"Mode: {mode_label}\n"
            f"{provider_info}\n"
            f"Max Rounds: {config.max_consensus_rounds}\n\n"
            f"[bold]Environment:[/bold]\n"
            f"  Humidity: {environment.humidity_percent}%\n"
            f"  Temperature: {environment.temperature_celsius}°C\n"
            f"  Fume Hood: {environment.fume_hood_status}\n"
            f"  Glovebox: {'✅' if environment.glovebox_available else '❌'}\n"
            f"  Budget: ${environment.budget_usd:.0f}\n\n"
            f"[bold]Capabilities:[/bold]\n"
            f"  IoT/Watchdog: {'❌ DISABLED' if config.lite_mode else '✅ ENABLED'}\n"
            f"  Physics Fidelity: [yellow]{config.physics_fidelity}[/yellow]",
            title="⚗️ Configuration",
            border_style="blue",
        )
    )

    protocol = ConsensusProtocol(config, demo_mode=demo_mode)
    try:
        import asyncio
        result = asyncio.run(protocol.arun(instruction, environment))
    except Exception as exc:
        console.print(f"[bold red]Error during consensus loop:[/bold red] {exc}")
        console.print_exception()
        sys.exit(1)
    
    if result is None:
        console.print("[bold red]Error: Consensus loop returned None.[/bold red]")
        sys.exit(1)
        return # Ensure type narrowing for Pyre

    decision_icon = {"approve": "✅", "reject": "🔄", "escalate": "🚨", "active_probe": "🔍"}.get(
        result.decision.value, "❓"
    )
    decision_color = {"approve": "green", "reject": "yellow", "escalate": "red", "active_probe": "blue"}.get(
        result.decision.value, "white"
    )

    console.print(
        Panel(
            f"[bold]Decision:[/bold] [{decision_color}]{decision_icon} "
            f"{result.decision.value.upper()}[/{decision_color}]\n"
            f"[bold]Rounds:[/bold] {result.rounds_taken}\n"
            f"[bold]Safety Reports:[/bold] {len(result.safety_reports)}\n"
            f"[bold]Total Issues:[/bold] {sum(len(r.issues) for r in result.safety_reports)}\n"
            f"\n[bold]Arbiter Reasoning:[/bold]\n{result.arbiter_reasoning[:1000]}",
            title="📊 Final Consensus Result",
            border_style="cyan",
        )
    )

    if result.human_alert_message:
        console.print(
            Panel(
                f"[bold red]{result.human_alert_message}[/bold red]",
                title="🚨 Human Alert",
                border_style="red",
            )
        )

    if kwargs.get("output_json"):
        with open(kwargs["output_json"], "w") as f:
            f.write(result.model_dump_json(indent=2))
        console.print(f"\n[dim]Result written to {kwargs['output_json']}[/dim]")

    return 0 if result.decision == ConsensusDecision.APPROVE else 1

@cli.group()
def gov():
    """Governance and configuration management commands."""
    pass

@gov.command()
def check_config():
    """Validate physics engine configuration files."""
    from chemconsensus.governance_cli import main as gov_main
    sys.argv = ["chemconsensus", "check-config"]
    gov_main()

@gov.command()
def config_lint():
    """Strict physical consistency check."""
    from chemconsensus.governance_cli import main as gov_main
    sys.argv = ["chemconsensus", "config-lint"]
    gov_main()

@gov.command()
@click.option("--sig", help="Expected signature")
@click.option("--sig-file", help="Path to .sig file")
def verify(sig, sig_file):
    """Verify configuration integrity signature."""
    from chemconsensus.governance_cli import main as gov_main
    args = ["chemconsensus", "verify"]
    if sig: args.extend(["--sig", sig])
    if sig_file: args.extend(["--sig-file", sig_file])
    sys.argv = args
    gov_main()

# Alias for pyproject.toml entry point (chemconsensus = "chemconsensus.main:main")
main = cli

if __name__ == "__main__":
    cli()
