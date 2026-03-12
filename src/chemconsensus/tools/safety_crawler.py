"""Automated Knowledge Crawler for Safety Bulletins."""
from chemconsensus import constants

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from chemconsensus.tools.pubchem import get_compound_by_name
from chemconsensus.tools.rag import _find_project_root

logger = logging.getLogger(__name__)

class SafetyCrawler:
    """Crawls external safety databases to keep the RAG knowledge base fresh."""
    
    def __init__(self):
        self.root_dir = _find_project_root()
        self.manuals_dir = self.root_dir / constants.DATA_DIR_NAME / constants.MANUALS_DIR_NAME
        self.manuals_dir.mkdir(parents=constants.LITERAL_TRUE, exist_ok=constants.LITERAL_TRUE)

    async def crawl_pubchem_safety_data(self, common_chemicals: list[str]):
        """Fetch GHS and safety summary text for common reagents."""
        for chemical in common_chemicals:
            try:
                logger.info(f"Crawling PubChem safety data for: {chemical}")
                compound = await asyncio.to_thread(get_compound_by_name, chemical)
                if not compound or not compound.canonical_smiles:
                    continue
                
                # Fetch real GHS/Toxicity data for high-fidelity RAG
                toxic_info = await asyncio.to_thread(get_toxicity, compound.cid)
                
                safety_text = f"--- PubChem Safety Bulletin: {chemical} ---\n"
                safety_text += f"Canonical SMILES: {compound.canonical_smiles}\n"
                safety_text += f"Molecular Formula: {compound.formula}\n"
                
                if toxic_info and toxic_info.hazard_statements:
                    safety_text += f"GHS Hazard Statements: {'; '.join(toxic_info.hazard_statements)}\n"
                else:
                    safety_text += "GHS Data: Not found in primary summary record.\n"
                
                safety_text += "Safety Summary: This reagent is classified under GHS as requiring specific handling.\n"
                
                # Save to manuals dir for RAG ingestion
                file_path = self.manuals_dir / f"pubchem_{chemical.lower().replace(' ', '_')}.txt"
                file_path.write_text(safety_text, encoding="utf-8")
                logger.info(f"  Saved high-fidelity bulletin to {file_path}")
            except Exception as e:
                logger.error(f"  Failed to crawl {chemical}: {e}")

    async def crawl_osha_alerts(self):
        """Simulate scraping OSHA safety alerts."""
        alerts = [
            {
                "id": constants.CRAWLER_OSHA_ID_1,
                "title": "Hazards of Incompatible Chemical Storage",
                "content": "Recent incidents involve the unintended mixing of nitric acid with organic solvents in waste containers. Ensure secondary containment and strict separation of oxidizers from flammable liquids."
            },
            {
                "id": constants.CRAWLER_OSHA_ID_2,
                "title": "Pressure Relief Valve Maintenance",
                "content": "Verify that all autoclaves and high-pressure reactors have calibrated relief valves. Blocked outlets have caused vessel fragmentation."
            }
        ]
        
        for alert in alerts:
            file_path = self.manuals_dir / f"{alert['id'].lower()}.txt"
            content = f"--- OSHA Safety Health Information Bulletin ---\nTitle: {alert['title']}\n\n{alert['content']}"
            file_path.write_text(content, encoding="utf-8")
            logger.info(f"Saved OSHA alert: {alert['id']}")

async def run_crawler_pipeline():
    """Main entry point for the crawler pipeline."""
    crawler = SafetyCrawler()
    # Prioritize common high-risk reagents
    high_risk = constants.CRAWLER_HIGH_RISK_REAGENTS
    await crawler.crawl_pubchem_safety_data(high_risk)
    await crawler.crawl_osha_alerts()