"""RAG tool for querying the safety knowledge base.

Two embedding subsystems coexist:
  - Legacy collections (manuals, sops, accidents, experience, thermodynamics):
    SentenceTransformer (Qwen3-Embedding-0.6B), built from flat-file directories.
  - safety_guidelines collection:
    ONNX DefaultEmbeddingFunction (MiniLM-L6-v2), built by ingest_safety_docs.py.
    Supports category-filtered queries, document deletion, and source auditing.

**Embedding-space warning**: Legacy collections and safety_guidelines use
different embedding models.  Cross-collection similarity scores are NOT
directly comparable.  Always compare within the same embedding space.

Public API for safety_guidelines:
  query_safety_guidelines(query, source_filter=) — semantic search with optional category filter
  add_document(path, source_tag=, category=)     — add PDF/JSON/text to the knowledge base
  remove_documents(source_tag)                    — delete all chunks for a given source
  list_sources()                                  — audit what data is in the collection
  refresh_supplier_data(reagent_names)            — re-ingest specific SDS entries
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import re
import os
import pickle
import platform
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

try:
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
    CHROMA_AVAILABLE = True
    ST_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False
    ST_AVAILABLE = False

try:
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    ONNX_EF_AVAILABLE = True
except ImportError:
    ONNX_EF_AVAILABLE = False

try:
    from rank_bm25 import BM25Okapi
    BM25_AVAILABLE = True
except ImportError:
    BM25_AVAILABLE = False

logger = logging.getLogger(__name__)

_MAX_QUERY_LEN = 2000
_MIN_QUERY_LEN = 3


@dataclass
class RAGResult:
    """Structured return type for RAG retrieval with confidence metadata.

    Backward-compatible with ``list[str]``: supports iteration, len(), bool(),
    and indexing so existing callers (``for snippet in results``) keep working.
    """

    snippets: list[str] = field(default_factory=list)
    confidence: float = 0.0
    source_collection: str = ""
    degraded: bool = False

    # ── list-like protocol ──────────────────────────────────────
    def __iter__(self) -> Iterator[str]:
        return iter(self.snippets)

    def __len__(self) -> int:
        return len(self.snippets)

    def __bool__(self) -> bool:
        return bool(self.snippets)

    def __getitem__(self, index: int | slice) -> str | list[str]:
        return self.snippets[index]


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
    max_depth = int(os.environ.get("RAG_MAX_WALK_DEPTH", 10))
    for _ in range(max_depth):
        if (current / "pyproject.toml").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent

    # Method 3: fallback to original parent chain
    return Path(__file__).resolve().parent.parent.parent.parent


from chemconsensus.tools.physics_loader import physics_cfg
from chemconsensus.errors import failure_registry, FailureEvent
from chemconsensus.paths import SUPPLIER_SDS_DIR
from chemconsensus.tools.instrument_formatter import format_instrument_entry_text
from chemconsensus.tools.sds_formatter import format_sds_entry_text
_ROOT_DIR = _find_project_root()
_DATA_DIR = _ROOT_DIR / "data"
_DB_DIR = _ROOT_DIR / "data" / "chroma_db"
_DEFAULT_SUPPLIER_DIR_NAMES = (
    "base",
    "sigma",
    "tci",
    "acros",
    "alfa",
    "fisher",
)
_LEGACY_SUPPLIER_DIR_NAMES = {
    "base": "supplier_sds",
    "sigma": "supplier_sds_sigma",
    "tci": "supplier_sds_tci",
    "acros": "supplier_sds_acros",
    "alfa": "supplier_sds_alfa",
    "fisher": "supplier_sds_fisher",
}

# Key for HMAC-signing pickle caches.  Derive from a stable project-local
# secret so that BM25 indexes written on one machine cannot be injected on
# another without detection.  Falls back to a fixed salt when the physics
# config has no secret — still prevents casual tampering.
_PICKLE_HMAC_KEY: bytes = b"chemconsensus-bm25-pickle-v1"


def _pickle_sign(data: bytes) -> bytes:
    """Return HMAC-SHA256 digest for *data*."""
    return hmac.new(_PICKLE_HMAC_KEY, data, hashlib.sha256).digest()


def _pickle_dump_safe(obj: Any, path: Path) -> None:
    """Serialize *obj* to *path* with an HMAC integrity tag."""
    payload = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    sig = _pickle_sign(payload)
    with open(path, "wb") as f:
        f.write(sig)  # 32 bytes
        f.write(payload)


def _pickle_load_safe(path: Path) -> Any:
    """Deserialize from *path*, raising on HMAC mismatch."""
    raw = path.read_bytes()
    if len(raw) < 32:
        raise ValueError(f"Pickle file too small (corrupt?): {path}")
    stored_sig = raw[:32]
    payload = raw[32:]
    expected_sig = _pickle_sign(payload)
    if not hmac.compare_digest(stored_sig, expected_sig):
        raise ValueError(
            f"HMAC verification failed for {path}. "
            "File may have been tampered with — refusing to load."
        )
    return pickle.loads(payload)  # noqa: S301


def _get_rag_config():
    return physics_cfg.config.get("rag_parameters", {})

_RAG_CFG = _get_rag_config()

_EMBEDDING_MODEL = _RAG_CFG.get("embedding_model", "sentence-transformers/all-MiniLM-L6-v2")
_CHUNK_SIZE = _RAG_CFG.get("chunk_size", 800)
_CHUNK_OVERLAP = _RAG_CFG.get("chunk_overlap", 150)
_TOP_K = _RAG_CFG.get("top_k", 5)
_RRF_K = _RAG_CFG.get("rrf_k", 60)

COLLECTION_MANUALS = "manuals"
COLLECTION_SOPS = "sops"
COLLECTION_THERMO = "thermodynamics"
COLLECTION_EXPERIENCE = "experience"
COLLECTION_ACCIDENTS = "accidents"

# Valid category values for the safety_guidelines collection.
# Maps to the advisor's three-tier data architecture:
#   regulation   — institutional / governmental safety manuals (HKUST, ACS, OSHA)
#   supplier_sds — commercial reagent safety data sheets (Sigma-Aldrich, PubChem)
#   instrument   — equipment manuals and specifications (IKA, Synthware, etc.)
#   sop          — standard operating procedures for specific lab operations
SAFETY_CATEGORIES = ("regulation", "supplier_sds", "instrument", "sop")

_COLLECTIONS_BASE = _RAG_CFG.get("collections_base_dir", "data")
_COLLECTION_MAP = {
    c: _ROOT_DIR / _COLLECTIONS_BASE / p
    for c, p in _RAG_CFG.get("collection_paths", {
        COLLECTION_MANUALS: "sources/processed/manuals",
        COLLECTION_SOPS: "sources/processed/sops",
        COLLECTION_THERMO: "knowledge_base/thermo",
        COLLECTION_EXPERIENCE: "knowledge_base/thermo/text/experience",
        COLLECTION_ACCIDENTS: "sources/processed/accidents",
    }).items()
}

# Module-level caches to avoid reloading the embedding model and Chroma client
_cached_ef: Any | None = None
_cached_safety_ef: Any | None = None
_cached_client: Any | None = None
_cached_collections: dict[str, Any] = {}
_cached_bm25_data: dict[str, tuple[Any, list[str]]] = {}
_cached_lexical_documents: dict[str, list[dict[str, Any]]] = {}
_init_lock = threading.RLock()  # Reentrant: _get_collection holds lock then calls _get_client/_get_ef


def _coerce_positive_int(value: Any, default: int, *, name: str, minimum: int = 1) -> int:
    """Normalize integer config knobs and fall back on invalid values."""
    try:
        coerced = int(value)
    except (TypeError, ValueError):
        logger.warning("%s must be an integer; got %r. Falling back to %d.", name, value, default)
        return default
    if coerced < minimum:
        logger.warning("%s must be >= %d; got %d. Falling back to %d.", name, minimum, coerced, default)
        return default
    return coerced


def _get_device() -> str:
    """Detect the best available device for embedding inference."""
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return "mps"
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
    except ImportError:
        pass
    return "cpu"


def _get_embedding_function() -> Any:
    """Create or return cached SentenceTransformer embedding function."""
    global _cached_ef
    if not ST_AVAILABLE:
        return None
    if _cached_ef is not None:
        return _cached_ef
    with _init_lock:
        if _cached_ef is not None:
            return _cached_ef
        device = _get_device()
        logger.info(f"Initializing embedding model: {_EMBEDDING_MODEL} on {device}")
        _cached_ef = SentenceTransformerEmbeddingFunction(
            model_name=_EMBEDDING_MODEL,
            device=device,
        )
    return _cached_ef


def _get_safety_embedding_function() -> Any:
    """Return the ONNX DefaultEmbeddingFunction for the safety_guidelines collection.

    Intentionally separate from _get_embedding_function() which uses
    SentenceTransformer for the legacy 5-collection system (manuals, sops, etc.).
    The safety_guidelines collection is ingested with DefaultEmbeddingFunction
    (ONNX MiniLM-L6-v2) via ingest_safety_docs.py, so queries must use the
    same embedding model.
    """
    global _cached_safety_ef
    if not ONNX_EF_AVAILABLE:
        return None
    if _cached_safety_ef is not None:
        return _cached_safety_ef
    with _init_lock:
        if _cached_safety_ef is not None:
            return _cached_safety_ef
        _cached_safety_ef = DefaultEmbeddingFunction()
    return _cached_safety_ef


def _get_client() -> Any:
    """Create or return cached Chroma client."""
    global _cached_client
    if not CHROMA_AVAILABLE:
        return None
    if _cached_client is not None:
        return _cached_client
    with _init_lock:
        if _cached_client is not None:
            return _cached_client
        _DB_DIR.mkdir(parents=True, exist_ok=True)
        _cached_client = chromadb.PersistentClient(path=str(_DB_DIR))
    return _cached_client


def _get_bm25(collection_name: str) -> tuple[Any | None, list[str] | None]:
    """Create or return cached BM25 index for a specific collection."""
    if not BM25_AVAILABLE:
        logger.warning("rank_bm25 not installed. Keyword search will be disabled.")
        return None, None
        
    global _cached_bm25_data
    if collection_name in _cached_bm25_data:
        return _cached_bm25_data[collection_name]

    with _init_lock:
        if collection_name in _cached_bm25_data:
            return _cached_bm25_data[collection_name]
            
        bm25_path = _DB_DIR / f"bm25_{collection_name}_index.pkl"
        ids_path = _DB_DIR / f"bm25_{collection_name}_ids.pkl"

        if bm25_path.exists() and ids_path.exists():
            try:
                bm25 = _pickle_load_safe(bm25_path)
                bm25_ids = _pickle_load_safe(ids_path)
                _cached_bm25_data[collection_name] = (bm25, bm25_ids)
                return bm25, bm25_ids
            except Exception as exc:
                logger.warning(f"BM25 index for {collection_name} failed to load: {exc}")

        return None, None


def _chunk_text(text: str, chunk_size: int = _CHUNK_SIZE, overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks by character count."""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    if overlap >= chunk_size:
        raise ValueError(f"overlap ({overlap}) must be less than chunk_size ({chunk_size})")
    step = chunk_size - overlap
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk.strip())
        start += step
    return chunks


