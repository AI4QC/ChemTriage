import pytest
import multiprocessing
import sys
import types
from unittest.mock import patch, MagicMock

# Phase 3.12 Compatibility: Set multiprocessing start method to 'spawn'
# This avoids issues with fork() in multi-threaded environments (like pytest with certain plugins)
try:
    if multiprocessing.get_start_method(allow_none=True) is None:
        multiprocessing.set_start_method("spawn")
except (RuntimeError, AttributeError):
    pass


@pytest.fixture
def mock_rag_search():
    """Mock RAG search to prevent networking/model-loading during unit tests."""
    with patch("chemconsensus.tools.rag.search_manuals", return_value=[]):
        yield


@pytest.fixture
def mock_chroma_client():
    """Mock ChromaDB client to prevent persistence issues in CI."""
    if "chromadb" not in sys.modules:
        chromadb_stub = types.ModuleType("chromadb")
        chromadb_stub.PersistentClient = MagicMock()
        with patch.dict(sys.modules, {"chromadb": chromadb_stub}):
            yield
        return
    with patch("chromadb.PersistentClient", return_value=MagicMock()):
        yield


def pytest_collection_modifyitems(config, items):
    """Auto-inject RAG/Chroma mocks for tests not marked as integration or rag_live."""
    for item in items:
        if "integration" not in item.keywords and "rag_live" not in item.keywords:
            if "mock_rag_search" not in item.fixturenames:
                item.fixturenames.append("mock_rag_search")
            if "mock_chroma_client" not in item.fixturenames:
                item.fixturenames.append("mock_chroma_client")
