"""Ingest institutional safety PDFs and supplier SDS JSON files into ChromaDB.

Builds a local vector knowledge base for RAG-based safety queries.

Sources supported:
  1. PDF files (HKUST Safety Manual, ACS Guidelines, OSHA documents, etc.)
  2. Supplier SDS JSON files (from scripts/scrape_supplier_sds.py)
  3. Online PDFs (via URL)

Usage:
  # Ingest a local PDF
  uv run python scripts/ingest_safety_docs.py --pdf path/to/safety_manual.pdf

  # Ingest all PDFs in a directory
  uv run python scripts/ingest_safety_docs.py --pdf-dir data/sources/raw/regulations/safety_pdfs/

  # Ingest supplier/product JSON files
  uv run python scripts/ingest_safety_docs.py --supplier-dir data/knowledge_base/supplier_sds/base/
  uv run python scripts/ingest_safety_docs.py --supplier-dir data/knowledge_base/supplier_sds/base/ --supplier-dir data/knowledge_base/supplier_sds/sigma/

  # Ingest instrument specifications
  uv run python scripts/ingest_safety_docs.py --instrument-dir data/instrument_specs/

  # Ingest everything
  uv run python scripts/ingest_safety_docs.py --pdf-dir data/sources/raw/regulations/safety_pdfs/ --sds-dir data/knowledge_base/supplier_sds/base/

  # Download and ingest known public safety documents
  uv run python scripts/ingest_safety_docs.py --fetch-known

Output: data/chroma_db/safety_guidelines  (ChromaDB persistent collection)

Requires: chromadb (with built-in ONNX MiniLM-L6-v2 embeddings), pymupdf
Install: uv pip install -e ".[rag]"
"""

from __future__ import annotations

# Must be set before any OpenMP-linked library is imported.
# On macOS, PyTorch and libomp ship duplicate copies of the OpenMP runtime,
# causing a segfault when sentence-transformers runs inference.
# OMP_NUM_THREADS=1 forces single-threaded mode and avoids the conflict.
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
import hashlib
import json
import logging
import re
import tempfile
from pathlib import Path

from chemconsensus.tools.instrument_formatter import format_instrument_entry_text
from chemconsensus.tools.sds_formatter import format_sds_entry_text

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

# Public safety documents with stable URLs
KNOWN_SAFETY_DOCS = [
    # ── Institutional Safety Manuals ──────────────────────────────────
    {
        "name": "HKUST Chemistry Department Safety Manual",
        "url": "https://chem.hkust.edu.hk/files/CHEM_Safety_Manual.pdf",
        "source_tag": "HKUST-Safety",
        "category": "regulation",
    },
    {
        "name": "ACS Academic Laboratory Safety Guide",
        "url": "https://www.acs.org/content/dam/acsorg/about/governance/committees/chemicalsafety/publications/acs-safety-guidelines-academic.pdf",
        "source_tag": "ACS-Guidelines",
        "category": "regulation",
    },
    {
        "name": "OSHA Laboratory Safety Guidance",
        "url": "https://www.osha.gov/sites/default/files/publications/OSHA3404laboratory-safety-guidance.pdf",
        "source_tag": "OSHA-Lab",
        "category": "regulation",
    },
    {
        "name": "OSHA Hazard Communication Guidance",
        "url": "https://www.osha.gov/Publications/OSHA3844.pdf",
        "source_tag": "OSHA-HazCom",
        "category": "regulation",
    },
    # ── Government & Industry Safety References ──────────────────────
    {
        "name": "CDC/NIOSH Pocket Guide to Chemical Hazards (Introduction)",
        "url": "https://www.cdc.gov/niosh/docs/2005-149/pdfs/2005-149.pdf",
        "source_tag": "NIOSH-Pocket",
        "category": "regulation",
    },
    {
        "name": "EPA Chemical Safety Information (RMP Guidance)",
        "url": "https://www.epa.gov/sites/production/files/2013-10/documents/chap-01-final.pdf",
        "source_tag": "EPA-RMP",
        "category": "regulation",
    },
]

