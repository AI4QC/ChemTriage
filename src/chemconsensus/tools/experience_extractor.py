"""Experience Extractor - Closed-loop learning for laboratory physics.

Analyzes Digital Twin simulation history to extract high-fidelity thermal 
profiles and saves them as Markdown summaries for RAG archival.
"""

import os
import logging
from datetime import datetime
from typing import Any, List, Dict


logger = logging.getLogger(__name__)

class ExperienceExtractor:
    """Extracts ground-truth thermal profiles from Digital Twin trajectories."""

    def __init__(self, output_dir: str = "data/knowledge_base/thermo/text/experience"):
        # Handle cases where config might be passed instead of output_dir path
        if not isinstance(output_dir, str):
            logger.warning(f"ExperienceExtractor received non-string output_dir: {type(output_dir)}. Resetting to default.")
            output_dir = "data/knowledge_base/thermo/text/experience"
            
        self.output_dir = str(output_dir)
        os.makedirs(self.output_dir, exist_ok=True)
        
        # Phase 3: Use Centralized Physics Config (Robust Fallback)
        try:
            from chemconsensus.tools.physics_manager import PhysicsManager
            self.physics_config = PhysicsManager().config
        except Exception as e:
            logger.error(f"Failed to load PhysicsManager in ExperienceExtractor: {e}")
            self.physics_config = {}

    def extract_from_history(self, equation: str, history: List[Dict[str, Any]]) -> str | None:
        """Process a simulation history and generate a Markdown experience report.
        
        Args:
            equation: The reaction equation (e.g., 'HCl + NaOH -> NaCl + H2O').
            history: List of LabState dicts from DigitalTwin.
            
        Returns:
            Path to the generated experience file.
        """
        if not history:
            return None
            
        env = self.physics_config.get("environment_physics", {})
        dt_def = self.physics_config.get("digital_twin_defaults", {})
        
        temps = [s.get("temperature_c", s.get("temp", 22.0)) for s in history]
        max_temp = max(temps)
        t_rise = max_temp - temps[0]
        
        # Metadata
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_name = equation.replace(" ", "").replace("->", "_to_").replace("+", "_").replace(".", "_")
        filename = f"{safe_name}_{int(datetime.now().timestamp())}.md"
        filepath = os.path.join(self.output_dir, filename)
        
        volatile_thresh = env.get("max_allowed_exotherm_c", 80.0)
        default_p = env.get("standard_pressure_bar", 1.01325)
        default_vol = dt_def.get("vessel_volume_ml", 2000.0)
        
        # Generate Markdown
        content = f"""# Experience Record: {equation}
Date: {timestamp}
Source: DigitalTwin Simulation Run

## Thermodynamic Profile
- **Initial Temperature**: {temps[0]:.1f} °C
- **Peak Temperature**: {max_temp:.1f} °C
- **Adiabatic Rise**: {t_rise:.1f} K
- **Reaction Stability**: {"STABLE" if t_rise < volatile_thresh else "VOLATILE"}

## Simulation Data
- **Steps Analyzed**: {len(history)}
- **Max Pressure**: {max([s.get("pressure_bar", default_p) for s in history]):.2f} bar

## Ground Truth for RAG
REACTION: {equation}
ENTHALPY_PROXY_RISE: {t_rise:.2f} K
OBSERVED_AT_SCALE: {history[0].get('reactor_volume_ml', default_vol)} mL
"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
            
        logger.info(f"Experience extracted: {filepath}")
        return filepath
