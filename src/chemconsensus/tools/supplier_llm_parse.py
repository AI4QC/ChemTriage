"""Supplier HTML → JSON parsing via Small Language Model (SLM).

Supports two backends:
  1. **Cloud** — 超算互联网 free Qwen tokens, or any OpenAI-compatible API.
  2. **Local** — Ollama running locally (e.g. qwen3-0.6b, qwen2.5-0.5b).

The parser is designed as a *fallback* for pages where deterministic
regex extraction yields sparse results.  It includes an anti-hallucination
consistency checker that runs the model multiple times and only keeps
fields that are identical across all rounds.

Configuration via environment variables:
  CHEMCONSENSUS_SUPPLIER_LLM_PARSE=1         # enable SLM fallback
  CHEMCONSENSUS_SLM_BACKEND=ollama            # "ollama" | "openai"
  CHEMCONSENSUS_SLM_MODEL=qwen3-0.6b         # model name
  CHEMCONSENSUS_SLM_BASE_URL=http://...       # API base (for openai backend)
  CHEMCONSENSUS_SLM_API_KEY=...               # API key  (for openai backend)
  CHEMCONSENSUS_SLM_CONSISTENCY_ROUNDS=3      # number of runs for checker
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Mapping

logger = logging.getLogger(__name__)

# ── Feature flag ───────────────────────────────────────────────────

_ENABLED_VALUES = {"1", "true", "yes", "on"}


def llm_parse_enabled() -> bool:
    """Return True when the SLM fallback is explicitly enabled."""
    return os.environ.get(
        "CHEMCONSENSUS_SUPPLIER_LLM_PARSE", ""
    ).strip().lower() in _ENABLED_VALUES


# ── JSON template ──────────────────────────────────────────────────

def supplier_llm_json_template() -> dict[str, Any]:
    """Canonical empty JSON template that the SLM must fill in."""
    return {
        "product_title": "",
        "product_code": "",
        "cas_number": "",
        "purity": "",
        "grade": "",
        "physical_form": "",
        "storage_temp": "",
        "storage_class": "",
        "condition_to_avoid": "",
        "package_sizes": [],
        "offers": [],
        "signal_word": "",
        "ghs_hazard_codes": [],
        "hazard_codes": [],
        "transport_un_number": "",
        "transport_hazard_class": "",
        "transport_packing_group": "",
        "molecular_formula": "",
        "molecular_weight": None,
        "density_g_ml": None,
        "flash_point_c": None,
        "boiling_point_c": None,
        "synonyms": [],
        "product_documents": {},
    }


# ── Prompt builder ─────────────────────────────────────────────────

def build_supplier_llm_parse_prompt(
    *,
    supplier: str,
    reagent_name: str,
    product_url: str,
    html_excerpt: str,
) -> str:
    """Build a strict JSON-extraction prompt for the SLM."""
    template = supplier_llm_json_template()
    return (
        "Extract supplier product metadata from the HTML below into strict JSON.\n"
        f"Supplier: {supplier}\n"
        f"Reagent query: {reagent_name}\n"
        f"Product URL: {product_url}\n"
        "Rules:\n"
        "- Return JSON only.  No markdown fences, no explanations.\n"
        "- Do not invent values.  Use null / empty string / empty list when "
        "a field is not present in the HTML.\n"
        "- Prefer exact values visible on the page.\n"
        "- Do not infer storage_class from storage_temp.\n"
        "- Do not rewrite commercial quantities into different units.\n"
        f"JSON template:\n{json.dumps(template, indent=2)}\n"
        f"HTML excerpt (truncated):\n{html_excerpt[:12000]}"
    )


# ── SLM Backend: Ollama ───────────────────────────────────────────

def _call_ollama(
    prompt: str,
    *,
    model: str = "qwen3-0.6b",
    temperature: float = 0.0,
    base_url: str = "http://localhost:11434",
) -> str | None:
    """Call a local Ollama instance and return the raw response text."""
    import httpx

    url = f"{base_url.rstrip('/')}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature},
    }
    try:
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json().get("response", "")
    except Exception as exc:
        logger.warning("Ollama call failed: %s", exc)
        return None


# ── SLM Backend: OpenAI-compatible (超算互联网 / vLLM / etc.) ─────

def _call_openai_compatible(
    prompt: str,
    *,
    model: str = "qwen3-0.6b",
    temperature: float = 0.0,
    base_url: str = "",
    api_key: str = "",
) -> str | None:
    """Call an OpenAI-compatible API and return the raw response text."""
    import httpx

    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": 2048,
    }
    try:
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            choices = resp.json().get("choices", [])
            if choices:
                return choices[0].get("message", {}).get("content", "")
            return None
    except Exception as exc:
        logger.warning("OpenAI-compatible SLM call failed: %s", exc)
        return None


# ── Unified SLM dispatcher ────────────────────────────────────────

def _get_slm_config() -> dict[str, str]:
    """Read SLM configuration from environment variables."""
    return {
        "backend": os.environ.get("CHEMCONSENSUS_SLM_BACKEND", "ollama").strip().lower(),
        "model": os.environ.get("CHEMCONSENSUS_SLM_MODEL", "qwen3-0.6b").strip(),
        "base_url": os.environ.get("CHEMCONSENSUS_SLM_BASE_URL", "http://localhost:11434").strip(),
        "api_key": os.environ.get("CHEMCONSENSUS_SLM_API_KEY", "").strip(),
        "rounds": os.environ.get("CHEMCONSENSUS_SLM_CONSISTENCY_ROUNDS", "3").strip(),
    }


def _call_slm(prompt: str, *, model: str, temperature: float = 0.0) -> dict[str, Any] | None:
    """Dispatch to the configured SLM backend and parse JSON from the response."""
    config = _get_slm_config()
    backend = config["backend"]

    if backend == "openai":
        raw = _call_openai_compatible(
            prompt,
            model=model or config["model"],
            temperature=temperature,
            base_url=config["base_url"],
            api_key=config["api_key"],
        )
    else:  # ollama (default)
        raw = _call_ollama(
            prompt,
            model=model or config["model"],
            temperature=temperature,
            base_url=config["base_url"],
        )

    if not raw:
        return None

    # Strip markdown fences if present.
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        result = json.loads(cleaned)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        logger.debug("SLM returned invalid JSON: %s...", cleaned[:200])
    return None


# ── Anti-hallucination consistency checker ─────────────────────────

def _intersect_consistent_fields(
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return only the fields whose values are identical across all rounds.

    This is the core anti-hallucination mechanism recommended by the advisor:
    run the SLM 2-3 times, keep only consistent values.
    """
    if not results:
        return {}
    if len(results) == 1:
        return results[0]

    consistent: dict[str, Any] = {}
    all_keys = set()
    for result in results:
        all_keys.update(result.keys())

    for key in all_keys:
        values = [result.get(key) for result in results if key in result]
        if len(values) != len(results):
            # Not all rounds produced this key — skip.
            continue
        # Compare serialized forms for robust equality.
        serialized = [json.dumps(v, sort_keys=True, ensure_ascii=False) for v in values]
        if len(set(serialized)) == 1:
            consistent[key] = values[0]

    return consistent


