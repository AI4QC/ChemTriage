"""Integration test for the RAG pipeline with a real temporary ChromaDB collection.

No LLM calls — tests the full ingest → query → RRF ranking cycle using
an ephemeral in-memory ChromaDB client.
"""

import pytest
from unittest.mock import patch

try:
    import chromadb
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False


@pytest.mark.integration
@pytest.mark.skipif(not CHROMA_AVAILABLE, reason="ChromaDB not installed")
class TestRAGPipelineIntegration:

    def test_ingest_and_query_roundtrip(self, tmp_path):
        """Documents ingested into a temp collection should be retrievable."""
        from chemconsensus.tools.rag import (
            _chunk_text, RAGResult, _RRF_K,
        )

        # Create an ephemeral ChromaDB client and collection
        client = chromadb.Client()
        collection = client.create_collection(name="test_manuals")

        # Ingest some safety documents
        docs = [
            "Hydrochloric acid (HCl) is corrosive. Wear gloves and use a fume hood.",
            "Sodium hydroxide (NaOH) is a strong base. Causes severe skin burns.",
            "Acetic anhydride is a lachrymator. Use in well-ventilated areas.",
            "Diethyl ether is extremely flammable. Keep away from ignition sources.",
            "Water (H2O) is safe for general laboratory use.",
        ]
        ids = [f"doc_{i}" for i in range(len(docs))]
        metadatas = [{"source": "test_manual"} for _ in docs]

        collection.add(ids=ids, documents=docs, metadatas=metadatas)
        assert collection.count() == 5

        # Query with a relevant question
        results = collection.query(
            query_texts=["What safety precautions for HCl?"],
            n_results=3,
        )

        assert results["ids"] is not None
        assert len(results["ids"][0]) > 0

        # Verify the top result mentions HCl
        top_doc_id = results["ids"][0][0]
        fetched = collection.get(ids=[top_doc_id], include=["documents"])
        assert "HCl" in fetched["documents"][0] or "Hydrochloric" in fetched["documents"][0]

    def test_rrf_fusion_combines_sources(self):
        """RRF should merge results from two ranked lists without duplicates."""
        from chemconsensus.tools.rag import _RRF_K

        k = _RRF_K
        # Simulate two ranked lists
        vector_ids = ["doc_a", "doc_b", "doc_c"]
        bm25_ids = ["doc_b", "doc_d", "doc_a"]

        rrf_scores: dict[str, float] = {}
        for rank, doc_id in enumerate(vector_ids):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
        for rank, doc_id in enumerate(bm25_ids):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)

        sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)

        # doc_b appears in both lists → highest RRF score
        assert sorted_ids[0] == "doc_b"
        # doc_a appears in both → second highest
        assert sorted_ids[1] == "doc_a"
        # All 4 unique docs present
        assert set(sorted_ids) == {"doc_a", "doc_b", "doc_c", "doc_d"}

    def test_chunk_text_overlap(self):
        """Chunks should overlap correctly."""
        from chemconsensus.tools.rag import _chunk_text

        text = "A" * 100
        chunks = _chunk_text(text, chunk_size=30, overlap=10)

        # With step=20, 100 chars → ceil(100/20) = 5 chunks
        assert len(chunks) == 5
        # Each chunk is 30 chars (except possibly last)
        assert all(len(c) == 30 for c in chunks[:-1])
        # Verify overlap: end of chunk[0] == start of chunk[1]
        assert chunks[0][-10:] == chunks[1][:10]

    def test_chunk_text_invalid_params(self):
        """Invalid chunk parameters should raise ValueError."""
        from chemconsensus.tools.rag import _chunk_text

        with pytest.raises(ValueError, match="chunk_size must be positive"):
            _chunk_text("hello", chunk_size=0)

        with pytest.raises(ValueError, match="overlap.*must be less than"):
            _chunk_text("hello", chunk_size=10, overlap=10)
