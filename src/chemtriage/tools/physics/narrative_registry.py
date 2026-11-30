"""Registry for human-readable hazard narratives based on physical simulation results."""

from typing import Any, Dict, List

class NarrativeHazardRegistry:
    """Provides human-readable insights for physical simulation anomalies."""

    THRESHOLDS = {}

    @classmethod
    def get_narratives(cls, physics_data: Dict[str, Any]) -> List[str]:
        """Analyze physics data and return a list of human-readable hazard narratives."""
        narratives = []
        
        temp_rise = physics_data.get("temp_rise_c", 0.0)
        p_final = physics_data.get("p_final_bar", 1.0)
        visc = physics_data.get("viscosity_pa_s", 0.0)
        pd = physics_data.get("power_density_w_ml", 0.0)
        
        # Load external thresholds
        thresholds = cls.THRESHOLDS.copy()
        if not thresholds:
            import json
            from pathlib import Path
            data_file = Path(__file__).parent.parent.parent / "data" / "physics_data.json"
            if data_file.exists():
                try:
                    data = json.loads(data_file.read_text(encoding="utf-8-sig"))
                    thresholds = data.get("narrative_thresholds", {
                        "power_density_high": 10.0,
                        "temp_rise_caution": 20.0,
                        "temp_rise_critical": 50.0,
                        "pressure_critical": 5.0,
                        "viscosity_high": 0.5
                    })
                    cls.THRESHOLDS = thresholds
                except Exception:
                    thresholds = {
                        "power_density_high": 10.0,
                        "temp_rise_caution": 20.0,
                        "temp_rise_critical": 50.0,
                        "pressure_critical": 5.0,
                        "viscosity_high": 0.5
                    }
            else:
                thresholds = {
                    "power_density_high": 10.0,
                    "temp_rise_caution": 20.0,
                    "temp_rise_critical": 50.0,
                    "pressure_critical": 5.0,
                    "viscosity_high": 0.5
                }
                
        is_runaway = physics_data.get("is_runaway", False)

        if is_runaway:
            narratives.append("CRITICAL: Adiabatic runaway detected. Predicted temperature exceeds solvent boiling point, likely leading to vessel rupture.")
        elif temp_rise > thresholds.get("temp_rise_critical", 50.0):
            narratives.append(f"HIGH RISK: Significant exothermic event detected (+{temp_rise}C). Localized hotspots may trigger secondary decomposition.")
        elif temp_rise > thresholds.get("temp_rise_caution", 20.0):
            narratives.append(f"CAUTION: Moderate exotherm (+{temp_rise}C). Ensure active cooling is operational.")

        if p_final > thresholds.get("pressure_critical", 5.0):
            narratives.append(f"PRESSURE ALERT: Internal pressure ({p_final} bar) exceeds standard safety margins for glass reactors.")

        if visc > thresholds.get("viscosity_high", 0.5):
            narratives.append(f"HEOLOGICAL WARNING: High mixture viscosity ({visc} Pa*s) will severely impede heat transfer, increasing risk of thermal accumulation.")

        if pd > thresholds.get("power_density_high", 10.0):
            narratives.append(f"KINETICS ALERT: High power density ({pd} W/mL) suggests a violent initial addition phase. Throttling recommended.")

        return narratives