# ── Main entry point ───────────────────────────────────────────────

def llm_parse_supplier_html(
    html_excerpt: str,
    *,
    supplier: str,
    reagent_name: str,
    product_url: str,
    consistency_rounds: int | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Parse supplier HTML via SLM with anti-hallucination consistency check.

    Runs the model ``consistency_rounds`` times at temperature=0.0.
    Only returns fields that are identical across all rounds.

    Returns None if the SLM is disabled, unavailable, or produces no
    consistent output.
    """
    if not llm_parse_enabled():
        return None

    config = _get_slm_config()
    rounds = consistency_rounds or int(config.get("rounds", "3"))
    resolved_model = model or config["model"]

    prompt = build_supplier_llm_parse_prompt(
        supplier=supplier,
        reagent_name=reagent_name,
        product_url=product_url,
        html_excerpt=html_excerpt,
    )

    results: list[dict[str, Any]] = []
    for i in range(rounds):
        result = _call_slm(prompt, model=resolved_model, temperature=0.0)
        if result:
            results.append(result)
            logger.debug("SLM round %d/%d: %d fields", i + 1, rounds, len(result))
        else:
            logger.debug("SLM round %d/%d: no result", i + 1, rounds)

    if not results:
        logger.info("SLM parse for %s: all rounds failed", reagent_name)
        return None

    consistent = _intersect_consistent_fields(results)

    # Filter out empty/null values.
    filtered = {
        key: value for key, value in consistent.items()
        if value not in (None, "", [], {})
    }

    if filtered:
        logger.info(
            "SLM parse for %s: %d consistent fields from %d/%d rounds",
            reagent_name, len(filtered), len(results), rounds,
        )
    else:
        logger.info("SLM parse for %s: no consistent non-empty fields", reagent_name)
        return None

    return filtered


# ── Pipeline integration helper ────────────────────────────────────

def merge_llm_parsed_fields(
    record: dict[str, Any],
    llm_result: Mapping[str, Any],
) -> dict[str, Any]:
    """Merge SLM-parsed fields into a record, filling only empty slots.

    LLM output never overwrites existing (regex-extracted) values — it
    only fills in gaps.  This ensures deterministic regex results always
    take priority.
    """
    merged = dict(record)
    for key, value in llm_result.items():
        if value in (None, "", [], {}):
            continue
        if merged.get(key) in (None, "", [], {}):
            merged[key] = value
    # Mark the record so auditors know SLM was involved.
    methods = str(merged.get("source_capture_method") or "").strip()
    if methods and "slm-" not in methods:
        merged["source_capture_method"] = f"{methods} + slm-consistency-check"
    elif not methods:
        merged["source_capture_method"] = "slm-consistency-check"
    return merged


def describe_llm_parse_hook() -> Mapping[str, Any]:
    """Describe the current SLM parse configuration for diagnostics."""
    config = _get_slm_config()
    return {
        "enabled": llm_parse_enabled(),
        "backend": config["backend"],
        "model": config["model"],
        "consistency_rounds": int(config.get("rounds", "3")),
        "mode": "regex-fallback",
        "intended_use": "sparse_or_partial_page_gap_filling",
    }
