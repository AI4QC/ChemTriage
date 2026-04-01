# Dynamic Crawler Plugins (DSL Skills)

ChemConsensus provides an ultra-lightweight, "out-of-the-box" extension system known as **Dynamic Crawler Plugins**. 
This system allows laboratory personnel to integrate brand-new chemical suppliers without writing any Python code or modifying the core system.

By using simple Markdown files with Natural Language, the system dynamically compiles them into native Python Crawler Adapters at runtime.

## How It Works

The crawler subsystem uses a Small Language Model (SLM) to intelligently extract unstructured HTML into strict JSON.
When you drop a `.md` skill file into `plugins/crawlers/`, ChemConsensus automatically:
1. Registers the new supplier into the `SUPPLIER_ADAPTERS` registry.
2. Injects your custom mapping instructions (the Prompt) into the SLM extraction engine.
3. Evaluates your prompt using a multi-pass **Anti-Hallucination Consistency Checker**. The model runs up to 3 times, discarding any hallucinated fields to ensure scientific-grade data integrity.

## Creating a New Plugin

Create a new markdown file in the `plugins/crawlers/` directory (e.g., `aladdin-reagents.md`).

The file **must** contain two parts:
1. **YAML Frontmatter:** A configuration block at the very top, enclosed in `---` dashes.
2. **Instruction Body:** Natural language instructions for the LLM.

### Example Template

```markdown
---
supplier: aladdin
domains:
  - aladdin-e.com
  - aladdin-e.cn
# Optional: force a specific SLM model to parse this site. Else inherits global config.
# model: qwen3-0.6b 
---
# Instructions for parsing Aladdin Product Pages
You are a specialized agent responsible for extracting chemical product information from the Aladdin website HTML.
Follow the standard JSON extraction rules strictly.

Below are Aladdin-specific layout hints:
- The Product Title is heavily contained inside `<h1 class="product-title">`.
- The Product Code (SKU) is usually found within `<span class="sku">`.
- Make sure to correctly map the safety phrases (GHS Hazard Codes and Signal Words) from the SDS snippet on the page.

Do NOT hallucinate information. If the html page does not contain it, leave the field null.
```

## Anti-Hallucination Engine
Even though you are providing instructions via natural text, your plugin inherits ChemConsensus's rigorous parsing engine. The system will extract values using the global JSON Schema, run your prompt multiple times, and perform intersection logic. You do not need to implement any validation rules yourself!
