"""SchemaGuardian: Automated governance and validation for physics configuration."""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Tuple

from pydantic import ValidationError
from chemconsensus.models.governance import PhysicsConfig

logger = logging.getLogger(__name__)

class SchemaGuardian:
    """Validator for ChemConsensus physics and governance configurations."""

    def __init__(self, config_dir: Path):
        self.config_dir = config_dir
        self.last_errors: List[str] = []

    def load_and_validate(self) -> Tuple[Dict[str, Any], bool]:
        """
        Loads all JSON files from the config directory, merges them, 
        and validates against the PhysicsConfig model.
        """
        self.last_errors = []
        merged_data: Dict[str, Any] = {}

        if not self.config_dir.exists() or not self.config_dir.is_dir():
            self.last_errors.append(f"Config directory does not exist: {self.config_dir}")
            return {}, False

        for fpath in self.config_dir.glob("*.json"):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        merged_data.update(data)
                    else:
                        self.last_errors.append(f"File {fpath.name} is not a JSON object.")
            except Exception as e:
                self.last_errors.append(f"Error reading {fpath.name}: {e}")

        if self.last_errors:
            return merged_data, False

        try:
            # Validate the merged data
            PhysicsConfig(**merged_data)
            return merged_data, True
        except ValidationError as e:
            for error in e.errors():
                loc = " -> ".join(str(x) for x in error['loc'])
                msg = error['msg']
                self.last_errors.append(f"Validation Error at [{loc}]: {msg}")
            return merged_data, False

    def get_report(self) -> str:
        """Returns a formatted string report of the validation results."""
        if not self.last_errors:
            return "✅ Configuration is valid and compliant with Pure Physics standards."
        
        report = "❌ Configuration Validation Failed:\n"
        for err in self.last_errors:
            report += f"  - {err}\n"
        return report
