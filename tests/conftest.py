import pytest
import multiprocessing
import sys
from unittest.mock import patch, MagicMock

# Phase 3.12 Compatibility: Set multiprocessing start method to 'spawn'
# This avoids issues with fork() in multi-threaded environments (like pytest with certain plugins)
try:
    if multiprocessing.get_start_method(allow_none=True) is None:
        multiprocessing.set_start_method("spawn")
except (RuntimeError, AttributeError):
    pass

@pytest.fixture(autouse=True)
def mock_rag_search():
    """Globally mock RAG search to prevent networking/model-loading during tests."""
    with patch("chemconsensus.tools.rag.search_manuals", return_value=[]):
        yield

@pytest.fixture(autouse=True)
def mock_chroma_client():
    """Globally mock ChromaDB client to prevent persistence issues in CI."""
    with patch("chromadb.PersistentClient", return_value=MagicMock()):
        yield