# Local copies of known documents (preferred over network download when available)
LOCAL_SAFETY_DOCS = {
    "HKUST-Safety": Path(__file__).resolve().parent.parent / "data" / "safety_pdfs" / "hkust_safety_manual.pdf",
    "ACS-Guidelines": Path(__file__).resolve().parent.parent / "data" / "safety_pdfs" / "acs_safety_guidelines.pdf",
    "OSHA-Lab": Path(__file__).resolve().parent.parent / "data" / "safety_pdfs" / "osha_lab_safety.pdf",
    "OSHA-HazCom": Path(__file__).resolve().parent.parent / "data" / "safety_pdfs" / "osha_hazcom_standard.pdf",
    "NIOSH-Pocket": Path(__file__).resolve().parent.parent / "data" / "safety_pdfs" / "niosh_pocket_guide.pdf",
}

CHROMA_COLLECTION = "safety_guidelines"
DEFAULT_CHROMA_DIR = Path(__file__).resolve().parent.parent / "data" / "chroma_db"
DEFAULT_SUPPLIER_DIRS = [
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds",
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds_sigma",
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds_tci",
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds_acros",
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds_alfa",
    Path(__file__).resolve().parent.parent / "data" / "supplier_sds_fisher",
]
# Load chunk parameters from physics config (single source of truth with rag.py).
# Defaults mirror rag.py defaults: chunk_size=800, chunk_overlap=150.
try:
    from chemconsensus.tools.physics_loader import physics_cfg as _physics_cfg
    _rag_params = _physics_cfg.config.get("rag_parameters", {})
    CHUNK_SIZE = _rag_params.get("chunk_size", 800)
    CHUNK_OVERLAP = _rag_params.get("chunk_overlap", 150)
except Exception:
    CHUNK_SIZE = 800
    CHUNK_OVERLAP = 150


# ---------------------------------------------------------------------------
# Text chunking
# ---------------------------------------------------------------------------

def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks for embedding."""
    if chunk_size <= 0 or overlap >= chunk_size:
        raise ValueError(f"Invalid chunking params: chunk_size={chunk_size}, overlap={overlap}")
    step = chunk_size - overlap
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end].strip()
        if len(chunk) > 50:  # Skip very short fragments
            chunks.append(chunk)
        start += step
    return chunks


def _doc_id(source_tag: str, chunk_index: int, content: str) -> str:
    """Deterministic ID for a chunk to enable idempotent ingestion."""
    digest = hashlib.md5(content.encode()).hexdigest()[:8]
    return f"{source_tag}_{chunk_index}_{digest}"


# ---------------------------------------------------------------------------
# ChromaDB client
# ---------------------------------------------------------------------------

def _get_collection(chroma_dir: Path):
    """Return (or create) the ChromaDB safety_guidelines collection."""
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError:
        raise RuntimeError("chromadb not installed. Run: uv pip install -e '.[rag]'")

    client = chromadb.PersistentClient(path=str(chroma_dir))
    # Use chromadb's built-in ONNX embedding (same MiniLM-L6-v2 model weights,
    # but runs via ONNX Runtime rather than PyTorch — avoids libomp conflicts on macOS).
    ef = embedding_functions.DefaultEmbeddingFunction()
    collection = client.get_or_create_collection(
        name=CHROMA_COLLECTION,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )
    return collection


# ---------------------------------------------------------------------------
# PDF ingestion
# ---------------------------------------------------------------------------

def ingest_pdf(pdf_path: Path, source_tag: str, collection, category: str = "regulation") -> int:
    """Extract text from PDF, chunk it, and upsert into ChromaDB.

    Returns the number of chunks added.
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise RuntimeError("PyMuPDF not installed. Run: uv pip install pymupdf")

    with fitz.open(str(pdf_path)) as doc:
        pages_text = [page.get_text() for page in doc]

    full_text = "\n".join(pages_text)
    # Normalise whitespace (PDFs often have fragmented lines)
    full_text = re.sub(r" {2,}", " ", full_text)
    full_text = re.sub(r"\n{3,}", "\n\n", full_text)

    chunks = _chunk_text(full_text)
    if not chunks:
        logger.warning(f"No text extracted from {pdf_path}")
        return 0

    ids = [_doc_id(source_tag, i, c) for i, c in enumerate(chunks)]
    metadatas = [{"source": source_tag, "file": pdf_path.name, "chunk": i, "category": category} for i in range(len(chunks))]

    # Upsert in batches of 100
    batch_size = 100
    for start in range(0, len(chunks), batch_size):
        collection.upsert(
            ids=ids[start:start + batch_size],
            documents=chunks[start:start + batch_size],
            metadatas=metadatas[start:start + batch_size],
        )

    logger.info(f"Ingested {len(chunks)} chunks from {pdf_path.name} ({source_tag})")
    return len(chunks)


