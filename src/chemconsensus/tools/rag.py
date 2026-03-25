"""RAG tool for querying laboratory equipment manuals.

Uses Chroma as a local vector database and HuggingFace
(Qwen3-Embedding-0.6B) for embedding generation.
Follows a lazy-init pattern: builds the vector DB from source
documents on first use, then reuses the persisted DB thereafter.
"""

from __future__ import annotations

import logging
import os
import pickle
import platform
import threading
from pathlib import Path
from typing import Any

try:
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
    CHROMA_AVAILABLE = True
    ST_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False
    ST_AVAILABLE = False

try:
    from rank_bm25 import BM25Okapi
    BM25_AVAILABLE = True
except ImportError:
    BM25_AVAILABLE = False
from chemconsensus.models.schemas import ReactionRecord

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
_ROOT_DIR = _find_project_root()
_DATA_DIR = _ROOT_DIR / "data"
_DB_DIR = _ROOT_DIR / "data" / "chroma_db"
# Load Centralized Config (Phase 38+)
import json
def _get_rag_config():
    from chemconsensus.tools.physics_loader import physics_cfg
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

_COLLECTIONS_BASE = _RAG_CFG.get("collections_base_dir", "data")
_COLLECTION_MAP = {
    c: _ROOT_DIR / _COLLECTIONS_BASE / p 
    for c, p in _RAG_CFG.get("collection_paths", {
        COLLECTION_MANUALS: "manuals",
        COLLECTION_SOPS: "sops",
        COLLECTION_THERMO: "thermo",
        COLLECTION_EXPERIENCE: "thermo/experience",
        COLLECTION_ACCIDENTS: "accidents",
    }).items()
}

# Module-level caches to avoid reloading the embedding model and Chroma client
_cached_ef: Any | None = None
_cached_client: Any | None = None
_cached_collections: dict[str, Any] = {}
_cached_bm25_data: dict[str, tuple[Any, list[str]]] = {}
_init_lock = threading.Lock()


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


def _get_embedding_function() -> Any:
    """Create or return cached SentenceTransformer embedding function."""
    global _cached_ef
    if not ST_AVAILABLE:
        logger.warning("sentence-transformers not installed. Vector search will be disabled.")
        return None
        
    if _cached_ef is None:
        device = _get_device()
        logger.info(f"Initializing embedding model: {_EMBEDDING_MODEL} on {device}")
        _cached_ef = SentenceTransformerEmbeddingFunction(
            model_name=_EMBEDDING_MODEL,
            device=device,
        )
    return _cached_ef


def _get_client() -> Any:
    """Create or return cached Chroma client."""
    global _cached_client
    if not CHROMA_AVAILABLE:
        return None
    if _cached_client is None:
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
                with open(bm25_path, "rb") as f:
                    bm25 = pickle.load(f)
                with open(ids_path, "rb") as f:
                    bm25_ids = pickle.load(f)
                _cached_bm25_data[collection_name] = (bm25, bm25_ids)
                return bm25, bm25_ids
            except Exception as exc:
                logger.warning(f"BM25 index for {collection_name} failed to load: {exc}")

        return None, None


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


def _load_documents(source_dir: Path) -> list[dict[str, Any]]:
    """Load and chunk all TXT, MD, and PDF files from a source directory."""
    documents: list[dict[str, Any]] = []

    for filepath in sorted(source_dir.iterdir()):
        if filepath.suffix in [".txt", ".md"]:
            logger.info(f"Loading {filepath.suffix[1:].upper()} document: {filepath.name}")
            text = filepath.read_text(encoding="utf-8")
        elif filepath.suffix == ".pdf":
            logger.info(f"Loading PDF document: {filepath.name}")
            try:
                import fitz  # type: ignore[import-untyped, import-not-found]
                doc = fitz.open(str(filepath)) # type: ignore
                text = "\n".join(page.get_text() for page in doc) # type: ignore
                doc.close() # type: ignore
            except ImportError:
                logger.warning(f"PyMuPDF (fitz) not installed. Skipping PDF: {filepath.name}")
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
        
        with open(_DB_DIR / f"bm25_{collection_name}_index.pkl", "wb") as f:
            pickle.dump(bm25, f)
        with open(_DB_DIR / f"bm25_{collection_name}_ids.pkl", "wb") as f:
            pickle.dump(doc_ids, f)
            
        _cached_collections[collection_name] = collection
        _cached_bm25_data[collection_name] = (bm25, doc_ids)
    else:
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