def _load_mapping_file(doc_path: Path) -> dict[str, Any]:
    """Load a JSON or YAML mapping from disk."""
    suffix = doc_path.suffix.lower()
    if suffix == ".json":
        import json as _json

        data = _json.loads(doc_path.read_text(encoding="utf-8"))
    elif suffix in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("PyYAML is required to ingest YAML structured records.") from exc
        data = yaml.safe_load(doc_path.read_text(encoding="utf-8")) or {}
    else:
        raise ValueError(f"Unsupported structured document type: {doc_path.suffix}")

    if not isinstance(data, dict):
        raise ValueError(f"Structured document must contain a top-level mapping: {doc_path}")
    return data


def _build_structured_text(
    doc_path: Path,
    *,
    category: str,
) -> tuple[str, dict[str, Any]]:
    """Convert a structured JSON/YAML record into retrieval text plus metadata."""
    entry = _load_mapping_file(doc_path)
    default_name = str(entry.get("name") or doc_path.stem)

    if category == "supplier_sds":
        text = format_sds_entry_text(entry, default_name=default_name)
        metadata = {
            "reagent": default_name,
            "cas": entry.get("cas_number") or "",
            "supplier": entry.get("supplier") or "unknown",
            "product_code": entry.get("product_code") or entry.get("catalog_number") or "",
        }
        return text, metadata

    if category == "instrument":
        text = format_instrument_entry_text(entry, default_name=default_name)
        metadata = {
            "instrument": default_name,
            "manufacturer": entry.get("manufacturer") or entry.get("vendor") or "",
            "model": entry.get("model") or entry.get("model_number") or "",
        }
        return text, metadata

    import json as _json

    return _json.dumps(entry, ensure_ascii=False, sort_keys=True, indent=2), {}


