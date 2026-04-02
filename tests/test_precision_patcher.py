"""Tests for Pattern 5: Semantic File Patching."""

from __future__ import annotations

import json

import pytest

from chemconsensus.tools.precision_patcher import PrecisionPatcher


@pytest.fixture
def patcher():
    return PrecisionPatcher()


class TestPatchJson:
    def test_simple_key_edit(self, patcher, tmp_path):
        f = tmp_path / "config.json"
        f.write_text(json.dumps({"physics": {"exotherm_limit_c": 300}}, indent=2))

        result = patcher.patch_json(f, "physics.exotherm_limit_c", 280)
        assert result.success
        assert result.changes_made == 1
        assert json.loads(f.read_text())["physics"]["exotherm_limit_c"] == 280

    def test_nested_key_edit(self, patcher, tmp_path):
        f = tmp_path / "deep.json"
        f.write_text(json.dumps({"a": {"b": {"c": 1}}}, indent=2))

        result = patcher.patch_json(f, "a.b.c", 99)
        assert result.success
        assert json.loads(f.read_text())["a"]["b"]["c"] == 99

    def test_missing_key_fails(self, patcher, tmp_path):
        f = tmp_path / "config.json"
        f.write_text(json.dumps({"physics": {}}, indent=2))

        result = patcher.patch_json(f, "physics.nonexistent.key", 42)
        assert not result.success

    def test_no_change_detected(self, patcher, tmp_path):
        f = tmp_path / "same.json"
        # Write with trailing newline to match json.dumps output format
        f.write_text(json.dumps({"key": "value"}, indent=2) + "\n")

        result = patcher.patch_json(f, "key", "value")
        assert result.success
        assert result.changes_made == 0


class TestPatchText:
    def test_exact_match(self, patcher, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("Hello World\nLine 2\nLine 3\n")

        result = patcher.patch_text(f, "Line 2", "Modified Line")
        assert result.success
        assert result.changes_made == 1
        assert "Modified Line" in f.read_text()

    def test_not_found(self, patcher, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("Hello World\n")

        result = patcher.patch_text(f, "Nonexistent", "Replacement")
        assert not result.success
        assert "not found" in result.error

    def test_ambiguous_match_rejected(self, patcher, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("foo bar\nfoo baz\n")

        result = patcher.patch_text(f, "foo", "qux")
        assert not result.success
        assert "Ambiguous" in result.error

    def test_curly_quote_normalization(self, patcher, tmp_path):
        f = tmp_path / "quotes.txt"
        # File has straight quotes
        f.write_text('She said "hello"\n')

        # Search with curly quotes
        result = patcher.patch_text(f, 'She said \u201chello\u201d', 'She said "hi"')
        assert result.success

    def test_fuzzy_disabled(self, patcher, tmp_path):
        f = tmp_path / "quotes.txt"
        f.write_text('She said "hello"\n')

        result = patcher.patch_text(f, 'She said \u201chello\u201d', 'She said "hi"', fuzzy=False)
        assert not result.success


class TestPatchYaml:
    def test_simple_yaml_edit(self, patcher, tmp_path):
        f = tmp_path / "config.yaml"
        f.write_text("physics:\n  temperature: 300\n  pressure: 1.0\n")

        result = patcher.patch_yaml(f, "physics.temperature", 350)
        assert result.success

        import yaml
        data = yaml.safe_load(f.read_text())
        assert data["physics"]["temperature"] == 350

    def test_yaml_creates_missing_keys(self, patcher, tmp_path):
        f = tmp_path / "config.yaml"
        f.write_text("physics:\n  temperature: 300\n")

        result = patcher.patch_yaml(f, "physics.new_key", "new_value")
        assert result.success

        import yaml
        data = yaml.safe_load(f.read_text())
        assert data["physics"]["new_key"] == "new_value"