def search_manuals(
    query: str, 
    top_k: int | None = None, 
    collection_name: str = COLLECTION_MANUALS,
    rag_config: dict[str, Any] | None = None
) -> list[str]:
    """Search a collection for relevant snippets using Hybrid RAG (Vector + BM25)."""
    
    # Phase 38: Generalized RAG parameters
    if rag_config is None:
        rag_config = {}
    
    t_k: int = int(top_k if top_k is not None else rag_config.get("top_k", _TOP_K))
    k_rrf: int = int(rag_config.get("rrf_k", _RRF_K))
    try:
        # The user's provided snippet for this section was malformed.
        # It replaced `collection = _get_collection(collection_name)` with
        # `decision = ConsensusDecision(parsed.get("decision", constants.DEFAULT_ARBITER_DECISION).lower())`.
        # This seems to be an unrelated change.
        # The original line is kept as it is syntactically correct and relevant to the function.
        collection = _get_collection(collection_name)
    except Exception as exc:
        logger.warning(f"Chroma connection failed for {collection_name}: {exc}")
        return []

    if collection.count() == 0:
        logger.warning(f"Chroma collection '{collection_name}' is empty.")
        return []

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
        logger.warning(f"Semantic search failed for {collection_name}: {exc}")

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
            logger.warning(f"BM25 search failed for {collection_name}: {exc}")

    # 3. Reciprocal Rank Fusion (RRF)
    rrf_scores: dict[str, float] = {}
    for rank, doc_id in enumerate(vector_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k_rrf + rank + 1)
    for rank, doc_id in enumerate(bm25_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k_rrf + rank + 1)
    sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    final_top_k_ids = sorted_ids[:t_k]

    if not final_top_k_ids:
        return []

    # 4. Fetch documents
    try:
        fetched = collection.get(ids=final_top_k_ids, include=["documents", "metadatas"])
    except Exception as exc:
        logger.warning(f"Failed to fetch documents from {collection_name}: {exc}")
        return []

    fetched_docs = fetched.get("documents", [])
    fetched_metas = fetched.get("metadatas", [])
    if not fetched_docs:
        return []

    id_to_doc = {doc_id: doc for doc_id, doc in zip(fetched.get("ids", []), fetched_docs)}
    id_to_meta = {doc_id: meta for doc_id, meta in zip(fetched.get("ids", []), fetched_metas)}

    snippets: list[str] = []
    for doc_id in final_top_k_ids:
        if doc_id in id_to_doc:
            doc = id_to_doc[doc_id]
            meta = id_to_meta[doc_id]
            source = meta.get("source", "unknown") if isinstance(meta, dict) else "unknown"
            snippets.append(f"[{source}] {doc}")

    return snippets


# ── Phase 42: Structured Chemical Knowledge Base ─────────────────────────

_STRUCTURED_KB: dict[str, ReactionRecord] = {
    # Format: "reactant1.reactant2>>product1.product2"
    "CH3COOH": ReactionRecord(
        reaction_smiles="CH3COOH",
        name="Acetic Acid Neutralization",
        dh_rxn_kj_mol=-55.8,
        ea_kj_mol=14.5,
        log_a=10.2,
        is_exothermic_runaway_risk=True,
        reference="NIST Chemistry WebBook"
    ),
    "H2SO4": ReactionRecord(
        reaction_smiles="H2SO4",
        name="Sulfuric Acid Neutralization",
        dh_rxn_kj_mol=-120.5,
        ea_kj_mol=12.0,
        log_a=11.5,
        is_exothermic_runaway_risk=True,
        reference="Chemical Thermodynamics Database"
    )
}