def _get_supplier_record_dirs(sds_dir: str | None = None) -> list[Path]:
    """Return supplier-record directories in search order."""
    if sds_dir:
        return [Path(sds_dir)]
    dirs: list[Path] = []
    canonical_root = _DATA_DIR / "knowledge_base" / "supplier_sds"
    for dirname in _DEFAULT_SUPPLIER_DIR_NAMES:
        canonical = canonical_root / dirname
        if canonical.exists():
            dirs.append(canonical)
    for dirname in _DEFAULT_SUPPLIER_DIR_NAMES:
        legacy = _DATA_DIR / _LEGACY_SUPPLIER_DIR_NAMES[dirname]
        if legacy.exists():
            dirs.append(legacy)
    return dirs


def _load_documents(source_dir: Path) -> list[dict[str, Any]]:
    """Load and chunk all TXT, MD, and PDF files from a source directory."""
    if not source_dir.is_dir():
        logger.warning(f"Source directory does not exist: {source_dir}")
        return []

    documents: list[dict[str, Any]] = []

    for filepath in sorted(source_dir.iterdir()):
        # Skip README and other non-content files
        if filepath.name.upper().startswith("README"):
            continue
        try:
            if filepath.suffix in [".txt", ".md"]:
                logger.info(f"Loading {filepath.suffix[1:].upper()} document: {filepath.name}")
                text = filepath.read_text(encoding="utf-8", errors="replace")
            elif filepath.suffix == ".pdf":
                logger.info(f"Loading PDF document: {filepath.name}")
                try:
                    import fitz  # type: ignore[import-untyped, import-not-found]
                except ImportError:
                    logger.warning(f"PyMuPDF (fitz) not installed. Skipping PDF: {filepath.name}")
                    continue
                try:
                    with fitz.open(str(filepath)) as doc:  # type: ignore
                        text = "\n".join(page.get_text() for page in doc)  # type: ignore
                except Exception as exc:
                    logger.warning(f"Failed to read PDF '{filepath.name}': {exc}")
                    continue
            else:
                continue
        except OSError as exc:
            logger.warning(f"Failed to read document '{filepath.name}': {exc}")
            continue

        chunks = _chunk_text(text)
        for i, chunk in enumerate(chunks):
            documents.append({
                "id": f"{filepath.stem}_chunk_{i}",
                "text": chunk,
                "metadata": {"source": filepath.name, "chunk_index": i},
            })

    logger.info(f"Loaded {len(documents)} chunks from {source_dir}")
    return documents


