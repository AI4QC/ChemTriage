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
    for _ in range(constants.RAG_MAX_WALK_DEPTH):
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
    from chemconsensus.tools.physics_loader import physics_cfg
    return physics_cfg.config.get("rag_parameters", {})

_RAG_CFG = _get_rag_config()

_EMBEDDING_MODEL = _RAG_CFG.get("embedding_model", constants.DEFAULT_EMBEDDING_MODEL)
_CHUNK_SIZE = _RAG_CFG.get("chunk_size", constants.DEFAULT_RAG_CHUNK_SIZE)
_CHUNK_OVERLAP = _RAG_CFG.get("chunk_overlap", constants.DEFAULT_RAG_CHUNK_OVERLAP)
_TOP_K = _RAG_CFG.get("top_k", constants.DEFAULT_RAG_TOP_K)
_RRF_K = _RAG_CFG.get("rrf_k", constants.DEFAULT_RAG_RRF_K)

COLLECTION_MANUALS = constants.COLLECTION_NAME_MANUALS
COLLECTION_SOPS = constants.COLLECTION_NAME_SOPS
COLLECTION_THERMO = constants.COLLECTION_NAME_THERMO
COLLECTION_EXPERIENCE = constants.COLLECTION_NAME_EXPERIENCE
COLLECTION_ACCIDENTS = constants.COLLECTION_NAME_ACCIDENTS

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
        logger.info(constants.RAG_LOG_EMBED_INIT.format(model=_EMBEDDING_MODEL, device=device))
        _cached_ef = SentenceTransformerEmbeddingFunction(
            model_name=_EMBEDDING_MODEL,
            device=device,
        )
    return _cached_ef


def _get_client() -> chromadb.PersistentClient:
    """Create or return cached Chroma client."""
    global _cached_client
    if _cached_client is None:
        _DB_DIR.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)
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
                logger.warning(constants.RAG_WARN_BM25_FAIL.format(name=collection_name, exc=exc))

        return None, None


