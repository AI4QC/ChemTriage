"""CLI entry point for ChemConsensus Knowledge Base (RAG) operations."""

from __future__ import annotations

import argparse
import sys
import os

# Suppress HuggingFace and Tokenizers logging artifacts to keep the CLI clean
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

from rich.console import Console
from rich.panel import Panel

from chemconsensus.tools.rag import rebuild_database

console = Console()

def main(argv: list[str] | None = None) -> int:
    """Main CLI entry point for chemconsensus-rag.

    Usage:
        chemconsensus-rag build
    """
    parser = argparse.ArgumentParser(
        prog="chemconsensus-rag",
        description="ChemConsensus RAG Knowledge Base Management Tool",
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    subparsers.required = True

    # "build" command
    build_parser = subparsers.add_parser(
        "build",
        help="Rebuild the vector database from manuals",
    )

    args = parser.parse_args(argv)

    if args.command == "build":
        console.print(Panel.fit("[bold blue]Building ChemConsensus RAG Database...[/bold blue]"))
        try:
            with console.status("[bold green]Absorbing PDF and TXT laboratory manuals...[/bold green]"):
                collection = rebuild_database()
                chunk_count = collection.count()
            console.print(f"[bold green]✓ Success![/bold green] Vector database rebuilt successfully.")
            console.print(f"Total knowledge chunks indexed: [bold cyan]{chunk_count}[/bold cyan]")
            return 0
        except Exception as e:
            console.print(f"[bold red]❌ Error rebuilding database:[/bold red] {e}")
            return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