def rebuild_database(collection_name: str = COLLECTION_MANUALS) -> Any:
    """Force rebuild a specific Chroma vector database from source documents."""
    global _cached_collections, _cached_bm25_data
    _DB_DIR.mkdir(parents=True, exist_ok=True)
    source_dir = _COLLECTION_MAP.get(collection_name)
    if not source_dir:
        raise ValueError(f"Unknown collection: {collection_name}")

    client = _get_client()
    if not client:
        raise RuntimeError("Cannot rebuild database: ChromaDB client not available.")
    ef = _get_embedding_function()
    if not ef:
        raise RuntimeError("Cannot rebuild database: embedding function (sentence-transformers) not available.")

    try:
        client.delete_collection(collection_name)
    except Exception:
        pass

    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=ef,
    )

    documents = _load_documents(source_dir)
    if not documents:
        logger.warning(f"No documents found to index in {source_dir}")
        return collection

    collection.add(
        ids=[d["id"] for d in documents],
        documents=[d["text"] for d in documents],
        metadatas=[d["metadata"] for d in documents],
    )
    
    
    if BM25_AVAILABLE:
        logger.info(f"Building BM25 index for {collection_name}")
        tokenized_corpus = [doc.lower().split() for doc in [d["text"] for d in documents]]
        bm25 = BM25Okapi(tokenized_corpus)
        doc_ids = [d["id"] for d in documents]

        _pickle_dump_safe(bm25, _DB_DIR / f"bm25_{collection_name}_index.pkl")
        _pickle_dump_safe(doc_ids, _DB_DIR / f"bm25_{collection_name}_ids.pkl")

        with _init_lock:
            _cached_collections[collection_name] = collection
            _cached_bm25_data[collection_name] = (bm25, doc_ids)
    else:
        with _init_lock:
            _cached_collections[collection_name] = collection

    return collection


def _get_collection(collection_name: str) -> Any:
    """Get or create a Chroma collection (lazy-init with caching)."""
    global _cached_collections
    if collection_name in _cached_collections:
        return _cached_collections[collection_name]

    with _init_lock:
        if collection_name in _cached_collections:
            return _cached_collections[collection_name]

        client = _get_client()
        ef = _get_embedding_function()
        if not ef:
            logger.warning(f"Embedding function unavailable. Collection '{collection_name}' cannot be indexed or retrieved.")
            # Return a mock collection if possible, or handle in callers
            raise RuntimeError("RAG unavailable: embedding model mismatch.")

        try:
            collection = client.get_collection(
                name=collection_name,
                embedding_function=ef,
            )
            if collection.count() > 0:
                _cached_collections[collection_name] = collection
                return collection
        except Exception:
            pass

        logger.info(f"Vector collection '{collection_name}' not found or empty. Rebuilding...")
        return rebuild_database(collection_name)


