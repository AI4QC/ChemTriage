"""CLI tool for ChemConsensus Governance and Configuration Management."""

import argparse
import sys
from pathlib import Path
from rich.console import Console
from rich.table import Table

from chemconsensus.tools.governance import SchemaGuardian

console = Console()

def main():
    parser = argparse.ArgumentParser(description="ChemConsensus Governance CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # check-config
    subparsers.add_parser("check-config", help="Validate physics engine configuration files")

    # viz-config
    subparsers.add_parser("viz-config", help="Visualize core governance and routing parameters")

    args = parser.parse_args()

    # Determine config directory
    root = Path(__file__).resolve().parent.parent.parent
    config_dir = root / "data" / "physics"

    guardian = SchemaGuardian(config_dir)

    if args.command == "check-config":
        data, valid = guardian.load_and_validate()
        console.print(guardian.get_report())
        if not valid:
            sys.exit(1)

    elif args.command == "viz-config":
        data, valid = guardian.load_and_validate()
        if not valid:
            console.print("[red]Cannot visualize invalid configuration. Run 'check-config' for details.[/]")
            sys.exit(1)

        # Visualize Routing Parameters
        routing = data.get("routing_parameters", {})
        table = Table(title="🚦 Routing & Tier Parameters")
        table.add_column("Parameter", style="cyan")
        table.add_column("Value", style="green")

        for key, val in routing.items():
            table.add_row(key, str(val))
        
        console.print(table)

        # Visualize Environment Physics
        env = data.get("environment_physics", {})
        table = Table(title="🌍 Environment Physics")
        table.add_column("Parameter", style="cyan")
        table.add_column("Value", style="magenta")

        for key, val in env.items():
            table.add_row(key, str(val))
        
        console.print(table)

    else:
        parser.print_help()

if __name__ == "__main__":
    main()
