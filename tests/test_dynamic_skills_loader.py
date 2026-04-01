import tempfile
import textwrap
from pathlib import Path
from unittest import mock

import pytest

from chemconsensus.skills.loader import load_crawler_plugins
from chemconsensus.tools.supplier_adapters import get_supplier_adapter, get_supplier_canonical_name


@pytest.fixture
def mock_plugins_dir(monkeypatch):
    """Create a temporary directory simulating the workspace root and plugins dir."""
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_root = Path(temp_dir)
        plugins_dir = temp_root / "plugins" / "crawlers"
        plugins_dir.mkdir(parents=True)

        # Mock the config's dir to just be this absolute path.
        # pathlib.Path(root) / absolute_path will just evaluate to absolute_path.
        class MockConfig:
            plugins_crawlers_dir = str(plugins_dir)
            
        # Patch Config inside loader to return our MockConfig instance
        monkeypatch.setattr("chemconsensus.skills.loader.Config", MockConfig)
        
        # Write a mock markdown skill
        mock_file = plugins_dir / "mock_test_supplier.md"
        mock_file.write_text(
            textwrap.dedent(
                """\
                ---
                supplier: mock-test-supplier
                domains:
                  - mocktest.com
                  - mt.org
                model: my-custom-model
                ---
                Extract mock information.
                """
            ),
            encoding="utf-8"
        )
        
        yield mock_file


def test_dynamic_loader_registers_valid_plugin(mock_plugins_dir):
    """Test that a valid Markdown plugin parses correctly and registers."""
    
    # Run the loader
    load_crawler_plugins()
    
    # Assert registration
    canonical = get_supplier_canonical_name("mock-test-supplier")
    assert canonical == "mock-test-supplier"
    
    adapter = get_supplier_adapter("mock-test-supplier")
    assert adapter is not None
    assert getattr(adapter, "supplier") == "mock-test-supplier"
    assert "mocktest.com" in getattr(adapter, "domains")
    assert "mt.org" in getattr(adapter, "domains")
    
    # Verify prompt body was captured
    assert getattr(adapter, "_prompt_body", "") == "Extract mock information."
    
    # Verify model override
    assert getattr(adapter, "_model_override", "") == "my-custom-model"


@mock.patch("chemconsensus.skills.loader.llm_parse_supplier_html")
def test_dynamic_adapter_parse_html(mock_parse, mock_plugins_dir):
    """Test that the generated Dynamic Adapter constructs the merged prompt correctly."""
    mock_parse.return_value = {"product_title": "Mock Title"}
    
    load_crawler_plugins()
    adapter = get_supplier_adapter("mock-test-supplier")
    
    html_sample = "<html><body>Price 100</body></html>"
    result = adapter.parse_html(html_sample, product_url="http://mocktest.com/product/123")
    
    # Verify LLM was called with the combined excerpt
    assert mock_parse.called
    kwargs = mock_parse.call_args[1]
    
    assert kwargs["supplier"] == "mock-test-supplier"
    assert kwargs["model"] == "my-custom-model"
    assert "### DYNAMIC SKILL INSTRUCTIONS ###" in kwargs["html_excerpt"]
    assert "Extract mock information." in kwargs["html_excerpt"]
    assert "<html><body>Price 100</body></html>" in kwargs["html_excerpt"]
    
    assert result == {"product_title": "Mock Title"}
