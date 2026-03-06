"""RAG tool for querying laboratory equipment manuals.

Uses Chroma as a local vector database and HuggingFace
(Qwen3-Embedding-0.6B) for embedding generation.
Follows a lazy-init pattern: builds the vector DB from source
documents on first use, then reuses the persisted DB thereafter.
"""

from __future__ import annotations

import logging
import os
import platform
from pathlib import Path
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

logger = logging.getLogger(__name__)

# ── Configuration ────────────────────────────────────────────────


def _find_project_root() -> Path:
    """Find the project root directory using a robust fallback chain.

    1. $CHEMCONSENSUS_DATA_DIR env var (explicit override)
    2. Walk up from this file looking for pyproject.toml marker
    3. Fallback to parent chain (original behavior)
    """
    # Method 1: explicit env var
    env_dir = os.environ.get("CHEMCONSENSUS_DATA_DIR")
    if env_dir:
        return Path(env_dir)

    # Method 2: walk up to find pyproject.toml
    current = Path(__file__).resolve().parent
    for _ in range(10):
        if (current / "pyproject.toml").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent

    # Method 3: fallback to original parent chain
    return Path(__file__).resolve().parent.parent.parent.parent


_ROOT_DIR = _find_project_root()
_MANUALS_DIR = _ROOT_DIR / "data" / "manuals"
_DB_DIR = _ROOT_DIR / "data" / "db"
_COLLECTION_NAME = "equipment_manuals"
_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
_CHUNK_SIZE = 800
_CHUNK_OVERLAP = 150
_TOP_K = 5

# Module-level caches to avoid reloading the embedding model and Chroma client
_cached_ef: SentenceTransformerEmbeddingFunction | None = None
_cached_client: chromadb.PersistentClient | None = None
_cached_collection: chromadb.Collection | None = None


def _get_device() -> str:
    """Detect the best available device for embedding inference."""
    if platform.system() == "Darwin" and platform.processor() == "arm":
        return "mps"
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
    except ImportError:
        pass
    return "cpu"


def _get_embedding_function() -> SentenceTransformerEmbeddingFunction:
    """Create or return cached SentenceTransformer embedding function."""
    global _cached_ef
    if _cached_ef is None:
        device = _get_device()
        logger.info("Loading embedding model %s on device %s (one-time)", _EMBEDDING_MODEL, device)
        _cached_ef = SentenceTransformerEmbeddingFunction(
            model_name=_EMBEDDING_MODEL,
            device=device,
        )
    return _cached_ef


def _get_client() -> chromadb.PersistentClient:
    """Create or return cached Chroma client."""
    global _cached_client
    if _cached_client is None:
        _DB_DIR.mkdir(parents=True, exist_ok=True)
        _cached_client = chromadb.PersistentClient(path=str(_DB_DIR))
    return _cached_client


def _chunk_text(text: str, chunk_size: int = _CHUNK_SIZE, overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks by character count."""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk.strip())
        start += chunk_size - overlap
    return chunks


def _load_documents(manuals_dir: Path) -> list[dict[str, Any]]:
    """Load and chunk all TXT and PDF files from the manuals directory."""
    documents: list[dict[str, Any]] = []

    for filepath in sorted(manuals_dir.iterdir()):
        if filepath.suffix == ".txt":
            logger.info("Loading TXT manual: %s", filepath.name)
            text = filepath.read_text(encoding="utf-8")
        elif filepath.suffix == ".pdf":
            logger.info("Loading PDF manual: %s", filepath.name)
            try:
                import fitz  # type: ignore[import-untyped, import-not-found]
                doc = fitz.open(str(filepath)) # type: ignore
                text = "\n".join(page.get_text() for page in doc) # type: ignore
                doc.close() # type: ignore
            except ImportError:
                logger.warning("pymupdf not installed, skipping PDF: %s", filepath.name)
                continue
        else:
            continue

        chunks = _chunk_text(text)
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": f"{filepath.stem}_chunk_{i}",
                "text": chunk,
                "metadata": {"source": filepath.name, "chunk_index": i},
            })

    logger.info("Loaded %d chunks from %s", len(documents), manuals_dir)
    return documents


def rebuild_database() -> chromadb.Collection:
    """Force rebuild the Chroma vector database from source manuals.
    
    This function deletes the existing database and re-ingests all PDF and TXT
    files found in the data/manuals directory. It is intended to be called 
    manually via the CLI when new manuals are added.
    """
    _DB_DIR.mkdir(parents=True, exist_ok=True)

    client = _get_client()
    ef = _get_embedding_function()

    # Delete existing collection if it exists (force rebuild)
    try:
        client.delete_collection(_COLLECTION_NAME)
    except Exception:
        pass

    collection = client.get_or_create_collection(
        name=_COLLECTION_NAME,
        embedding_function=ef,
    )

    documents = _load_documents(_MANUALS_DIR)
    if not documents:
        logger.warning("No manual documents found in %s", _MANUALS_DIR)
        return collection

    # Chroma batch add
    collection.add(
        ids=[d["id"] for d in documents],
        documents=[d["text"] for d in documents],
        metadatas=[d["metadata"] for d in documents],
    )
    logger.info("Built vector database with %d chunks at %s", len(documents), _DB_DIR)
    
    # Update the global cache so the new database is used immediately
    global _cached_collection
    _cached_collection = collection
    return collection


def _get_collection() -> chromadb.Collection:
    """Get or create the Chroma collection (lazy-init with caching)."""
    global _cached_collection
    if _cached_collection is not None:
        return _cached_collection

    client = _get_client()
    ef = _get_embedding_function()

    try:
        collection = client.get_collection(
            name=_COLLECTION_NAME,
            embedding_function=ef,
        )
        if collection.count() > 0:
            _cached_collection = collection
            return _cached_collection
    except Exception:
        pass

    logger.info("Vector database not found or empty, building from manuals...")
    _cached_collection = rebuild_database()
    return _cached_collection


def search_manuals(query: str, top_k: int = _TOP_K) -> list[str]:
    """Search the loaded manuals for relevant snippets.

    Args:
        query: The search terms (e.g., "glovebox pressure limit").
        top_k: Number of chunks to return.

    Returns:
        A list of strings, each containing a text snippet and its source filename.
    """
    try:
        collection = _get_collection()
    except Exception as exc:
        logger.warning("Failed to get Chroma collection: %s", exc)
        return []

    if collection.count() == 0:
        logger.warning("No manuals loaded into the database.")
        return []

    # Use similarity search
    try:
        results = collection.query(
            query_texts=[query],
            n_results=top_k
        )
    except Exception as exc:
        logger.warning("RAG query failed: %s", exc)
        return []
    
    docs_list = results.get("documents", [])
    if not docs_list:
        return []
        
    metadatas_list = results.get("metadatas", [])
    
    # results["documents"] is a list of lists of strings: [[doc1, doc2, ...]]
    snippets: list[str] = []
    if isinstance(docs_list, list) and len(docs_list) > 0:
        doc_batch = docs_list[0]
        meta_batch = metadatas_list[0] if isinstance(metadatas_list, list) and len(metadatas_list) > 0 else []
        
        for i in range(len(doc_batch)):
            doc = doc_batch[i]
            meta = meta_batch[i] if i < len(meta_batch) and isinstance(meta_batch[i], dict) else {}
            source = meta.get("source", "Unknown") if isinstance(meta, dict) else "Unknown"
            
            snippet = f"--- Source: {source} ---\n{doc}"
            snippets.append(snippet)

    return snippets
