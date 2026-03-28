import json
import logging
import yaml
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from chemconsensus.config.schemas import GlobalConfig

logger = logging.getLogger(__name__)


class ConfigHub:
    """Orchestrates configuration loading from multiple sources with validation."""

    def __init__(self, physics_dir: Path):
        self.physics_dir = physics_dir
        self.raw_data: Dict[str, Any] = {}
        self.validated_config: GlobalConfig = GlobalConfig()
        self._callbacks: List[Callable[[GlobalConfig], None]] = []

    def subscribe(self, callback: Callable[[GlobalConfig], None]) -> None:
        """Subscribe to configuration change events."""
        self._callbacks.append(callback)

    def reload(self) -> GlobalConfig:
        """Reload and re-validate all configuration files."""
        self.raw_data = {}
        
        if not self.physics_dir.exists() or not self.physics_dir.is_dir():
            logger.warning(f"Physics directory {self.physics_dir} not found. Using defaults.")
            return self.validated_config

        # 1. Load JSON and YAML files
        # Sort files to ensure deterministic merging order
        files = []
        for ext in ["*.json", "*.yaml", "*.yml"]:
            files.extend(list(self.physics_dir.glob(ext)))
        files.sort()

        for fpath in files:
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
            old_config = self.validated_config
            self.validated_config = GlobalConfig.model_validate(self.raw_data)
            
            # Notify subscribers if changed
            if self.validated_config != old_config:
                for cb in self._callbacks:
                    try:
                        cb(self.validated_config)
                    except Exception as e:
                        logger.error(f"Error in config change callback: {e}")
        except Exception as e:
            logger.error(f"Configuration validation failed: {e}")
            
        return self.validated_config

    def _deep_merge(self, base: Dict[str, Any], update: Dict[str, Any]) -> None:
        """Deeply merge update dict into base dict, logging scalar overrides."""
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                if key in base and base[key] != value and not isinstance(base[key], dict):
                    logger.info(
                        "Config override: '%s' changed from %r to %r",
                        key, base[key], value,
                    )
                base[key] = value

    def export_to_yaml(self, target_file: Path) -> None:
        """Export current merged raw data to a single YAML for inspection."""
        with open(target_file, "w", encoding="utf-8") as f:
            yaml.dump(self.raw_data, f, default_flow_style=False, allow_unicode=True)


class GovernanceRegistry:
    """High-level manager for dynamic governance and hot-reloading."""
    
    def __init__(self, physics_dir: Path):
        self.hub = ConfigHub(physics_dir)
        self._observer = None
        self._stop_event = threading.Event()

    def start_watching(self, callback: Optional[Callable[[GlobalConfig], None]] = None):
        """Start a background thread/observer to watch for file changes."""
        try:
            from watchdog.observers import Observer
            from watchdog.events import FileSystemEventHandler

            class ConfigHandler(FileSystemEventHandler):
                def __init__(self, hub, registry_callback):
                    self.hub = hub
                    self.registry_callback = registry_callback
                    self._last_reload: float = 0.0

                def on_modified(self, event):
                    if not event.is_directory and event.src_path.endswith(('.json', '.yaml', '.yml')):
                        # Debounce
                        if time.time() - self._last_reload > 1.0:
                            logger.info(f"Detected change in {event.src_path}, reloading config...")
                            new_config = self.hub.reload()
                            if self.registry_callback:
                                self.registry_callback(new_config)
                            self._last_reload = time.time()

            if callback:
                self.hub.subscribe(callback)

            handler = ConfigHandler(self.hub, callback)
            self._observer = Observer()
            self._observer.schedule(handler, str(self.hub.physics_dir), recursive=False)
            self._observer.start()
            logger.info(f"Started watching {self.hub.physics_dir} for configuration changes.")
        except ImportError:
            logger.warning("watchdog not installed. Hot-reloading disabled.")

    def stop_watching(self):
        """Stop the background observer."""
        if self._observer is not None:
            self._observer.stop()
            self._observer.join()
            self._observer = None