def _chunk_text(text: str, chunk_size: int = _CHUNK_SIZE, overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping chunks by character count."""
    chunks: list[str] = []
    start = constants.ZERO_INT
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
        if filepath.suffix in constants.RAG_TEXT_EXTENSIONS:
            logger.info(constants.RAG_LOG_LOAD.format(type=filepath.suffix[constants.UNIT_INT:].upper(), name=filepath.name))
            text = filepath.read_text(encoding="utf-8")
        elif filepath.suffix == constants.RAG_PDF_EXTENSION:
            logger.info(constants.RAG_LOG_PDF_LOAD.format(name=filepath.name))
            try:
                import fitz  # type: ignore[import-untyped, import-not-found]
                doc = fitz.open(str(filepath)) # type: ignore
                text = "\n".join(page.get_text() for page in doc) # type: ignore
                doc.close() # type: ignore
            except ImportError:
                logger.warning(constants.RAG_WARN_PDF_MISSING_LIB.format(name=filepath.name))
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

    logger.info(constants.RAG_LOG_CHUNKS_LOADED.format(count=len(documents), path=source_dir))
    return documents


def rebuild_database(collection_name: str = COLLECTION_MANUALS) -> chromadb.Collection:
    """Force rebuild a specific Chroma vector database from source documents."""
    _DB_DIR.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)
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
        logger.warning(constants.RAG_WARN_DOCS_MISSING.format(path=source_dir))
        return collection

    collection.add(
        ids=[d["id"] for d in documents],
        documents=[d["text"] for d in documents],
        metadatas=[d["metadata"] for d in documents],
    )
    
    logger.info(constants.RAG_LOG_BM25_BUILD.format(name=collection_name))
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
            if collection.count() > constants.RAG_COLLECTION_EMPTY:
                _cached_collections[collection_name] = collection
                return collection
        except Exception:
            pass

        logger.info(constants.RAG_LOG_COLLECTION_BUILD.format(name=collection_name))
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
        logger.warning(constants.RAG_WARN_CHROMA_FAIL.format(name=collection_name, exc=exc))
        return []

    if collection.count() == constants.ZERO_INT:
        logger.warning(constants.RAG_WARN_CHROMA_EMPTY.format(name=collection_name))
        return []

    # 1. Semantic (Vector) Search
    vector_results_ids = []
    try:
        results = collection.query(
            query_texts=[query],
            n_results=t_k * constants.LITERAL_TWO
        )
        if results and "ids" in results and results["ids"]:
            vector_results_ids = results["ids"][0]
    except Exception as exc:
        logger.warning(constants.RAG_WARN_VECTOR_FAIL.format(name=collection_name, exc=exc))

    # 2. Keyword (BM25) Search
    bm25_results_ids = []
    bm25, bm25_ids = _get_bm25(collection_name)
    if bm25 and bm25_ids:
        try:
            tokenized_query = query.lower().split()
            scores = bm25.get_scores(tokenized_query)
            top_n = sorted(range(len(scores)), key=lambda i: scores[i], reverse=constants.LITERAL_TRUE)[:t_k * constants.LITERAL_TWO]
            bm25_results_ids = [bm25_ids[i] for i in top_n if scores[i] > constants.ZERO_FLOAT]
        except Exception as exc:
            logger.warning(constants.RAG_WARN_BM25_SEARCH_FAIL.format(name=collection_name, exc=exc))

    # 3. Reciprocal Rank Fusion (RRF)
    rrf_scores: dict[str, float] = {}
    for rank, doc_id in enumerate(vector_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, constants.ZERO_FLOAT) + constants.UNIT_FLOAT / (k_rrf + rank + constants.UNIT_INT)
    for rank, doc_id in enumerate(bm25_results_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, constants.ZERO_FLOAT) + constants.UNIT_FLOAT / (k_rrf + rank + constants.UNIT_INT)

    sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=constants.LITERAL_TRUE)
    final_top_k_ids = sorted_ids[:t_k]

    if not final_top_k_ids:
        return []

    # 4. Fetch documents
    try:
        fetched = collection.get(ids=final_top_k_ids, include=["documents", "metadatas"])
    except Exception as exc:
        logger.warning(constants.RAG_WARN_DOC_FETCH_FAIL.format(name=collection_name, exc=exc))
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
            snippets.append(constants.RAG_SOURCE_TEMPLATE.format(source=source, doc=doc))

    return snippets


# ── Phase 42: Structured Chemical Knowledge Base ─────────────────────────

_STRUCTURED_KB: dict[str, ReactionRecord] = {
    # Format: "reactant1.reactant2>>product1.product2"
    constants.RAG_KB_SMILES_ACETIC: ReactionRecord(
        reaction_smiles=constants.RAG_KB_SMILES_ACETIC,
        name=constants.RAG_KB_SMILES_ACETIC,
        dh_rxn_kj_mol=constants.RAG_DH_NEUTRALIZATION_ACETIC,
        ea_kj_mol=constants.RAG_EA_NEUTRALIZATION_ACETIC,
        log_a=constants.RAG_LOG_A_NEUTRALIZATION_ACETIC,
        is_exothermic_runaway_risk=constants.LITERAL_TRUE,
        reference=constants.RAG_KB_REF_NIST
    ),
    constants.RAG_KB_SMILES_SULFURIC: ReactionRecord(
        reaction_smiles=constants.RAG_KB_SMILES_SULFURIC,
        name=constants.RAG_KB_SMILES_SULFURIC,
        dh_rxn_kj_mol=constants.RAG_DH_NEUTRALIZATION_SULFURIC,
        ea_kj_mol=constants.RAG_EA_NEUTRALIZATION_SULFURIC,
        log_a=constants.RAG_LOG_A_NEUTRALIZATION_SULFURIC,
        is_exothermic_runaway_risk=constants.LITERAL_TRUE,
        reference=constants.RAG_KB_REF_THERMO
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