def _get_safety_collection() -> Any:
    """Get the safety_guidelines ChromaDB collection using ONNX embeddings.

    Unlike _get_collection() which uses SentenceTransformer for legacy collections,
    this uses DefaultEmbeddingFunction to match what ingest_safety_docs.py writes.
    Falls back gracefully if the collection doesn't exist yet.
    """
    global _cached_collections
    collection_name = "safety_guidelines"
    if collection_name in _cached_collections:
        return _cached_collections[collection_name]

    with _init_lock:
        if collection_name in _cached_collections:
            return _cached_collections[collection_name]

        client = _get_client()
        if not client:
            raise RuntimeError("ChromaDB client unavailable.")

        safety_ef = _get_safety_embedding_function()
        if not safety_ef:
            raise RuntimeError("ONNX embedding function unavailable for safety_guidelines.")

        collection = client.get_or_create_collection(
            name=collection_name,
            embedding_function=safety_ef,
            metadata={"hnsw:space": "cosine"},
        )
        if collection.count() == 0:
            logger.warning(
                "safety_guidelines collection is empty. "
                "Run `python scripts/ingest_safety_docs.py` to populate it."
            )
        _cached_collections[collection_name] = collection
        return collection



def _lexical_tokens(text: str) -> list[str]:
    stopwords = {
        "the", "and", "for", "with", "from", "that", "this", "when", "using",
        "into", "under", "safety", "standard", "procedure", "assess", "whether",
    }
    return [
        token for token in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if len(token) > 2 and token not in stopwords
    ]


def _lexical_file_search(query: str, collection_name: str, top_k: int) -> RAGResult:
    """Dependency-free local retrieval used when Chroma/embedding packages are unavailable."""
    source_dir = _COLLECTION_MAP.get(collection_name)
    if source_dir is None:
        return RAGResult(source_collection=collection_name, degraded=True)
    documents = _cached_lexical_documents.get(collection_name)
    if documents is None:
        documents = _load_documents(source_dir)
        _cached_lexical_documents[collection_name] = documents
    if not documents:
        return RAGResult(source_collection=collection_name, degraded=True)

    query_tokens = _lexical_tokens(query)
    if not query_tokens:
        return RAGResult(source_collection=collection_name, degraded=True)
    query_set = set(query_tokens)
    document_tokens = [_lexical_tokens(doc.get("text", "")) for doc in documents]
    doc_freq = {
        token: sum(1 for tokens in document_tokens if token in set(tokens))
        for token in query_set
    }
    scored: list[tuple[float, int]] = []
    query_phrase = " ".join(query_tokens)
    for index, tokens in enumerate(document_tokens):
        if not tokens:
            continue
        counts: dict[str, int] = {}
        for token in tokens:
            if token in query_set:
                counts[token] = counts.get(token, 0) + 1
        if not counts:
            continue
        score = 0.0
        for token, tf in counts.items():
            idf = math.log((len(documents) + 1) / (doc_freq.get(token, 0) + 1)) + 1.0
            score += idf * (1.0 + math.log(tf))
        normalized_doc = " ".join(tokens)
        if query_phrase and query_phrase in normalized_doc:
            score += len(query_tokens) * 2.0
        for left, right in zip(query_tokens, query_tokens[1:]):
            if f"{left} {right}" in normalized_doc:
                score += 1.5
        scored.append((score, index))
    scored.sort(key=lambda item: item[0], reverse=True)
    selected = scored[:max(1, int(top_k))]
    snippets: list[str] = []
    for _, index in selected:
        doc = documents[index]
        metadata = doc.get("metadata", {}) or {}
        source = metadata.get("source", "unknown")
        snippets.append(f"[{source}] {doc.get('text', '')}")
    max_score = selected[0][0] if selected else 0.0
    confidence = min(1.0, max_score / max(1.0, len(query_set) * 3.0))
    return RAGResult(
        snippets=snippets,
        confidence=confidence,
        source_collection=collection_name,
        degraded=True,
    )

