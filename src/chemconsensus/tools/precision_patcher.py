"""Semantic File Patching (P3-D).

Borrowed from AI assistant's ``FileEditTool/utils.ts``:
- Exact string matching with fuzzy fallback (quote normalization, whitespace)
- JSON/YAML path-based edits
- Conflict detection for ambiguous matches

Usage::

    patcher = PrecisionPatcher()
    result = patcher.patch_json(Path("config.json"), "$.physics.exotherm_limit_c", 280)
    result = patcher.patch_text(Path("adapter.py"), old_string="v1", new_string="v2")
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class PatchResult:
    """Result of a patch operation."""
    success: bool
    file_path: str
    changes_made: int
    old_hash: str
    new_hash: str
    error: str | None = None


class PrecisionPatcher:
    """Precision file editing with fuzzy matching.

    Supports:
    - JSON path edits (``patch_json``)
    - YAML path edits (``patch_yaml``)
    - Text substring replacement with fuzzy matching (``patch_text``)
    """

    def patch_json(self, file_path: Path, json_path: str, new_value: Any) -> PatchResult:
        """Edit a specific key in a JSON file by dotted path.

        Args:
            file_path: Path to the JSON file.
            json_path: Dot-separated path (e.g., "physics.exotherm_limit_c").
            new_value: The new value to set.
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            old_hash = _hash(content)
            data = json.loads(content)

            keys = json_path.strip("$.").split(".")
            target = data
            for key in keys[:-1]:
                if isinstance(target, dict):
                    target = target[key]
                elif isinstance(target, list) and key.isdigit():
                    target = target[int(key)]
                else:
                    return PatchResult(
                        success=False, file_path=str(file_path), changes_made=0,
                        old_hash=old_hash, new_hash=old_hash,
                        error=f"Cannot traverse path at '{key}': not a dict/list",
                    )

            final_key = keys[-1]
            if isinstance(target, dict):
                target[final_key] = new_value
            elif isinstance(target, list) and final_key.isdigit():
                target[int(final_key)] = new_value
            else:
                return PatchResult(
                    success=False, file_path=str(file_path), changes_made=0,
                    old_hash=old_hash, new_hash=old_hash,
                    error=f"Cannot set key '{final_key}' on {type(target).__name__}",
                )

            new_content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            new_hash = _hash(new_content)

            if old_hash == new_hash:
                return PatchResult(
                    success=True, file_path=str(file_path), changes_made=0,
                    old_hash=old_hash, new_hash=new_hash,
                )

            file_path.write_text(new_content, encoding="utf-8")
            return PatchResult(
                success=True, file_path=str(file_path), changes_made=1,
                old_hash=old_hash, new_hash=new_hash,
            )

        except Exception as exc:
            return PatchResult(
                success=False, file_path=str(file_path), changes_made=0,
                old_hash="", new_hash="",
                error=str(exc),
            )

    def patch_yaml(self, file_path: Path, yaml_path: str, new_value: Any) -> PatchResult:
        """Edit a specific key in a YAML file by dotted path."""
        try:
            import yaml
        except ImportError:
            return PatchResult(
                success=False, file_path=str(file_path), changes_made=0,
                old_hash="", new_hash="",
                error="PyYAML not installed",
            )

        try:
            content = file_path.read_text(encoding="utf-8")
            old_hash = _hash(content)
            data = yaml.safe_load(content) or {}

            keys = yaml_path.strip("$.").split(".")
            target = data
            for key in keys[:-1]:
                if isinstance(target, dict):
                    target = target.setdefault(key, {})
                else:
                    return PatchResult(
                        success=False, file_path=str(file_path), changes_made=0,
                        old_hash=old_hash, new_hash=old_hash,
                        error=f"Cannot traverse YAML path at '{key}'",
                    )

            target[keys[-1]] = new_value

            new_content = yaml.dump(data, default_flow_style=False, allow_unicode=True)
            new_hash = _hash(new_content)

            file_path.write_text(new_content, encoding="utf-8")
            return PatchResult(
                success=True, file_path=str(file_path), changes_made=1,
                old_hash=old_hash, new_hash=new_hash,
            )

        except Exception as exc:
            return PatchResult(
                success=False, file_path=str(file_path), changes_made=0,
                old_hash="", new_hash="",
                error=str(exc),
            )

    def patch_text(
        self,
        file_path: Path,
        old_string: str,
        new_string: str,
        *,
        fuzzy: bool = True,
    ) -> PatchResult:
        """Replace a text substring in a file.

        Uses AI assistant's matching algorithm:
        1. Exact match (fast path)
        2. Quote normalization (curly → straight)
        3. Whitespace normalization (trailing spaces)
        4. Reject if multiple matches (ambiguous)
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            old_hash = _hash(content)

            actual = self._find_actual_string(content, old_string, fuzzy=fuzzy)
            if actual is None:
                return PatchResult(
                    success=False, file_path=str(file_path), changes_made=0,
                    old_hash=old_hash, new_hash=old_hash,
                    error=f"Target string not found in {file_path.name}",
                )

            # Check for ambiguous matches
            count = content.count(actual)
            if count > 1:
                return PatchResult(
                    success=False, file_path=str(file_path), changes_made=0,
                    old_hash=old_hash, new_hash=old_hash,
                    error=f"Ambiguous edit: '{old_string[:50]}...' matches {count} locations",
                )

            new_content = content.replace(actual, new_string, 1)
            new_hash = _hash(new_content)

            if old_hash == new_hash:
                return PatchResult(
                    success=True, file_path=str(file_path), changes_made=0,
                    old_hash=old_hash, new_hash=new_hash,
                )

            file_path.write_text(new_content, encoding="utf-8")
            return PatchResult(
                success=True, file_path=str(file_path), changes_made=1,
                old_hash=old_hash, new_hash=new_hash,
            )

        except Exception as exc:
            return PatchResult(
                success=False, file_path=str(file_path), changes_made=0,
                old_hash="", new_hash="",
                error=str(exc),
            )

    def _find_actual_string(self, content: str, target: str, *, fuzzy: bool = True) -> str | None:
        """Find the actual string in content, with optional fuzzy matching.

        Algorithm from AI assistant's ``findActualString()`` in FileEditTool/utils.ts.
        """
        # Step 1: Exact match
        if target in content:
            return target

        if not fuzzy:
            return None

        # Step 2: Quote normalization
        normalized_target = _normalize_quotes(target)
        normalized_content = _normalize_quotes(content)
        idx = normalized_content.find(normalized_target)
        if idx != -1:
            return content[idx:idx + len(target)]

        # Step 3: Whitespace normalization (strip trailing spaces per line)
        stripped_target = _strip_trailing_whitespace(target)
        stripped_content = _strip_trailing_whitespace(content)
        idx = stripped_content.find(stripped_target)
        if idx != -1:
            # Map back to original content approximately
            return content[idx:idx + len(target)]

        return None


# ── Helpers ─────────────────────────────────────────────────────────


def _hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def _normalize_quotes(text: str) -> str:
    """Convert curly/smart quotes to straight ASCII quotes."""
    return (
        text
        .replace("\u201c", '"')  # "
        .replace("\u201d", '"')  # "
        .replace("\u2018", "'")  # '
        .replace("\u2019", "'")  # '
    )


def _strip_trailing_whitespace(text: str) -> str:
    """Strip trailing whitespace from each line."""
    return "\n".join(line.rstrip() for line in text.split("\n"))