# ---------------------------------------------------------------------------
# Supplier SDS JSON ingestion
# ---------------------------------------------------------------------------

def ingest_sds_json(sds_path: Path, collection) -> int:
    """Convert a supplier SDS JSON entry to text and ingest into ChromaDB."""
    with open(sds_path) as fh:
        entry = json.load(fh)

    name = entry.get("name") or sds_path.stem
    supplier = entry.get("supplier") or "unknown"
    cas = entry.get("cas_number") or ""
    text = format_sds_entry_text(entry, default_name=name)

    source_tag = f"SDS-{supplier.upper()}"
    chunk_id = _doc_id(source_tag, 0, text)
    collection.upsert(
        ids=[chunk_id],
        documents=[text],
        metadatas=[{"source": source_tag, "reagent": name, "cas": cas, "category": "supplier_sds"}],
    )
    return 1


def ingest_instrument_record(record_path: Path, collection) -> int:
    """Convert an instrument JSON/YAML entry to text and ingest into ChromaDB."""
    suffix = record_path.suffix.lower()
    if suffix == ".json":
        with open(record_path) as fh:
            entry = json.load(fh)
    elif suffix in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("PyYAML not installed. Run: uv pip install pyyaml") from exc
        entry = yaml.safe_load(record_path.read_text()) or {}
    else:
        raise ValueError(f"Unsupported instrument record type: {record_path.suffix}")

    if not isinstance(entry, dict):
        raise ValueError(f"Instrument record must be a mapping: {record_path}")

    name = entry.get("name") or record_path.stem
    manufacturer = entry.get("manufacturer") or entry.get("vendor") or ""
    model = entry.get("model") or entry.get("model_number") or ""
    text = format_instrument_entry_text(entry, default_name=name)
    source_tag = f"INSTRUMENT-{manufacturer or 'LOCAL'}".upper().replace(" ", "_")
    chunk_id = _doc_id(source_tag, 0, text)
    collection.upsert(
        ids=[chunk_id],
        documents=[text],
        metadatas=[{
            "source": source_tag,
            "instrument": name,
            "manufacturer": manufacturer,
            "model": model,
            "file": record_path.name,
            "category": "instrument",
        }],
    )
    return 1


# ---------------------------------------------------------------------------
# Download-and-ingest known public PDFs
# ---------------------------------------------------------------------------

