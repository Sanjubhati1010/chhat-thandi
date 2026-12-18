"""Phase B physics engine demo script (DEMO-ONLY placeholder properties).

WARNING: This script prints synthetic / DEMO-ONLY placeholder material properties and a
placeholder Jaipur hot-week weather profile if no cached Open-Meteo data exists, so that
nothing is added to config/layers.yaml and offline verification stays reproducible.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sim.engine import SimulationConfig, run_simulation
from sim.layers import InnerBoundaryCondition, MaterialLayer, RoofAssembly
from sim.metrics import compute_degree_hours_reduction, compute_metrics


def _demo_only_jaipur_hot_week() -> dict[str, object]:
    """DEMO-ONLY placeholder 7-day hot summer weather for Jaipur (offline reproducible)."""
    hours = 7 * 24
    times, t_air, rh, ghi, wind, cloud, t_dew = [], [], [], [], [], [], []
    for h in range(hours):
        day = h // 24
        hr = h % 24
        times.append(f"2024-05-{18 + day:02d}T{hr:02d}:00")
        # Diurnal ~31 C night to ~45 C afternoon peak
        t_air.append(38.0 + 7.0 * math.sin(2.0 * math.pi * (hr - 9) / 24.0))
        rh.append(22.0 - 8.0 * math.sin(2.0 * math.pi * (hr - 9) / 24.0))
        ghi.append(max(0.0, 960.0 * math.sin(math.pi * (hr - 6) / 12.0)) if 6 <= hr <= 18 else 0.0)
        wind.append(2.8 + 1.0 * math.cos(2.0 * math.pi * hr / 24.0))
        cloud.append(10.0)
        t_dew.append(13.5)

    return {
        "latitude": 26.9124,
        "longitude": 75.7873,
        "timezone": "Asia/Kolkata",
        "time": times,
        "temperature_2m": t_air,
        "relative_humidity_2m": rh,
        "shortwave_radiation": ghi,
        "wind_speed_10m": wind,
        "cloud_cover": cloud,
        "dew_point_2m": t_dew,
    }


def main() -> None:
    print("=" * 72)
    print("DEMO-ONLY PHYSICS SIMULATION OUTPUT — NUMBERS BELOW ARE NOT REAL!")
    print("All layer thermal properties and weather below are DEMO-ONLY placeholders")
    print("used strictly to verify sim/. Real material values live in config/layers.yaml.")
    print("=" * 72)

    demo_concrete_baseline = MaterialLayer(
        id="demo_baseline_concrete",
        name="DEMO-ONLY Uncoated Concrete Slab (Placeholder)",
        thickness_m=0.125,
        conductivity_W_mK=1.40,
        density_kg_m3=2300.0,
        specific_heat_J_kgK=880.0,
        solar_reflectance=0.30,
        thermal_emittance=0.90,
        source="DEMO-ONLY placeholder (NOT in config/layers.yaml)",
        confidence="demo",
    )

    demo_cool_coated = MaterialLayer(
        id="demo_coated_concrete",
        name="DEMO-ONLY High-Reflectance Coated Slab (Placeholder)",
        thickness_m=0.125,
        conductivity_W_mK=1.40,
        density_kg_m3=2300.0,
        specific_heat_J_kgK=880.0,
        solar_reflectance=0.78,
        thermal_emittance=0.90,
        source="DEMO-ONLY placeholder (NOT in config/layers.yaml)",
        confidence="demo",
    )

    weather = _demo_only_jaipur_hot_week()
    inner_bc = InnerBoundaryCondition(mode="constant", air_temp_C=28.0, h_in_W_m2K=5.88)
    cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)

    base_res = run_simulation(RoofAssembly([demo_concrete_baseline], inner_bc), weather, cfg)
    cool_res = run_simulation(RoofAssembly([demo_cool_coated], inner_bc), weather, cfg)

    base_metrics = compute_metrics(base_res, degree_hour_base_C=35.0)
    cool_metrics = compute_metrics(cool_res, degree_hour_base_C=35.0)
    dh_comp = compute_degree_hours_reduction(base_metrics, cool_metrics, base_temp_C=35.0)

    print(f"Weather span (DEMO-ONLY Jaipur hot week): {weather['time'][0]} to {weather['time'][-1]} ({base_metrics['n_days']} days)")
    print(f"Indoor boundary (DEMO-ONLY): constant {inner_bc.air_temp_C:.1f} C, h_in = {inner_bc.h_in_W_m2K:.2f} W/(m^2*K)")
    print()
    print("[Baseline DEMO Concrete Roof (reflectance = 0.30)]")
    print(f"  Peak outer surface temp : {base_metrics['peak_outer_surface_temp_C']:.2f} C")
    print(f"  Peak inner surface temp : {base_metrics['peak_inner_surface_temp_C']:.2f} C")
    print(f"  Min inner surface temp  : {base_metrics['min_inner_surface_temp_C']:.2f} C")
    print(f"  Hours inner > 35 C      : {base_metrics['hours_inner_above_35C']:.1f} h / week")
    print(f"  Roof heat gain          : {base_metrics['roof_heat_gain_kWh_m2_day']:.3f} kWh/m^2/day")
    print(f"  Energy balance residual : {base_metrics['energy_balance_error_J_m2']:.3e} J/m^2")
    print()
    print("[Cool-Coated DEMO Concrete Roof (reflectance = 0.78)]")
    print(f"  Peak outer surface temp : {cool_metrics['peak_outer_surface_temp_C']:.2f} C")
    print(f"  Peak inner surface temp : {cool_metrics['peak_inner_surface_temp_C']:.2f} C")
    print(f"  Min inner surface temp  : {cool_metrics['min_inner_surface_temp_C']:.2f} C")
    print(f"  Hours inner > 35 C      : {cool_metrics['hours_inner_above_35C']:.1f} h / week")
    print(f"  Roof heat gain          : {cool_metrics['roof_heat_gain_kWh_m2_day']:.3f} kWh/m^2/day")
    print(f"  Degree-hours (>35 C) red: {dh_comp['degree_hours_reduction']:.1f} C*h")


if __name__ == "__main__":
    main()
