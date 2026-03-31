from chemconsensus.tools.supplier_llm_parse import (
    build_supplier_llm_parse_prompt,
    describe_llm_parse_hook,
    supplier_llm_json_template,
)


def test_supplier_llm_json_template_contains_core_fields() -> None:
    template = supplier_llm_json_template()

    assert "product_title" in template
    assert "product_code" in template
    assert "cas_number" in template
    assert "storage_temp" in template
    assert "offers" in template
    assert "product_documents" in template


def test_build_supplier_llm_parse_prompt_includes_guardrails() -> None:
    prompt = build_supplier_llm_parse_prompt(
        supplier="tci",
        reagent_name="ethanol",
        product_url="https://www.tcichemicals.com/US/en/p/E0001",
        html_excerpt="<html><body>Ethyl alcohol Product Number E0001</body></html>",
    )

    assert "Return JSON only." in prompt
    assert "Do not invent values." in prompt
    assert "ethanol" in prompt
    assert "E0001" in prompt


def test_describe_llm_parse_hook_defaults_to_regex_fallback() -> None:
    payload = describe_llm_parse_hook()

    assert payload["mode"] == "regex-fallback"
    assert "intended_use" in payload