def fetch_and_ingest_known(collection) -> int:
    """Ingest known public safety PDFs.

    Uses a local copy from LOCAL_SAFETY_DOCS when available; otherwise
    downloads from the canonical URL so no manual file management is needed.
    """
    try:
        import httpx
    except ImportError:
        raise RuntimeError("httpx not installed. Run: uv pip install httpx")

    total = 0
    for doc_info in KNOWN_SAFETY_DOCS:
        source_tag = doc_info["source_tag"]
        doc_category = doc_info.get("category", "regulation")
        local_path = LOCAL_SAFETY_DOCS.get(source_tag)

        if local_path and local_path.exists():
            logger.info(f"Using local copy for: {doc_info['name']} ({local_path})")
            try:
                total += ingest_pdf(local_path, source_tag, collection, category=doc_category)
            except Exception as exc:
                logger.warning(f"Could not ingest {local_path}: {exc}")
            continue

        logger.info(f"Downloading: {doc_info['name']}")
        tmp_path = None
        try:
            with httpx.Client(timeout=60, follow_redirects=True) as client:
                resp = client.get(doc_info["url"])
            if resp.status_code != 200:
                logger.warning(f"Failed to download {doc_info['url']} (HTTP {resp.status_code})")
                continue
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(resp.content)
                tmp_path = Path(tmp.name)
            total += ingest_pdf(tmp_path, source_tag, collection, category=doc_category)
        except Exception as exc:
            logger.warning(f"Could not ingest {doc_info['name']}: {exc}")
        finally:
            if tmp_path:
                tmp_path.unlink(missing_ok=True)

    return total


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingest safety PDFs and supplier SDS data into ChromaDB for RAG."
    )
    parser.add_argument("--pdf", nargs="*", metavar="FILE", help="PDF file(s) to ingest")
    parser.add_argument("--pdf-dir", metavar="DIR", help="Directory of PDFs to ingest")
    parser.add_argument(
        "--supplier-dir",
        dest="supplier_dirs",
        action="append",
        metavar="DIR",
        help="Directory of supplier/product JSON files to ingest. Repeatable.",
    )
    parser.add_argument(
        "--sds-dir",
        dest="supplier_dirs",
        action="append",
        metavar="DIR",
        help="Backward-compatible alias for --supplier-dir.",
    )
    parser.add_argument(
        "--instrument-dir",
        dest="instrument_dirs",
        action="append",
        metavar="DIR",
        help="Directory of instrument spec files (.json/.yaml/.yml/.txt/.md/.pdf). Repeatable.",
    )
    parser.add_argument("--fetch-known", action="store_true", help="Download and ingest known public safety docs")
    parser.add_argument(
        "--category", default="regulation",
        choices=["regulation", "supplier_sds", "instrument", "sop"],
        help="Category tag for --pdf/--pdf-dir documents (default: regulation)",
    )
    parser.add_argument(
        "--chroma-dir", default=str(DEFAULT_CHROMA_DIR),
        metavar="DIR", help=f"ChromaDB directory (default: {DEFAULT_CHROMA_DIR})",
    )
    args = parser.parse_args(argv)

    if not any([args.pdf, args.pdf_dir, args.supplier_dirs, args.instrument_dirs, args.fetch_known]):
        parser.error("Specify at least one of --pdf, --pdf-dir, --supplier-dir/--sds-dir, --instrument-dir, or --fetch-known")

    collection = _get_collection(Path(args.chroma_dir))
    total = 0

    if args.fetch_known:
        total += fetch_and_ingest_known(collection)

    pdf_files: list[Path] = []
    if args.pdf:
        pdf_files += [Path(p) for p in args.pdf]
    if args.pdf_dir:
        pdf_files += list(Path(args.pdf_dir).glob("*.pdf"))

    for pdf_path in pdf_files:
        if not pdf_path.exists():
            logger.warning(f"PDF not found: {pdf_path}")
            continue
        source_tag = pdf_path.stem.upper().replace(" ", "_")[:30]
        total += ingest_pdf(pdf_path, source_tag, collection, category=args.category)

    for supplier_dir_arg in args.supplier_dirs or []:
        supplier_dir = Path(supplier_dir_arg)
        for sds_path in sorted(supplier_dir.glob("*.json")):
            try:
                total += ingest_sds_json(sds_path, collection)
            except Exception as exc:
                logger.warning(f"Failed to ingest {sds_path.name}: {exc}")

    for instrument_dir_arg in args.instrument_dirs or []:
        instrument_dir = Path(instrument_dir_arg)
        for pattern in ("*.json", "*.yaml", "*.yml", "*.txt", "*.md", "*.pdf"):
            for instrument_path in sorted(instrument_dir.glob(pattern)):
                try:
                    if instrument_path.suffix.lower() in {".json", ".yaml", ".yml"}:
                        total += ingest_instrument_record(instrument_path, collection)
                    else:
                        source_tag = instrument_path.stem.upper().replace(" ", "_")[:30]
                        total += ingest_pdf(instrument_path, source_tag, collection, category="instrument") if instrument_path.suffix.lower() == ".pdf" else 0
                        if instrument_path.suffix.lower() in {".txt", ".md"}:
                            text = instrument_path.read_text(encoding="utf-8", errors="replace")
                            chunks = _chunk_text(text)
                            if not chunks:
                                continue
                            ids = [_doc_id(source_tag, i, c) for i, c in enumerate(chunks)]
                            metadatas = [{"source": source_tag, "file": instrument_path.name, "chunk": i, "category": "instrument"} for i in range(len(chunks))]
                            collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
                            total += len(chunks)
                except Exception as exc:
                    logger.warning(f"Failed to ingest {instrument_path.name}: {exc}")

    logger.info(f"Total chunks ingested: {total}")
    existing = collection.count()
    logger.info(f"Collection '{CHROMA_COLLECTION}' now contains {existing} vectors in {args.chroma_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
