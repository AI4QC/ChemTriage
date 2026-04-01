"""Dynamic Markdown-based Crawler Plugins (Skills) loader."""

import logging
import re
from pathlib import Path
from typing import Any, Mapping

import yaml

from chemconsensus.config import Config
from chemconsensus.tools.supplier_llm_parse import llm_parse_supplier_html

logger = logging.getLogger(__name__)

# Basic Regex to capture frontmatter enclosed in ---
FRONTMATTER_MARKDOWN_REGEX = re.compile(
    r"^\s*---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL
)

class DynamicMarkdownCrawlerAdapter:
    """A runtime adapter generated entirely from a Markdown DSL Skill file."""

    def __init__(self, canonical_name: str, domains: tuple[str, ...], frontmatter: Mapping[str, Any], prompt_body: str):
        self.supplier = canonical_name
        self.domains = domains
        self._frontmatter = frontmatter
        self._prompt_body = prompt_body
        self._model_override = str(frontmatter.get("model", "")).strip() or None

    def discover(self, reagent_name: str, fallback_record: Mapping[str, Any], *, max_results: int = 8) -> dict[str, Any] | None:
        """Dynamic plugins currently rely on URL injection. Auto-discovery via SLM is not yet supported."""
        return None

    def generate_name_variants(self, reagent_name: str, fallback_record: Mapping[str, Any] | None = None) -> list[str]:
        return [reagent_name.strip()]

    def accepts_url(self, url: str) -> bool:
        lowered = url.lower()
        return any(domain in lowered for domain in self.domains)

    def fetch_html(self, product_url: str) -> str | None:
        """Let the pipeline fall back to the default fetcher (or add logic here if needed)."""
        return None

    def parse_html(self, html_content: str, *, product_url: str) -> dict[str, Any]:
        """Execute the Markdown prompt Instruction against the LLM."""
        # Use SLM consistency validation framework
        logger.info(f"Dynamically parsing SLM {product_url} using Markdown Skill: {self.supplier}")
        
        enhanced_excerpt = f"### DYNAMIC SKILL INSTRUCTIONS ###\n{self._prompt_body}\n\n### RAW HTML ###\n{html_content}"
        
        result = llm_parse_supplier_html(
            html_excerpt=enhanced_excerpt,
            supplier=self.supplier,
            reagent_name="Dynamic Extraction",  # Used for logging
            product_url=product_url,
            model=self._model_override
        )
        return result or {}

def load_crawler_plugins() -> None:
    """Scan the configured plugins directory and register Dynamic Adapters."""
    from chemconsensus.tools.supplier_adapters import register_supplier_adapter
    
    config = Config()
    
    # Resolve absolute path relative to project root
    root_dir = Path(__file__).resolve().parent.parent.parent.parent
    plugins_dir = root_dir / config.plugins_crawlers_dir
    
    if not plugins_dir.exists() or not plugins_dir.is_dir():
        logger.debug(f"Dynamic plugins directory not found at {plugins_dir}. Skipping.")
        return

    loaded_count = 0
    for md_file in plugins_dir.rglob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8")
            match = FRONTMATTER_MARKDOWN_REGEX.match(content)
            if not match:
                logger.warning(f"Failed to find YAML frontmatter in {md_file.name}. Ensure it starts with '---'.")
                continue
                
            yaml_content, markdown_body = match.groups()
            frontmatter = yaml.safe_load(yaml_content) or {}
            
            supplier_canonical = frontmatter.get("supplier")
            if not supplier_canonical:
                logger.warning(f"Plugin {md_file.name} missing 'supplier' key in frontmatter. Skipping.")
                continue
            
            supplier_canonical = str(supplier_canonical).strip().lower()
            
            # Extract domains (either list or comma separated string)
            domains_raw = frontmatter.get("domains", [])
            if isinstance(domains_raw, str):
                domains = tuple(d.strip().lower() for d in domains_raw.split(",") if d.strip())
            elif isinstance(domains_raw, list):
                domains = tuple(str(d).strip().lower() for d in domains_raw if str(d).strip())
            else:
                domains = ()
                
            # Create the dynamic adapter
            adapter = DynamicMarkdownCrawlerAdapter(
                canonical_name=supplier_canonical,
                domains=domains,
                frontmatter=frontmatter,
                prompt_body=markdown_body.strip()
            )
            
            # Hook deeply into the system
            register_supplier_adapter(supplier_canonical, adapter)
            loaded_count += 1
            logger.info(f"Dynamically loaded Crawler Plugin via DSL: {supplier_canonical} (from {md_file.name})")
            
        except Exception as e:
            logger.error(f"Error loading plugin {md_file}: {e}")
            
    if loaded_count > 0:
        logger.info(f"Dynamic Skills Loader: Successfully injected {loaded_count} plugin adapters.")
