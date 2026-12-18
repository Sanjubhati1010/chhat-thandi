"""Thermal performance metrics computed from sim/engine.py output."""

from __future__ import annotations

from typing import Any

import numpy as np

from sim.engine import SimulationResult

_JOULES_PER_KWH = 3_600_000.0


def _to_hourly_means(arr: np.ndarray, dt_seconds: float) -> np.ndarray:
    steps_per_hour = int(round(3600.0 / dt_seconds))
    n_hours = arr.shape[0] // steps_per_hour
    if n_hours == 0:
        return arr.copy()
    trimmed = arr[: n_hours * steps_per_hour]
    return trimmed.reshape(n_hours, steps_per_hour).mean(axis=1)


def compute_metrics(
    result: SimulationResult,
    *,
    degree_hour_base_C: float = 30.0,
) -> dict[str, Any]:
    """Summarize surface temperatures, heat flux, daily extrema, and heat gain metrics.

    Expects sub-step arrays over integer hours (multiples of 24h produce daily stats).
    """
    dt = result.dt_seconds
    dt_hours = dt / 3600.0

    t_out_hourly = _to_hourly_means(result.t_surface_out_C, dt)
    t_in_hourly = _to_hourly_means(result.t_surface_in_C, dt)
    flux_in_hourly = _to_hourly_means(result.q_room_in_W_m2, dt)

    n_hours = t_out_hourly.shape[0]
    n_days = n_hours // 24

    if n_days >= 1:
        t_out_days = t_out_hourly[: n_days * 24].reshape(n_days, 24)
        t_in_days = t_in_hourly[: n_days * 24].reshape(n_days, 24)
        daily_outer_max = [float(x) for x in t_out_days.max(axis=1)]
        daily_outer_min = [float(x) for x in t_out_days.min(axis=1)]
        daily_inner_max = [float(x) for x in t_in_days.max(axis=1)]
        daily_inner_min = [float(x) for x in t_in_days.min(axis=1)]
    else:
        daily_outer_max = [float(t_out_hourly.max())]
        daily_outer_min = [float(t_out_hourly.min())]
        daily_inner_max = [float(t_in_hourly.max())]
        daily_inner_min = [float(t_in_hourly.min())]

    hours_above_35 = float(np.sum(result.t_surface_in_C > 35.0) * dt_hours)

    # Integrate room heat gain over exact sub-step resolution
    total_days = (result.q_room_in_W_m2.shape[0] * dt) / 86400.0
    pos_heat_gain_j_m2 = float(np.sum(np.maximum(result.q_room_in_W_m2, 0.0)) * dt)
    net_heat_gain_j_m2 = float(np.sum(result.q_room_in_W_m2) * dt)
    heat_gain_kwh_m2_day = (pos_heat_gain_j_m2 / _JOULES_PER_KWH) / max(total_days, 1e-9)
    net_heat_gain_kwh_m2_day = (net_heat_gain_j_m2 / _JOULES_PER_KWH) / max(total_days, 1e-9)

    inner_degree_hours = float(
        np.sum(np.maximum(result.t_surface_in_C - float(degree_hour_base_C), 0.0)) * dt_hours
    )

    return {
        "n_hours": n_hours,
        "n_days": n_days,
        "hourly_outer_surface_temp_C": [float(x) for x in t_out_hourly],
        "hourly_inner_surface_temp_C": [float(x) for x in t_in_hourly],
        "hourly_heat_flux_in_W_m2": [float(x) for x in flux_in_hourly],
        "daily_outer_max_C": daily_outer_max,
        "daily_outer_min_C": daily_outer_min,
        "daily_inner_max_C": daily_inner_max,
        "daily_inner_min_C": daily_inner_min,
        "peak_outer_surface_temp_C": float(np.max(result.t_surface_out_C)),
        "peak_inner_surface_temp_C": float(np.max(result.t_surface_in_C)),
        "min_inner_surface_temp_C": float(np.min(result.t_surface_in_C)),
        "hours_inner_above_35C": hours_above_35,
        "degree_hour_base_C": float(degree_hour_base_C),
        "inner_degree_hours": inner_degree_hours,
        "roof_heat_gain_kWh_m2_day": heat_gain_kwh_m2_day,
        "net_roof_heat_gain_kWh_m2_day": net_heat_gain_kwh_m2_day,
        "energy_balance_error_J_m2": float(result.energy_balance_error_J_m2),
    }


def compute_degree_hours_reduction(
    baseline: SimulationResult | dict[str, Any],
    candidate: SimulationResult | dict[str, Any],
    *,
    base_temp_C: float = 30.0,
) -> dict[str, float | None]:
    """Compare candidate inner-surface degree-hours above base_temp_C against a baseline."""
    base_metrics = (
        compute_metrics(baseline, degree_hour_base_C=base_temp_C)
        if isinstance(baseline, SimulationResult)
        else baseline
    )
    cand_metrics = (
        compute_metrics(candidate, degree_hour_base_C=base_temp_C)
        if isinstance(candidate, SimulationResult)
        else candidate
    )

    dh_base = float(base_metrics["inner_degree_hours"])
    dh_cand = float(cand_metrics["inner_degree_hours"])
    reduction = dh_base - dh_cand
    reduction_pct = (100.0 * reduction / dh_base) if dh_base > 0.0 else None

    return {
        "base_temp_C": float(base_temp_C),
        "baseline_degree_hours": dh_base,
        "candidate_degree_hours": dh_cand,
        "degree_hours_reduction": reduction,
        "degree_hours_reduction_pct": reduction_pct,
    }