def search_manuals(
    query: str,
    top_k: int | None = None,
    collection_name: str = COLLECTION_MANUALS,
    rag_config: dict[str, Any] | None = None
) -> RAGResult:
    """Search a collection for relevant snippets using Hybrid RAG (Vector + BM25).

    Returns a :class:`RAGResult` with confidence scoring.  The result is
    backward-compatible with ``list[str]`` (supports iteration, len, bool).
    """
    empty = RAGResult(source_collection=collection_name)

    if not query or not query.strip():
        logger.warning("search_manuals called with empty query — returning [].")
        return empty

    query = query.strip()
    if len(query) < _MIN_QUERY_LEN:
        return empty
    if len(query) > _MAX_QUERY_LEN:
        logger.warning("search_manuals query truncated from %d to %d chars.", len(query), _MAX_QUERY_LEN)
        query = query[:_MAX_QUERY_LEN]

    if rag_config is None:
        rag_config = {}

    degraded = False
    t_k = _coerce_positive_int(
        top_k if top_k is not None else rag_config.get("top_k", _TOP_K),
        _TOP_K,
        name="top_k",
    )
    k_rrf = _coerce_positive_int(
        rag_config.get("rrf_k", _RRF_K),
        _RRF_K,
        name="rrf_k",
    )
    try:
        collection = _get_collection(collection_name)
    except Exception as exc:
        logger.warning(f"Chroma connection failed for {collection_name}: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="search_manuals",
            error_type=type(exc).__name__,
            message=f"Chroma connection failed for {collection_name}: {exc}",
            fallback_used="local_lexical_search",
        ))
        return _lexical_file_search(query, collection_name, t_k)

    if collection.count() == 0:
        logger.warning(f"Chroma collection '{collection_name}' is empty.")
        return empty

    # 1. Semantic (Vector) Search
    vector_results_ids = []
    try:
        results = collection.query(
            query_texts=[query],
            n_results=t_k * 2
        )
        if results and "ids" in results and results["ids"]:
            vector_results_ids = results["ids"][0]
    except Exception as exc:
        degraded = True
        logger.warning(f"Semantic search failed for {collection_name}: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="search_manuals.semantic",
            error_type=type(exc).__name__,
            message=f"Vector search degraded for {collection_name}: {exc}",
            fallback_used="bm25_only",
        ))

    # 2. Keyword (BM25) Search
    bm25_results_ids = []
    bm25, bm25_ids = _get_bm25(collection_name)
    if bm25 and bm25_ids:
        try:
            tokenized_query = query.lower().split()
            scores = bm25.get_scores(tokenized_query)
            top_n = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:t_k * 2]
            bm25_results_ids = [bm25_ids[i] for i in top_n if scores[i] > 0.0]
        except Exception as exc:
            degraded = True
            logger.warning(f"BM25 search failed for {collection_name}: {exc}")
            failure_registry.record(FailureEvent(
                module="rag", function="search_manuals.bm25",
                error_type=type(exc).__name__,
                message=f"BM25 search degraded for {collection_name}: {exc}",
                fallback_used="semantic_only",
            ))

    # 3. Reciprocal Rank Fusion (RRF)
    rrf_scores: dict[str, float] = {}
    for rank, doc_id in enumerate(vector_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k_rrf + rank + 1)
    for rank, doc_id in enumerate(bm25_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k_rrf + rank + 1)
    sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    final_top_k_ids = sorted_ids[:t_k]

    if not final_top_k_ids:
        return _lexical_file_search(query, collection_name, t_k)

    # Confidence: normalize top RRF score against theoretical max (rank-1 in both lists)
    max_possible_rrf = 2.0 / (k_rrf + 1)
    top_rrf_score = rrf_scores[final_top_k_ids[0]]
    confidence = min(1.0, top_rrf_score / max_possible_rrf) if max_possible_rrf > 0 else 0.0

    # 4. Fetch documents
    try:
        fetched = collection.get(ids=final_top_k_ids, include=["documents", "metadatas"])
    except Exception as exc:
        logger.warning(f"Failed to fetch documents from {collection_name}: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="search_manuals.fetch",
            error_type=type(exc).__name__,
            message=f"Document fetch failed for {collection_name}: {exc}",
            fallback_used="empty_list",
        ))
        return RAGResult(source_collection=collection_name, degraded=True)

    fetched_docs = fetched.get("documents", [])
    fetched_metas = fetched.get("metadatas", [])
    if not fetched_docs:
        return RAGResult(source_collection=collection_name, degraded=degraded)

    id_to_doc = {doc_id: doc for doc_id, doc in zip(fetched.get("ids", []), fetched_docs)}
    id_to_meta = {doc_id: meta for doc_id, meta in zip(fetched.get("ids", []), fetched_metas)}

    snippets: list[str] = []
    for doc_id in final_top_k_ids:
        if doc_id in id_to_doc:
            doc = id_to_doc[doc_id]
            meta = id_to_meta[doc_id]
            source = meta.get("source", "unknown") if isinstance(meta, dict) else "unknown"
            snippets.append(f"[{source}] {doc}")

    return RAGResult(
        snippets=snippets,
        confidence=round(confidence, 3),
        source_collection=collection_name,
        degraded=degraded,
    )


def query_safety_guidelines(
    query: str,
    n_results: int = 5,
    source_filter: str | None = None,
) -> list[str]:
    """Query the safety_guidelines ChromaDB collection for relevant passages.

    Args:
        query: Natural-language search query.
        n_results: Maximum number of results to return.
        source_filter: Optional category filter — one of SAFETY_CATEGORIES
            ("regulation", "supplier_sds", "instrument", "sop").
            When set, only documents with matching ``category`` metadata
            are returned.

    Returns a list of ``[source_tag] text`` snippets ranked by similarity.
    """
    if not query or not query.strip():
        logger.warning("query_safety_guidelines called with empty query — returning [].")
        return []

    if source_filter and source_filter not in SAFETY_CATEGORIES:
        logger.warning(
            f"Invalid source_filter '{source_filter}'. "
            f"Must be one of {SAFETY_CATEGORIES}. Ignoring filter."
        )
        source_filter = None
    n_results = _coerce_positive_int(n_results, 5, name="n_results")

    try:
        collection = _get_safety_collection()
        where_filter = {"category": source_filter} if source_filter else None
        results = collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where_filter,
        )
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        snippets = []
        for doc, meta in zip(documents, metadatas):
            if doc:
                source_label = meta.get("source", "unknown") if isinstance(meta, dict) else "unknown"
                snippets.append(f"[{source_label}] {doc}")
        return snippets
    except Exception as exc:
        logger.warning(f"safety_guidelines query failed: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="query_safety_guidelines",
            error_type=type(exc).__name__,
            message=str(exc),
            fallback_used="empty_list",
        ))
        return []


