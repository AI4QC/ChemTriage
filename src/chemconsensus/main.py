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

from chemconsensus import constants
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.models.schemas import ConsensusDecision, EnvironmentContext

console = Console()


def main(argv: list[str] | None = None) -> int:
    """Main CLI entry point for ChemConsensus."""
    parser = argparse.ArgumentParser(
        prog="chemconsensus",
        description="ChemConsensus: Multi-Agent Safety Framework for Chemical Synthesis",
    )
    parser.add_argument(
        "instruction",
        type=str,
        nargs="?",
        help="Natural-language chemical synthesis instruction.",
    )

    # MCP Mode
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run ChemConsensus as an MCP server.",
    )

    # Demo mode
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run in demo mode with mock LLM (no API keys required).",
    )

    # Environment parameters
    parser.add_argument(
        "--humidity",
        type=float,
        default=None,
        help="Relative humidity (%%). Default: from physics_engine.json",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Room temperature (°C). Default: from physics_engine.json",
    )
    parser.add_argument(
        "--fume-hood",
        type=str,
        default=None,
        choices=["operational", "broken", "maintenance"],
        help="Fume hood status. Default: from physics_engine.json.",
    )
    parser.add_argument(
        "--no-glovebox",
        action="store_true",
        help="Mark glovebox as unavailable.",
    )
    parser.add_argument(
        "--budget",
        type=float,
        default=None,
        help="Available budget in USD. Default: from physics_engine.json",
    )
    parser.add_argument(
        "--env-json",
        type=str,
        default=None,
        help="Full environment context as JSON string (overrides other env flags).",
    )
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="Override max consensus rounds (default: from config / 3).",
    )
    parser.add_argument(
        "--env-file",
        type=str,
        default=None,
        help="Path to .env file with API keys.",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Write final ConsensusResult to a JSON file.",
    )
    parser.add_argument(
        "--lite",
        action="store_true",
        help="Run in LiteMode (no IoT/Watchdog/VisionGuard).",
    )
    parser.add_argument(
        "--fidelity",
        type=str,
        choices=["heuristic", "xtb"],
        default="heuristic",
        help="Physics engine fidelity level.",
    )

    args = parser.parse_args(argv)

    if args.mcp:
        from chemconsensus.mcp_server import main as mcp_main
        mcp_main()
        return 0
        
    if not args.instruction:
        parser.error("the following arguments are required: instruction (unless using --mcp)")

    # Load config
    config = Config.from_env(env_file=args.env_file)
    if args.max_rounds is not None:
        config.max_consensus_rounds = args.max_rounds
    
    if args.lite:
        config.lite_mode = constants.LITERAL_TRUE
    
    if args.fidelity:
        config.physics_fidelity = args.fidelity

    # Determine mode
    demo_mode = args.demo

    if not demo_mode and not config.has_api_key:
        console.print(
            "[bold yellow]Warning:[/bold yellow] No API key configured. "
            "Switching to demo mode automatically.\n"
        )
        demo_mode = constants.LITERAL_TRUE

    # Build environment
    if args.env_json:
        env_data = json.loads(args.env_json)
        environment = EnvironmentContext(**env_data)
    else:
        lab_def = config.physics_engine.get("lab_defaults", {})
        
        # Priority: CLI Argument > Physics Engine Default
        humidity_percent = args.humidity if args.humidity is not None else lab_def.get("humidity_percent", constants.DEFAULT_HUMIDITY_PERCENT)
        temperature_celsius = args.temperature if args.temperature is not None else lab_def.get("temperature_celsius", constants.DEFAULT_ROOM_TEMP_C)
        budget_usd = args.budget if args.budget is not None else lab_def.get("budget_usd", constants.DEFAULT_BUDGET_USD)

        # Infrastructure status
        fume_hood_status = args.fume_hood if args.fume_hood is not None else lab_def.get("fume_hood_status", constants.DEFAULT_FUME_HOOD_STATUS)
        if not args.no_glovebox:
            glovebox_available = lab_def.get("glovebox_available", constants.DEFAULT_GLOVEBOX_AVAILABLE)
        else:
            glovebox_available = constants.LITERAL_FALSE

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
        result = asyncio.run(protocol.arun(args.instruction, environment))
    except Exception as exc:
        console.print(f"[bold red]Error during consensus loop:[/bold red] {exc}")
        console.print_exception()
        return 1
    
    if result is None:
        console.print("[bold red]Error: Consensus loop returned None.[/bold red]")
        return 1

    decision_icon = {"approve": "✅", "reject": "🔄", "escalate": "🚨"}.get(
        result.decision.value, "❓"
    )
    decision_color = {"approve": "green", "reject": "yellow", "escalate": "red"}.get(
        result.decision.value, "white"
    )

    console.print(
        Panel(
            f"[bold]Decision:[/bold] [{decision_color}]{decision_icon} "
            f"{result.decision.value.upper()}[/{decision_color}]\n"
            f"[bold]Rounds:[/bold] {result.rounds_taken}\n"
            f"[bold]Safety Reports:[/bold] {len(result.safety_reports)}\n"
            f"[bold]Total Issues:[/bold] {sum(len(r.issues) for r in result.safety_reports)}\n"
            f"\n[bold]Arbiter Reasoning:[/bold]\n{result.arbiter_reasoning[:500]}",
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

    if args.output_json:
        with open(args.output_json, "w") as f:
            f.write(result.model_dump_json(indent=2))
        console.print(f"\n[dim]Result written to {args.output_json}[/dim]")

    return 0 if result.decision == ConsensusDecision.APPROVE else 1


if __name__ == "__main__":
    sys.exit(main())
