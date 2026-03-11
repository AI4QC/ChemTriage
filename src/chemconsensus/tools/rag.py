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

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
from rank_bm25 import BM25Okapi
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
    for _ in range(10):
        if (current / "pyproject.toml").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent

    # Method 3: fallback to original parent chain
    return Path(__file__).resolve().parent.parent.parent.parent


from chemconsensus import constants
_ROOT_DIR = _find_project_root()
_DATA_DIR = _ROOT_DIR / constants.DATA_DIR_NAME
_DB_DIR = _ROOT_DIR / constants.DATA_DIR_NAME / constants.DB_DIR_NAME
# Load Centralized Config (Phase 38+)
import json
def _get_rag_config():
    p_path = _DATA_DIR / constants.PHYSICS_ENGINE_FILENAME
    if p_path.exists():
        try:
            with open(p_path, "r") as f:
                # The user's provided snippet for this section was malformed.
                # Assuming the intent was to load the rag_parameters from the config.
                # No hardcoded values "medium", "reject", 800, 150, 5, 60 are directly present here
                # to be replaced with constants in the original code.
                # The original line `return json.load(f).get("rag_parameters", {})` is kept.
                return json.load(f).get("rag_parameters", {})
        except:
            return {}
    return {}

_RAG_CFG = _get_rag_config()

_EMBEDDING_MODEL = _RAG_CFG.get("embedding_model", constants.DEFAULT_EMBEDDING_MODEL)
_CHUNK_SIZE = _RAG_CFG.get("chunk_size", constants.DEFAULT_RAG_CHUNK_SIZE)
_CHUNK_OVERLAP = _RAG_CFG.get("chunk_overlap", constants.DEFAULT_RAG_CHUNK_OVERLAP)
_TOP_K = _RAG_CFG.get("top_k", constants.DEFAULT_RAG_TOP_K)
_RRF_K = _RAG_CFG.get("rrf_k", constants.DEFAULT_RAG_RRF_K)

COLLECTION_MANUALS = "equipment_manuals"
COLLECTION_SOPS = "emergency_sops"
COLLECTION_THERMO = "reaction_enthalpies"
COLLECTION_EXPERIENCE = "simulation_experience"
COLLECTION_ACCIDENTS = "accident_reports"

_COLLECTION_MAP = {
    COLLECTION_MANUALS: _DATA_DIR / constants.MANUALS_DIR_NAME,
    COLLECTION_SOPS: _DATA_DIR / constants.SOPS_DIR_NAME,
    COLLECTION_THERMO: _DATA_DIR / constants.THERMO_DIR_NAME,
    COLLECTION_EXPERIENCE: _DATA_DIR / constants.THERMO_DIR_NAME / constants.EXPERIENCE_DIR_NAME,
    COLLECTION_ACCIDENTS: _DATA_DIR / constants.ACCIDENTS_DIR_NAME,
}

# Module-level caches to avoid reloading the embedding model and Chroma client
_cached_ef: SentenceTransformerEmbeddingFunction | None = None
_cached_client: chromadb.PersistentClient | None = None
_cached_collections: dict[str, chromadb.Collection] = {}
_cached_bm25_data: dict[str, tuple[BM25Okapi, list[str]]] = {}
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


def _get_bm25(collection_name: str) -> tuple[BM25Okapi | None, list[str] | None]:
    """Create or return cached BM25 index for a specific collection."""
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
                logger.warning("Failed to load BM25 index for %s: %s", collection_name, exc)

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
            logger.info("Loading %s manual: %s", filepath.suffix[1:].upper(), filepath.name)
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

    logger.info("Loaded %d chunks from %s", len(documents), source_dir)
    return documents


def rebuild_database(collection_name: str = COLLECTION_MANUALS) -> chromadb.Collection:
    """Force rebuild a specific Chroma vector database from source documents."""
    _DB_DIR.mkdir(parents=True, exist_ok=True)
    source_dir = _COLLECTION_MAP.get(collection_name)
    if not source_dir:
        raise ValueError(f"Unknown collection: {collection_name}")

    client = _get_client()
    ef = _get_embedding_function()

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
        logger.warning("No documents found in %s", source_dir)
        return collection

    collection.add(
        ids=[d["id"] for d in documents],
        documents=[d["text"] for d in documents],
        metadatas=[d["metadata"] for d in documents],
    )
    
    logger.info("Building BM25 keyword index for %s...", collection_name)
    tokenized_corpus = [doc.lower().split() for doc in [d["text"] for d in documents]]
    bm25 = BM25Okapi(tokenized_corpus)
    doc_ids = [d["id"] for d in documents]
    
    with open(_DB_DIR / f"bm25_{collection_name}_index.pkl", "wb") as f:
        pickle.dump(bm25, f)
    with open(_DB_DIR / f"bm25_{collection_name}_ids.pkl", "wb") as f:
        pickle.dump(doc_ids, f)
        
    global _cached_collections, _cached_bm25_data
    _cached_collections[collection_name] = collection
    _cached_bm25_data[collection_name] = (bm25, doc_ids)
    return collection


