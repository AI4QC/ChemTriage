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
from chemconsensus.tools.safety_crawler import run_crawler_pipeline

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

    # "crawl" command
    crawl_parser = subparsers.add_parser(
        "crawl",
        help="Crawl external safety bulletins and silent-rebuild DB",
    )

    # "ingest" command
    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Ingest user-provided safety documents into the RAG knowledge base",
    )
    ingest_parser.add_argument(
        "source_dir",
        help="Path to a directory containing .txt, .md, or .pdf safety documents",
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

    elif args.command == "crawl":
        console.print(Panel.fit("[bold magenta]Initiating Automated Safety Crawler (Option A)...[/bold magenta]"))
        try:
            import asyncio
            with console.status("[bold blue]Crawling OSHA and PubChem for latest safety alerts...[/bold blue]"):
                asyncio.run(run_crawler_pipeline())
            
            console.print(f"[bold green]✓ Crawl Complete.[/bold green] Silent re-indexing started.")
            with console.status("[bold yellow]Silent indexing of new bulletins...[/bold yellow]"):
                collection = rebuild_database()
                chunk_count = collection.count()
            
            console.print(f"[bold green]✓ Database Synchronized.[/bold green]")
            console.print(f"Total knowledge chunks at edge: [bold cyan]{chunk_count}[/bold cyan]")
            return 0
        except Exception as e:
            console.print(f"[bold red]Error in crawler pipeline:[/bold red] {e}")
            return 1

    elif args.command == "ingest":
        console.print(Panel.fit("[bold cyan]Ingesting user safety documents...[/bold cyan]"))
        try:
            import asyncio
            from chemconsensus.tools.safety_crawler import SafetyCrawler
            crawler = SafetyCrawler()
            with console.status("[bold blue]Copying documents to knowledge base..."):
                count = asyncio.run(crawler.ingest_user_documents(args.source_dir))
            console.print(f"[bold green]Ingested {count} document(s).[/bold green]")

            with console.status("[bold yellow]Rebuilding vector index..."):
                collection = rebuild_database()
                chunk_count = collection.count()
            console.print(f"[bold green]Database rebuilt.[/bold green] Total chunks: [bold cyan]{chunk_count}[/bold cyan]")
            return 0
        except Exception as e:
            console.print(f"[bold red]Error ingesting documents:[/bold red] {e}")
            return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