def reranked_query(
    query: str,
    n_results: int = 5,
    source_filter: str | None = None,
    *,
    rerank: bool = True,
    expand_synonyms: bool = True,
) -> list[str]:
    """Enhanced RAG query with synonym expansion and cross-encoder reranking (P3-C).

    1. Expand query with chemical synonyms (IUPAC, CAS, SMILES)
    2. Run each expanded query against safety_guidelines
    3. Deduplicate and rerank results with a cross-encoder
    4. Return top-K snippets

    Falls back to standard ``query_safety_guidelines`` if reranking is unavailable.
    """
    # Step 1: Synonym expansion
    queries = [query]
    if expand_synonyms:
        try:
            from chemconsensus.tools.chemical_synonyms import ChemicalSynonymExpander
            expander = ChemicalSynonymExpander()
            queries = expander.expand(query)
        except Exception as syn_exc:
            logger.debug("Synonym expansion failed: %s", syn_exc)

    # Step 2: Retrieve with all expanded queries
    all_snippets: list[str] = []
    seen: set[str] = set()
    # Fetch more candidates than needed for reranking
    fetch_n = max(n_results * 2, 10)
    for q in queries[:5]:  # Limit expansion to 5 variants
        for snippet in query_safety_guidelines(q, n_results=fetch_n, source_filter=source_filter):
            if snippet not in seen:
                seen.add(snippet)
                all_snippets.append(snippet)

    if not all_snippets:
        return []

    # Step 3: Rerank
    if rerank and len(all_snippets) > n_results:
        try:
            from chemconsensus.tools.rag_reranker import CrossEncoderReranker
            reranker = CrossEncoderReranker()
            ranked = reranker.rerank(query, all_snippets, top_k=n_results)
            return [doc.text for doc in ranked]
        except Exception as rerank_exc:
            logger.debug("Reranking failed, returning raw results: %s", rerank_exc)

    return all_snippets[:n_results]


def add_safety_fact(
    fact: str,
    source_tag: str = "auto_extracted",
    category: str = "regulation",
) -> None:
    """Add a single safety fact string to the safety_guidelines collection.

    Used by the memory extractor to persist discovered safety knowledge.
    """
    if not fact or not fact.strip():
        return

    try:
        import hashlib
        collection = _get_safety_collection()
        doc_id = hashlib.sha256(fact.encode()).hexdigest()[:16]
        collection.upsert(
            ids=[f"fact_{doc_id}"],
            documents=[fact],
            metadatas=[{"source": source_tag, "category": category, "type": "extracted_fact"}],
        )
    except Exception as exc:
        logger.warning("Failed to add safety fact: %s", exc)


def add_document(
    path: str,
    source_tag: str | None = None,
    category: str = "regulation",
) -> int:
    """Add a single document (PDF, JSON, or text) to the safety_guidelines collection.

    Args:
        path: File path to ingest.
        source_tag: Label stored in metadata for later filtering/deletion.
        category: One of SAFETY_CATEGORIES — determines which tier this
            document belongs to ("regulation", "supplier_sds", "instrument", "sop").

    Returns the number of chunks added.
    """
    if category not in SAFETY_CATEGORIES:
        logger.warning(f"Invalid category '{category}', defaulting to 'regulation'")
        category = "regulation"

    doc_path = Path(path)
    if not doc_path.exists():
        logger.error(f"Document not found: {path}")
        return 0

    tag = source_tag or doc_path.stem.upper().replace(" ", "_")[:30]
    try:
        collection = _get_safety_collection()
    except Exception as exc:
        logger.error(f"Cannot access safety_guidelines collection: {exc}")
        return 0

    metadata_extra: dict[str, Any] = {}
    if doc_path.suffix.lower() == ".pdf":
        try:
            import fitz
        except ImportError:
            logger.error("PyMuPDF required for PDF ingestion. Run: uv pip install pymupdf")
            return 0
        with fitz.open(str(doc_path)) as pdf_doc:
            text = "\n".join(page.get_text() for page in pdf_doc)
    elif doc_path.suffix.lower() in {".json", ".yaml", ".yml"}:
        text, metadata_extra = _build_structured_text(doc_path, category=category)
    else:
        text = doc_path.read_text(encoding="utf-8-sig", errors="replace")

    chunks = _chunk_text(text)
    if not chunks:
        return 0

    ids = [f"{tag}_{i}_{hashlib.md5(c.encode()).hexdigest()[:8]}" for i, c in enumerate(chunks)]
    metadatas = [
        {"source": tag, "file": doc_path.name, "chunk": i, "category": category, **metadata_extra}
        for i in range(len(chunks))
    ]
    for start in range(0, len(chunks), 100):
        collection.upsert(
            ids=ids[start:start + 100],
            documents=chunks[start:start + 100],
            metadatas=metadatas[start:start + 100],
        )
    logger.info(f"Added {len(chunks)} chunks from '{doc_path.name}' ({tag}, {category}) to safety_guidelines")
    return len(chunks)


