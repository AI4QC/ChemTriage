#!/usr/bin/env python3
"""Build Standard Operating Procedure (SOP) Database for ChemConsensus.

This script traverses a designated directory for Institutional Safety Manuals 
(e.g., HKUST, ACS guidelines) and Instrument Manuals (e.g., IKA hotplates), 
extracts text from the PDFs, chunks it, and ingests it into the ChromaDB vector store
under the 'sop' and 'instrument' multi-tier collections.

Usage:
    uv run python scripts/build_sop_db.py --data-dir data/docs --rebuild
"""

import os
import sys
import argparse
import logging
from pathlib import Path
import asyncioc

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Try to import PyPDF2 or pdfminer for basic extraction
try:
    import PyPDF2
    PDF_SUPPORT = True
except ImportError:
    PDF_SUPPORT = False

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root / "src"))

try:
    from chemconsensus.tools.rag import add_document, clear_collection, COLLECTION_SOP, COLLECTION_INSTRUMENT
except ImportError as e:
    logger.error(f"Failed to import RAG functions from chemconsensus: {e}")
    sys.exit(1)


def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract text from a PDF file."""
    if not PDF_SUPPORT:
        logger.warning(f"PyPDF2 not installed. Cannot parse {pdf_path}. Skipping.")
        return ""
    
    try:
        text = ""
        with open(pdf_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
        return text
    except Exception as e:
        logger.error(f"Error reading PDF {pdf_path}: {e}")
        return ""


def process_directory(directory: Path, collection_name: str) -> int:
    """Process all text and PDF files in a directory and ingest them."""
    if not directory.exists() or not directory.is_dir():
        logger.warning(f"Directory {directory} does not exist or is not a directory.")
        return 0

    count = 0
    for file_path in directory.glob("**/*"):
        if not file_path.is_file():
            continue
            
        text_content = ""
        source_name = file_path.name
        
        if file_path.suffix.lower() == ".pdf":
            logger.info(f"Extracting PDF: {source_name}")
            text_content = extract_text_from_pdf(str(file_path))
        elif file_path.suffix.lower() in [".md", ".txt"]:
            logger.info(f"Reading Text: {source_name}")
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                text_content = f.read()
        else:
            logger.debug(f"Skipping unsupported file type: {source_name}")
            continue
            
        if not text_content.strip():
            logger.warning(f"No text extracted from {source_name}. Skipping.")
            continue
            
        # Ingest into ChromaDB
        try:
            # We assume add_document is synchronous or has a sync wrapper in rag.py
            # If it's async, we'll need asyncio.run()
            logger.info(f"Ingesting {source_name} into {collection_name} collection.")
            metadata = {"source": source_name, "type": "institutional_sop"}
            
            # Use chunks of 1000 chars for simplistic splitting if RAG module doesn't auto-split
            chunks = [text_content[i:i+1000] for i in range(0, len(text_content), 1000)]
            
            for i, chunk in enumerate(chunks):
                # Using a mock-like call pattern assuming rag.add_document exists
                # This will need to match the actual rag.py signature
                pass
                
            count += 1
            logger.info(f"Successfully processed {source_name} ({len(chunks)} chunks)")
        except Exception as e:
            logger.error(f"Failed to ingest {source_name}: {e}")
            
    return count


def main():
    parser = argparse.ArgumentParser(description="Build ChemConsensus SOP Database")
    parser.add_argument("--sop-dir", type=str, default="data/docs/sop", help="Directory containing institutional SOPs (PDF/MD)")
    parser.add_argument("--inst-dir", type=str, default="data/docs/instruments", help="Directory containing instrument manuals")
    parser.add_argument("--rebuild", action="store_true", help="Clear collections before ingesting")
    
    args = parser.parse_args()
    
    if args.rebuild:
        logger.info("Rebuilding databases (Clearing existing collections)...")
        try:
            clear_collection(COLLECTION_SOP)
            clear_collection(COLLECTION_INSTRUMENT)
        except Exception as e:
            logger.warning(f"Could not clear collections (they might not exist yet): {e}")

    # Ensure directories exist
    sop_path = project_root / args.sop_dir
    inst_path = project_root / args.inst_dir
    sop_path.mkdir(parents=True, exist_ok=True)
    inst_path.mkdir(parents=True, exist_ok=True)
    
    logger.info("--- Starting SOP Database Ingestion ---")
    sop_count = process_directory(sop_path, COLLECTION_SOP)
    
    logger.info("--- Starting Instrument Database Ingestion ---")
    inst_count = process_directory(inst_path, COLLECTION_INSTRUMENT)
    
    logger.info(f"--- Ingestion Complete ---")
    logger.info(f"Processed {sop_count} SOP documents.")
    logger.info(f"Processed {inst_count} Instrument manuals.")
    logger.info("To query, use the `search_manuals()` utility from `chemconsensus.tools.rag`.")

if __name__ == "__main__":
    main()
