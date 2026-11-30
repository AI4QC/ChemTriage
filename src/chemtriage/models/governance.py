"""Pydantic models for physics engine and governance configuration."""

from __future__ import annotations
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field

class LabDefaults(BaseModel):
    humidity_percent: float = Field(default=45.0, ge=0, le=100)
    temperature_celsius: float = Field(default=25.0, ge=-50, le=100)
    budget_usd: float = Field(default=1000.0, ge=0)
    fume_hood_status: str = Field(default="operational")
    glovebox_available: bool = Field(default=True)

class EnvironmentPhysics(BaseModel):
    ambient_temp_c: float = Field(default=25.0)
    u_val_baseline: float = Field(default=5.0, gt=0)
    max_allowed_exotherm_c: float = Field(default=80.0, gt=0)
    temp_ceiling_c: float = Field(default=350.0)
    temp_floor_c: float = Field(default=-10.0)
    pressure_limit_bar: float = Field(default=5.0)
    mc_variance_threshold: float = Field(default=5.0)
    academic_exotherm_limit_c: float = Field(default=15.0)

class RoutingParameters(BaseModel):
    fast_path_sif_floor: float = Field(default=0.1, ge=0, le=1)
    skepticism_threshold: float = Field(default=0.8, ge=0, le=1)
    sif_chemical_threshold: float = Field(default=0.3, ge=0, le=1)
    lite_committee_sif_threshold: float = Field(default=0.5, ge=0, le=1)
    mandatory_experts_chemical: List[str] = Field(default_factory=lambda: ["toxicologist", "fire_safety"])
    vision_activation_threshold: float = Field(default=0.5, ge=0, le=1)

class ReagentProperty(BaseModel):
    cp_j_gk: float = Field(default=4.184, description="Specific heat capacity in J/(g*K)")
    density: float = Field(default=1.0, description="Density in g/mL")
    flash_point: Optional[float] = None

class PhysicsConfig(BaseModel):
    """Root model for physics_engine.json data."""
    lab_defaults: LabDefaults = Field(default_factory=LabDefaults)
    environment_physics: EnvironmentPhysics = Field(default_factory=EnvironmentPhysics)
    routing_parameters: RoutingParameters = Field(default_factory=RoutingParameters)
    reagent_properties: Dict[str, ReagentProperty] = Field(default_factory=dict)
    benign_whitelist: List[str] = Field(default_factory=list)
    linter_rules: Dict[str, Any] = Field(default_factory=dict)
    security_parameters: Dict[str, Any] = Field(default_factory=dict)
    rag_parameters: Dict[str, Any] = Field(default_factory=dict)
    arbiter_parameters: Dict[str, Any] = Field(default_factory=dict)
    synergistic_hazards: List[Dict[str, Any]] = Field(default_factory=list)
