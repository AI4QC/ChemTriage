"""Virtual Laboratory Information Management System (LIMS) tool.

Provides an isolated environment representing the physical reagent inventory of a lab.
"""
import json
import logging
from pathlib import Path
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

class InventoryItem(BaseModel):
    """Represents a reagent in the virtual LIMS."""
    name: str
    quantity_g: float = Field(description="Quantity available in grams or mL")
    location: str = Field(description="Storage location (e.g., Cabinet A, Flammables)")
    purity: str = Field(description="Purity grade (e.g., 99.9%, ACS Reagent)")
    hazard_class: str | None = None


# A mock database of chemicals pre-stocked in our virtual lab
MOCK_INVENTORY_DB = {
    "sodium chloride": InventoryItem(
        name="Sodium Chloride", quantity_g=500.0, location="Shelf 12A", purity="99.0%"
    ),
    "water": InventoryItem(
        name="Water", quantity_g=5000.0, location="Solvent Cabinet B", purity="Milli-Q"
    ),
    "ethanol": InventoryItem(
        name="Ethanol", quantity_g=2000.0, location="Flammables Cabinet", purity="95%", hazard_class="Flammable"
    ),
    "hydrochloric acid": InventoryItem(
        name="Hydrochloric acid", quantity_g=1000.0, location="Acid Cabinet", purity="37%", hazard_class="Corrosive"
    ),
    "csbi3": InventoryItem(
        name="Cesium Bismuth Iodide", quantity_g=0.0, location="Glovebox", purity="N/A" # Out of stock
    ),
    "dimethylformamide": InventoryItem(
        name="N,N-Dimethylformamide", quantity_g=500.0, location="Solvent Cabinet A", purity="99.8%", hazard_class="Toxic"
    ),
    "dmf": InventoryItem(
        name="N,N-Dimethylformamide", quantity_g=500.0, location="Solvent Cabinet A", purity="99.8%", hazard_class="Toxic"
    )
}


def check_local_inventory(chemical_name: str) -> dict | None:
    """Check if a chemical is available in the local virtual inventory.
    
    Args:
        chemical_name: The name of the chemical to search for.
        
    Returns:
        A dictionary containing inventory details if found, or None if out of stock/not found.
    """
    key = chemical_name.strip().lower()
    
    # Simple exact match first
    item = MOCK_INVENTORY_DB.get(key)
    
    # Try partial match if exact match fails
    if not item:
        for db_key, db_item in MOCK_INVENTORY_DB.items():
            if db_key in key or key in db_key:
                item = db_item
                break
                
    if item and item.quantity_g > 0:
        logger.info(f"Inventory match for '{chemical_name}': {item.quantity_g}g available at {item.location}")
        return item.model_dump()
        
    logger.info(f"Inventory miss for '{chemical_name}'. Needs sourcing.")
    return None

