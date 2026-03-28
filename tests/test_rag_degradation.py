"""Tests for RAG pipeline degradation and RAGResult confidence scoring."""

import pytest
from unittest.mock import MagicMock, patch
from chemconsensus.tools.rag import RAGResult, search_manuals, _MAX_QUERY_LEN, _MIN_QUERY_LEN


class TestRAGResult:
    def test_empty_result_is_falsy(self):
        result = RAGResult()
        assert not result
        assert len(result) == 0
        assert list(result) == []

    def test_populated_result_is_truthy(self):
        result = RAGResult(snippets=["hello", "world"], confidence=0.9)
        assert result
        assert len(result) == 2
        assert result[0] == "hello"
        assert result[1] == "world"

    def test_iteration(self):
        result = RAGResult(snippets=["a", "b", "c"])
        collected = [s for s in result]
        assert collected == ["a", "b", "c"]

    def test_slicing(self):
        result = RAGResult(snippets=["a", "b", "c"])
        assert result[1:] == ["b", "c"]

    def test_confidence_range(self):
        result = RAGResult(confidence=0.95)
        assert 0.0 <= result.confidence <= 1.0

    def test_degraded_flag(self):
        result = RAGResult(snippets=["x"], degraded=True)
        assert result.degraded
        assert result  # still truthy with snippets


class TestSearchManualsValidation:
    @patch("chemconsensus.tools.rag._get_collection")
    def test_empty_query_returns_empty(self, mock_coll):
        result = search_manuals("")
        assert not result
        assert isinstance(result, RAGResult)
        mock_coll.assert_not_called()

    @patch("chemconsensus.tools.rag._get_collection")
    def test_short_query_returns_empty(self, mock_coll):
        result = search_manuals("ab")
        assert not result
        assert len(result) == 0
        mock_coll.assert_not_called()

    @patch("chemconsensus.tools.rag._get_collection")
    def test_long_query_truncated(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.count.return_value = 10
        mock_collection.query.return_value = {"ids": [["doc1"]], "documents": [["text"]]}
        mock_collection.get.return_value = {
            "ids": ["doc1"],
            "documents": ["text"],
            "metadatas": [{"source": "test"}],
        }
        mock_coll.return_value = mock_collection

        long_query = "x" * (_MAX_QUERY_LEN + 500)
        result = search_manuals(long_query)
        # Should not raise, should truncate
        assert isinstance(result, RAGResult)

    @patch("chemconsensus.tools.rag._get_collection")
    def test_chroma_failure_returns_degraded(self, mock_coll):
        mock_coll.side_effect = RuntimeError("Chroma unavailable")
        result = search_manuals("test query for safety")
        assert isinstance(result, RAGResult)
        assert result.degraded
        assert not result  # no snippets

    @patch("chemconsensus.tools.rag._get_collection")
    def test_empty_collection_returns_empty(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.count.return_value = 0
        mock_coll.return_value = mock_collection

        result = search_manuals("test query for safety")
        assert not result
        assert not result.degraded  # empty collection is not degradation

    @patch("chemconsensus.tools.rag._get_bm25", return_value=(None, None))
    @patch("chemconsensus.tools.rag._get_collection")
    def test_confidence_scoring(self, mock_coll, mock_bm25):
        mock_collection = MagicMock()
        mock_collection.count.return_value = 100
        mock_collection.query.return_value = {
            "ids": [["doc1", "doc2"]],
        }
        mock_collection.get.return_value = {
            "ids": ["doc1", "doc2"],
            "documents": ["safety text 1", "safety text 2"],
            "metadatas": [{"source": "manual"}, {"source": "sop"}],
        }
        mock_coll.return_value = mock_collection

        result = search_manuals("hydrochloric acid safety")
        assert isinstance(result, RAGResult)
        assert result.confidence > 0.0
        assert result.confidence <= 1.0
        assert len(result) == 2

    @patch("chemconsensus.tools.rag._get_collection")
    def test_semantic_failure_degrades_gracefully(self, mock_coll):
        mock_collection = MagicMock()
        mock_collection.count.return_value = 100
        mock_collection.query.side_effect = RuntimeError("Embedding model failed")
        mock_collection.get.return_value = {
            "ids": [], "documents": [], "metadatas": [],
        }
        mock_coll.return_value = mock_collection

        result = search_manuals("test query for safety")
        assert isinstance(result, RAGResult)
        # May be degraded depending on BM25 availability
