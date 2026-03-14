"""CLI tool for ChemConsensus Governance and Configuration Management."""

import argparse
import sys
from pathlib import Path
from rich.console import Console
from rich.table import Table

from chemconsensus.tools.governance import SchemaGuardian
from chemconsensus.tools.gov_validator import GovernanceValidator

console = Console()

def main():
    parser = argparse.ArgumentParser(description="ChemConsensus Governance CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # check-config
    subparsers.add_parser("check-config", help="Validate physics engine configuration files")

    # viz-config
    subparsers.add_parser("viz-config", help="Visualize core governance and routing parameters")

    # config-lint
    subparsers.add_parser("config-lint", help="Strict physical consistency check for configurations")

    # verify
    verify_parser = subparsers.add_parser("verify", help="Verify configuration integrity signature")
    verify_parser.add_argument("--sig", type=str, help="Expected HMAC signature hex string")
    verify_parser.add_argument("--sig-file", type=str, help="Path to .sig file")

    args = parser.parse_args()

    # Determine config directory
    root = Path(__file__).resolve().parent.parent.parent
    config_dir = root / "data" / "physics"

    from chemconsensus.config.hub import ConfigHub
    hub = ConfigHub(config_dir)

    if args.command == "check-config":
        try:
            config = hub.reload()
            console.print("✅ [green]Configuration files are syntactically valid.[/]")
        except Exception as e:
            console.print(f"❌ [red]Configuration syntax error: {e}[/]")
            sys.exit(1)

    elif args.command == "config-lint":
        try:
            config = hub.reload()
            # Perform deep physical validation
            GovernanceValidator.run_lint(config.model_dump())
            console.print("✅ [green]Physical consistency check passed.[/]")
            console.print("  - [blue]SMILES Integrity:[/] OK")
            console.print("  - [blue]Exotherm vs Ambient Bounds:[/] OK")
            console.print("  - [blue]Weight Normalization:[/] OK")
            console.print("  - [blue]Routing SIF Monotonicity:[/] OK")
        except Exception as e:
            console.print(f"❌ [red]Physical consistency check failed:[/]")
            console.print(f"  [bold yellow]{e}[/]")
            sys.exit(1)

    elif args.command == "viz-config":
        config = hub.reload()
        data = config.model_dump()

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

    elif args.command == "verify":
        from chemconsensus.config.integrity import verify_config_integrity
        
        # We need a target file. By default, check physics_config.yaml in the config_dir
        config_file = config_dir / "physics_config.yaml"
        if not config_file.exists():
             # Fallback if names differ
             config_files = list(config_dir.glob("*.yaml"))
             if config_files:
                 config_file = config_files[0]
        
        expected_sig = args.sig
        if not expected_sig and args.sig_file:
            sig_path = Path(args.sig_file)
            if sig_path.exists():
                expected_sig = sig_path.read_text().strip()
        elif not expected_sig:
            sig_file = config_file.with_suffix(config_file.suffix + ".sig")
            if sig_file.exists():
                expected_sig = sig_file.read_text().strip()
        
        if not expected_sig:
            console.print("❌ [red]No signature provided or found (.sig).[/]")
            sys.exit(1)
            
        is_valid = verify_config_integrity(config_file, expected_sig)
        if is_valid:
            console.print(f"✅ [green]Integrity verified for {config_file.name}[/]")
        else:
            console.print(f"❌ [red]INTEGRITY VIOLATION DETECTED in {config_file.name}![/]")
            sys.exit(1)

    else:
        parser.print_help()

if __name__ == "__main__":
    main()
