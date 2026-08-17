import pytest
import multiprocessing
import sys
import types
from pathlib import Path
from unittest.mock import patch, MagicMock


# Always test the checkout that owns this test suite.  A stale editable install
# elsewhere on the machine must not shadow the current repository's ``src``.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = str(PROJECT_ROOT / "src")
if SOURCE_ROOT in sys.path:
    sys.path.remove(SOURCE_ROOT)
sys.path.insert(0, SOURCE_ROOT)

# Phase 3.12 Compatibility: Set multiprocessing start method to 'spawn'
# This avoids issues with fork() in multi-threaded environments (like pytest with certain plugins)
try:
    if multiprocessing.get_start_method(allow_none=True) is None:
        multiprocessing.set_start_method("spawn")
except (RuntimeError, AttributeError):
    pass


@pytest.fixture(scope="session", autouse=True)
def isolated_cost_tracker(tmp_path_factory):
    """Keep the suite away from the developer's persisted spend.

    ``CostTracker`` is a process-wide singleton that restores its running total
    from ``.chemconsensus_costs.json``. That file is gitignored local state, so
    on any machine that has actually run the system the balance exceeds the
    default budget and the wall trips inside an ordinary LLM call — turning
    unrelated tests red for a reason that has nothing to do with the code.
    """
    from chemconsensus.telemetry import cost_tracker as tracker_module

    previous = tracker_module._global_tracker
    tracker_module._global_tracker = tracker_module.CostTracker(
        max_budget_usd=float("inf"),
        tracking_file=str(tmp_path_factory.mktemp("costs") / "costs.json"),
        enabled=False,
    )
    try:
        yield tracker_module._global_tracker
    finally:
        tracker_module._global_tracker = previous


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
        # Deliberately not patch.dict(sys.modules, ...): it snapshots the whole
        # mapping and restores it on exit, so every module first imported during
        # the test is un-imported afterwards. This fixture is auto-injected into
        # every non-integration test, so the blast radius is the entire suite.
        # `multiprocessing.heap` is the one that bites: the package attribute
        # survives while the sys.modules entry does not, so the next import
        # builds a second module object and pickling a multiprocessing Value
        # fails with "Can't pickle <class 'multiprocessing.heap.BufferWrapper'>:
        # it's not the same object as multiprocessing.heap.BufferWrapper".
        # Insert the stub and remove only that key.
        sys.modules["chromadb"] = chromadb_stub
        try:
            yield
        finally:
            if sys.modules.get("chromadb") is chromadb_stub:
                del sys.modules["chromadb"]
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
