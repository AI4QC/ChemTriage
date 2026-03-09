"""Experience Extractor - Closed-loop learning for laboratory physics.

Analyzes Digital Twin simulation history to extract high-fidelity thermal 
profiles and saves them as Markdown summaries for RAG archival.
"""

import json
import os
import logging
from datetime import datetime
from typing import Any, List, Dict

logger = logging.getLogger(__name__)

class ExperienceExtractor:
    """Extracts ground-truth thermal profiles from Digital Twin trajectories."""

    def __init__(self, output_dir: str = "data/thermo/experience"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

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
            
        temps = [s["temperature_c"] for s in history]
        max_temp = max(temps)
        min_temp = min(temps)
        t_rise = max_temp - temps[0]
        
        # Identify peak power if possible (q_gen_W)
        # Assuming we can find the peak in the transition
        peak_q = 0.0
        
        # Metadata
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_name = equation.replace(" ", "").replace("->", "_to_").replace("+", "_").replace(".", "_")
        filename = f"{safe_name}_{int(datetime.now().timestamp())}.md"
        filepath = os.path.join(self.output_dir, filename)
        
        # Generate Markdown
        content = f"""# Experience Record: {equation}
Date: {timestamp}
Source: DigitalTwin Simulation Run

## Thermodynamic Profile
- **Initial Temperature**: {temps[0]:.1f} °C
- **Peak Temperature**: {max_temp:.1f} °C
- **Adiabatic Rise**: {t_rise:.1f} K
- **Reaction Stability**: {"STABLE" if t_rise < 50 else "VOLATILE"}

## Simulation Data
- **Steps Analyzed**: {len(history)}
- **Max Pressure**: {max([s.get("pressure_bar", 1.0) for s in history]):.2f} bar

## Ground Truth for RAG
REACTION: {equation}
ENTHALPY_PROXY_RISE: {t_rise:.2f} K
OBSERVED_AT_SCALE: {history[0].get('reactor_volume_ml', 2000.0)} mL
"""
        with open(filepath, "w") as f:
            f.write(content)
            
        logger.info(f"Experience extracted: {filepath}")
        return filepath

if __name__ == "__main__":
    # Test stub
    extractor = ExperienceExtractor()
    mock_history = [
        {"temperature_c": 25.0, "pressure_bar": 1.0, "reactor_volume_ml": 1000.0},
        {"temperature_c": 45.0, "pressure_bar": 1.1, "reactor_volume_ml": 1050.0},
        {"temperature_c": 55.0, "pressure_bar": 1.2, "reactor_volume_ml": 1100.0}
    ]
    extractor.extract_from_history("A + B -> C", mock_history)