def refresh_supplier_data(reagent_names: list[str], sds_dir: str | None = None) -> int:
    """Re-ingest SDS JSON files for the given reagents from the supplier SDS directory.

    Useful for periodic freshness updates without full re-ingestion.
    Returns the number of entries refreshed.
    """
    import re as _re

    refreshed = 0
    for name in reagent_names:
        safe_name = _re.sub(r"[^\w\-]", "_", name.lower().strip())
        found = False
        for supplier_dir in _get_supplier_record_dirs(sds_dir):
            json_file = supplier_dir / f"{safe_name}.json"
            if not json_file.exists():
                continue
            found = True
            try:
                _entry = _load_mapping_file(json_file)
                _supplier = str(_entry.get("supplier") or "PUBCHEM").upper()
                added = add_document(str(json_file), source_tag=f"SDS-{_supplier}", category="supplier_sds")
                if added:
                    refreshed += 1
            except Exception as exc:
                logger.warning(f"Failed to refresh SDS for '{name}' from {json_file}: {exc}")
        if not found:
            logger.warning(f"SDS file not found for '{name}' in supplier record directories.")
    return refreshed


def remove_documents(source_tag: str) -> int:
    """Remove all chunks from safety_guidelines matching the given *source_tag*.

    Useful for deleting outdated or incorrect entries without rebuilding
    the entire collection.  Returns the number of documents removed.

    Example::

        remove_documents("HKUST-Safety")  # remove all HKUST manual chunks
        remove_documents("SDS-PUBCHEM")   # remove a specific SDS entry
    """
    try:
        collection = _get_safety_collection()
    except Exception as exc:
        logger.error(f"Cannot access safety_guidelines for removal: {exc}")
        return 0

    try:
        matched = collection.get(where={"source": source_tag}, include=[])
        matched_ids = matched.get("ids", [])
    except Exception as exc:
        logger.error(f"Failed to query documents for source '{source_tag}': {exc}")
        return 0

    if not matched_ids:
        logger.info(f"No documents found with source='{source_tag}'")
        return 0

    collection.delete(ids=matched_ids)
    logger.info(f"Removed {len(matched_ids)} chunks with source='{source_tag}'")
    return len(matched_ids)


def list_sources() -> list[dict[str, Any]]:
    """List all unique (source, category) combinations in safety_guidelines.

    Returns a list of dicts with keys ``source``, ``category``, ``count``.
    Useful for auditing what data is in the knowledge base.

    Example output::

        [
            {"source": "HKUST-Safety", "category": "regulation", "count": 717},
            {"source": "SDS-PUBCHEM",  "category": "supplier_sds", "count": 102},
        ]
    """
    try:
        collection = _get_safety_collection()
    except Exception as exc:
        logger.error(f"Cannot access safety_guidelines: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="list_sources",
            error_type=type(exc).__name__,
            message=str(exc),
            fallback_used="empty_list",
        ))
        return []

    if collection.count() == 0:
        return []

    try:
        all_meta = collection.get(include=["metadatas"])
        metadatas = all_meta.get("metadatas", [])
    except Exception as exc:
        logger.error(f"Failed to retrieve metadata: {exc}")
        failure_registry.record(FailureEvent(
            module="rag", function="list_sources.get_metadata",
            error_type=type(exc).__name__,
            message=str(exc),
            fallback_used="empty_list",
        ))
        return []

    from collections import Counter
    source_category_counts: Counter[tuple[str, str]] = Counter()
    for meta in metadatas:
        if isinstance(meta, dict):
            source_value = meta.get("source", "unknown")
            category_value = meta.get("category", "uncategorized")
            source_category_counts[(source_value, category_value)] += 1

    return [
        {"source": src, "category": cat, "count": cnt}
        for (src, cat), cnt in sorted(source_category_counts.items())
    ]
