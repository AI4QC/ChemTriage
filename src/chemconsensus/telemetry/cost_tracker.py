"""Enterprise-grade Cost Tracking and Budget Wall for ChemConsensus.

Provides granular tracking per model, separates native/cache tokens, and 
persists session states to prevent budget-evasion across restarts.
"""

import json
import logging
import os
import threading
import tempfile
from dataclasses import dataclass, field, asdict
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class BudgetExceededError(Exception):
    """Raised when the session cost exceeds the configured max_budget_usd."""
    pass


@dataclass
class ModelUsage:
    """Detailed token usage for a single model."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, other: "ModelUsage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_creation_tokens += other.cache_creation_tokens
        self.cost_usd += other.cost_usd


class CostTracker:
    """Tracks global/session API usage costs and enforces budget limits.
    
    Persists data to disk to maintain accurate accounting across restarts.
    """

    def __init__(self, max_budget_usd: float, tracking_file: str, enabled: bool = True):
        self.max_budget_usd = max_budget_usd
        self.tracking_file = tracking_file
        self.enabled = enabled
        self._lock = threading.Lock()
        
        self.total_cost_usd: float = 0.0
        self.model_usage: Dict[str, ModelUsage] = {}
        
        if self.enabled:
            self.load_session_costs()

    def load_session_costs(self) -> None:
        """Load the persistent cost state from disk."""
        if not self.tracking_file or not os.path.exists(self.tracking_file):
            return
            
        try:
            with self._lock:
                if not os.path.exists(self.tracking_file):
                    return
                with open(self.tracking_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
            self.total_cost_usd = data.get("total_cost_usd", 0.0)
            usage_data = data.get("model_usage", {})
            for model, usage_dict in usage_data.items():
                self.model_usage[model] = ModelUsage(**usage_dict)
                
            logger.debug(f"Loaded existing session costs: ${self.total_cost_usd:.4f}")
        except Exception as e:
            logger.warning(f"Failed to load cost tracking file {self.tracking_file}: {e}")

    def save_session_costs(self) -> None:
        """Persist the current cost state to disk."""
        if not self.enabled or not self.tracking_file:
            return
            
        data = {
            "total_cost_usd": self.total_cost_usd,
            "model_usage": {
                model: asdict(usage) for model, usage in self.model_usage.items()
            }
        }
        try:
            with self._lock:
                tracking_dir = os.path.dirname(self.tracking_file) or "."
                os.makedirs(tracking_dir, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    "w",
                    encoding="utf-8",
                    dir=tracking_dir,
                    delete=False,
                ) as f:
                    json.dump(data, f, indent=2)
                    temp_path = f.name
                os.replace(temp_path, self.tracking_file)
        except Exception as e:
            logger.warning(f"Failed to save cost tracking file {self.tracking_file}: {e}")

    def add_usage(
        self, 
        model: str, 
        cost_usd: float, 
        input_tokens: int = 0, 
        output_tokens: int = 0, 
        cache_read_tokens: int = 0, 
        cache_creation_tokens: int = 0,
        is_helper: bool = False
    ) -> None:
        """Add granular token usage and cost for a specific model."""
        if not self.enabled:
            return
            
        # Distinguish helper models in the tracking dictionary
        tracking_key = f"{model} (Advisor)" if is_helper else model
        
        if tracking_key not in self.model_usage:
            self.model_usage[tracking_key] = ModelUsage()
            
        increment = ModelUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_creation_tokens=cache_creation_tokens,
            cost_usd=cost_usd
        )
        
        self.model_usage[tracking_key].add(increment)
        self.total_cost_usd += cost_usd
        
        # Save immediately to ensure durability across fatal errors
        self.save_session_costs()

    def check_budget(self) -> None:
        """Enforce the budget wall."""
        if not self.enabled:
            return
            
        if self.total_cost_usd > self.max_budget_usd:
            raise BudgetExceededError(
                f"Budget Wall hit! Total cost (${self.total_cost_usd:.4f}) "
                f"exceeds maximum allowed budget (${self.max_budget_usd:.4f}). "
                "Halting pipeline to prevent further API charges."
            )

    def format_total_cost(self) -> str:
        """Format the running total and granularity breakdown for CLI output."""
        if not self.enabled:
            return "Cost tracking is disabled."
            
        lines = [
            f"Total cost:            ${self.total_cost_usd:.4f}",
            "Usage by model:"
        ]
        
        if not self.model_usage:
            lines.append("  (No usage recorded)")
            
        for model_name, usage in self.model_usage.items():
            usage_str = (
                f"{usage.input_tokens:,} input, "
                f"{usage.output_tokens:,} output, "
                f"{usage.cache_read_tokens:,} cache read, "
                f"{usage.cache_creation_tokens:,} cache write "
                f"(${usage.cost_usd:.4f})"
            )
            padded_name = f"{model_name}:".ljust(25)
            lines.append(f"  {padded_name} {usage_str}")
            
        return "\n".join(lines)


# Singleton pattern for global tracking across the entire agentic run
_global_tracker: Optional[CostTracker] = None

def get_global_tracker(config) -> CostTracker:
    """Retrieve or initialize the global CostTracker singleton."""
    global _global_tracker
    if _global_tracker is None:
        raw_path = config.cost_tracking_file
        if not os.path.isabs(raw_path):
            project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
            tracking_path = os.path.join(project_root, raw_path)
        else:
            tracking_path = raw_path
            
        _global_tracker = CostTracker(
            max_budget_usd=config.max_budget_usd,
            tracking_file=tracking_path,
            enabled=config.cost_tracking_enabled
        )
    return _global_tracker
    
def reset_global_tracker() -> None:
    """Reset the global tracker (useful for tests or manual resets)."""
    global _global_tracker
    if _global_tracker and _global_tracker.tracking_file:
        with _global_tracker._lock:
            if os.path.exists(_global_tracker.tracking_file):
                try:
                    os.remove(_global_tracker.tracking_file)
                except Exception:
                    pass
    _global_tracker = None
