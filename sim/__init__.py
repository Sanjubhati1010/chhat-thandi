"""Phase B 1-D transient roof physics simulation package."""

from sim.engine import SimulationConfig, SimulationResult, run_simulation
from sim.layers import (
    DEFAULT_LAYERS_PATH,
    InnerBoundaryCondition,
    LayerPropertyError,
    MaterialLayer,
    RoofAssembly,
    build_assembly,
    load_layers,
)
from sim.metrics import compute_degree_hours_reduction, compute_metrics
from sim.weather import fetch_hourly_weather, find_hottest_7day_window, typical_hot_week

__all__ = [
    "DEFAULT_LAYERS_PATH",
    "InnerBoundaryCondition",
    "LayerPropertyError",
    "MaterialLayer",
    "RoofAssembly",
    "SimulationConfig",
    "SimulationResult",
    "build_assembly",
    "compute_degree_hours_reduction",
    "compute_metrics",
    "fetch_hourly_weather",
    "find_hottest_7day_window",
    "load_layers",
    "run_simulation",
    "typical_hot_week",
]
