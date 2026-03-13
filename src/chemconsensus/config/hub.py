"""ConfigHub - Centralized, modular, and validated configuration management."""

import json
import logging
import yaml
from pathlib import Path
from typing import Any, Dict

from chemconsensus.config.schemas import GlobalConfig

logger = logging.getLogger(__name__)


class ConfigHub:
    """Orchestrates configuration loading from multiple sources with validation."""

    def __init__(self, physics_dir: Path):
        self.physics_dir = physics_dir
        self.raw_data: Dict[str, Any] = {}
        self.validated_config: GlobalConfig = GlobalConfig()

    def reload(self) -> GlobalConfig:
        """Reload and re-validate all configuration files."""
        self.raw_data = {}
        
        if not self.physics_dir.exists() or not self.physics_dir.is_dir():
            logger.warning(f"Physics directory {self.physics_dir} not found. Using defaults.")
            return self.validated_config

        # 1. Load JSON and YAML files
        for ext in ["*.json", "*.yaml", "*.yml"]:
            for fpath in self.physics_dir.glob(ext):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        if fpath.suffix in [".yaml", ".yml"]:
                            data = yaml.safe_load(f)
                        else:
                            data = json.load(f)
                        
                        if isinstance(data, dict):
                            self._deep_merge(self.raw_data, data)
                except Exception as e:
                    logger.error(f"Failed to load config file {fpath}: {e}")

        # 2. Validate against schema
        try:
            self.validated_config = GlobalConfig.model_validate(self.raw_data)
        except Exception as e:
            logger.error(f"Configuration validation failed: {e}. Falling back to defaults where possible.")
            # We still keep the defaults from GlobalConfig() initialization if validation partially fails
            # Or we could raise an error if strictness is required.
            # For "Absolute Zero" compliance, we might want to be strict.
            # raise
            
        return self.validated_config

    def _deep_merge(self, base: Dict[str, Any], update: Dict[str, Any]) -> None:
        """Deeply merge update dict into base dict."""
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value

    def export_to_yaml(self, target_file: Path) -> None:
        """Export current merged raw data to a single YAML for inspection."""
        with open(target_file, "w", encoding="utf-8") as f:
            yaml.dump(self.raw_data, f, default_flow_style=False, allow_unicode=True)