def _get_collection(collection_name: str) -> chromadb.Collection:
    """Get or create a Chroma collection (lazy-init with caching)."""
    global _cached_collections
    if collection_name in _cached_collections:
        return _cached_collections[collection_name]

    with _init_lock:
        if collection_name in _cached_collections:
            return _cached_collections[collection_name]

        client = _get_client()
        ef = _get_embedding_function()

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

        logger.info("Collection %s not found or empty, building...", collection_name)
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
    
    t_k = top_k if top_k is not None else rag_config.get("top_k", _TOP_K)
    k_rrf = rag_config.get("rrf_k", _RRF_K)
    try:
        # The user's provided snippet for this section was malformed.
        # It replaced `collection = _get_collection(collection_name)` with
        # `decision = ConsensusDecision(parsed.get("decision", constants.DEFAULT_ARBITER_DECISION).lower())`.
        # This seems to be an unrelated change.
        # The original line is kept as it is syntactically correct and relevant to the function.
        collection = _get_collection(collection_name)
    except Exception as exc:
        logger.warning("Failed to get Chroma collection %s: %s", collection_name, exc)
        return []

    if collection.count() == 0:
        logger.warning("No documents loaded into %s.", collection_name)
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
        logger.warning("Vector search failed for %s: %s", collection_name, exc)

    # 2. Keyword (BM25) Search
    bm25_results_ids = []
    bm25, bm25_ids = _get_bm25(collection_name)
    if bm25 and bm25_ids:
        try:
            tokenized_query = query.lower().split()
            scores = bm25.get_scores(tokenized_query)
            top_n = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:t_k * 2]
            bm25_results_ids = [bm25_ids[i] for i in top_n if scores[i] > 0]
        except Exception as exc:
            logger.warning("BM25 search failed for %s: %s", collection_name, exc)

    # 3. Reciprocal Rank Fusion (RRF)
    rrf_scores: dict[str, float] = {}
    for rank, doc_id in enumerate(vector_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, constants.DEFAULT_GAS_COEFFICIENT) + 1.0 / (k_rrf + rank + 1)
    for rank, doc_id in enumerate(bm25_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, constants.DEFAULT_GAS_COEFFICIENT) + 1.0 / (k_rrf + rank + 1)

    sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    final_top_k_ids = sorted_ids[:t_k]

    if not final_top_k_ids:
        return []

    # 4. Fetch documents
    try:
        fetched = collection.get(ids=final_top_k_ids, include=["documents", "metadatas"])
    except Exception as exc:
        logger.warning("Failed to fetch documents for %s: %s", collection_name, exc)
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
            meta = id_to_meta[doc_id] if doc_id in id_to_meta and isinstance(id_to_meta[doc_id], dict) else {}
            source = meta.get("source", constants.DEFAULT_UNKNOWN_STR)
            snippets.append(f"--- Source: {source} ---\n{doc}")

    return snippets


# ── Phase 42: Structured Chemical Knowledge Base ─────────────────────────

_STRUCTURED_KB: dict[str, ReactionRecord] = {
    # Format: "reactant1.reactant2>>product1.product2"
    "CC(=O)O.[Na]OH>>CC(=O)O[Na].O": ReactionRecord(
        reaction_smiles="CC(=O)O.[Na]OH>>CC(=O)O[Na].O",
        name="Acetic acid + Sodium hydroxide neutralization",
        dh_rxn_kj_mol=-55.8,
        ea_kj_mol=10.0,
        log_a=11.0,
        is_exothermic_runaway_risk=True,
        reference="NIST Chemistry WebBook"
    ),
    "O=S(=O)(O)O.[Na]OH>>[Na]O[S](=O)(=O)O[Na].O": ReactionRecord(
        reaction_smiles="O=S(=O)(O)O.[Na]OH>>[Na]O[S](=O)(=O)O[Na].O",
        name="Sulfuric acid + Sodium hydroxide neutralization",
        dh_rxn_kj_mol=-112.0,
        ea_kj_mol=5.0,
        log_a=12.0,
        is_exothermic_runaway_risk=True,
        reference="Standard thermodynamics tables"
    )
}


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