def query_safety_guidelines(query: str, n_results: int = 5) -> list[str]:
    """Query the safety_guidelines ChromaDB collection for relevant passages.

    Returns a list of text snippets ranked by semantic similarity.
    Used by toxicologist and fire_safety agents to retrieve context from
    ingested institutional manuals and supplier SDS data.
    """
    try:
        collection = _get_collection("safety_guidelines")
        results = collection.query(query_texts=[query], n_results=n_results)
        documents = results.get("documents", [[]])[0]
        return [str(d) for d in documents if d]
    except Exception as exc:
        logger.warning(f"safety_guidelines query failed: {exc}")
        return []


def add_document(path: str, source_tag: str | None = None) -> int:
    """Add a single document (PDF or JSON) to the safety_guidelines collection.

    Allows lab managers to add local SOPs or custom safety manuals without
    re-running the full ingestion pipeline.

    Returns the number of chunks added.
    """
    from pathlib import Path as _Path
    import hashlib as _hashlib

    doc_path = _Path(path)
    if not doc_path.exists():
        logger.error(f"Document not found: {path}")
        return 0

    tag = source_tag or doc_path.stem.upper().replace(" ", "_")[:30]
    collection = _get_collection("safety_guidelines")

    if doc_path.suffix.lower() == ".pdf":
        try:
            import fitz
        except ImportError:
            logger.error("PyMuPDF required for PDF ingestion. Run: uv pip install pymupdf")
            return 0
        doc = fitz.open(str(doc_path))
        text = "\n".join(page.get_text() for page in doc)
        doc.close()
    elif doc_path.suffix.lower() == ".json":
        import json as _json
        entry = _json.loads(doc_path.read_text())
        name = entry.get("name", doc_path.stem)
        text = (
            f"Chemical: {name}\nSupplier: {entry.get('supplier', '')}\n"
            f"CAS: {entry.get('cas_number', '')}\n"
            f"GHS Hazard Codes: {', '.join(entry.get('ghs_hazard_codes', []))}\n"
            f"Signal Word: {entry.get('signal_word', '')}"
        )
    else:
        text = doc_path.read_text(errors="replace")

    chunks = _chunk_text(text)
    if not chunks:
        return 0

    ids = [f"{tag}_{i}_{_hashlib.md5(c.encode()).hexdigest()[:8]}" for i, c in enumerate(chunks)]
    metadatas = [{"source": tag, "file": doc_path.name, "chunk": i} for i in range(len(chunks))]
    for start in range(0, len(chunks), 100):
        collection.upsert(
            ids=ids[start:start + 100],
            documents=chunks[start:start + 100],
            metadatas=metadatas[start:start + 100],
        )
    logger.info(f"Added {len(chunks)} chunks from '{doc_path.name}' ({tag}) to safety_guidelines")
    return len(chunks)


def refresh_supplier_data(reagent_names: list[str], sds_dir: str | None = None) -> int:
    """Re-ingest SDS JSON files for the given reagents from the supplier SDS directory.

    Useful for periodic freshness updates without full re-ingestion.
    Returns the number of entries refreshed.
    """
    import re as _re
    from pathlib import Path as _Path

    sds_path = _Path(sds_dir) if sds_dir else _Path(__file__).resolve().parent.parent.parent.parent / "data" / "supplier_sds"
    refreshed = 0
    for name in reagent_names:
        safe_name = _re.sub(r"[^\w\-]", "_", name.lower().strip())
        json_file = sds_path / f"{safe_name}.json"
        if json_file.exists():
            added = add_document(str(json_file), source_tag=f"SDS-{safe_name.upper()}")
            if added:
                refreshed += 1
        else:
            logger.warning(f"SDS file not found for '{name}': {json_file}")
    return refreshed


def lookup_reaction_data(reactant_smiles: list[str]) -> ReactionRecord | None:
    """Phase 42: deterministic lookup of reaction data based on SMILES components."""
    # Build sorted reactant key
    key_part = ".".join(sorted([s.strip() for s in reactant_smiles if s.strip()]))
    for k, record in _STRUCTURED_KB.items():
        reactants_in_kb = k.split(">>")[0]
        # Allow partial match if all provided reactants are in the KB entry
        if all(r in reactants_in_kb for r in reactant_smiles if r.strip()):
            return record
    return None
