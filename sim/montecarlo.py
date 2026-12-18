"""Vectorized Monte Carlo payback & net-gain risk simulation (Phase E).

All probability distributions here are explicit ASSUMPTIONS (uniform or triangular)
over published handbook ranges, user-entered tariff (+-20%), LBNL/engine saving
ranges, and an assumed AC COP range. Never present probabilities without displaying
these distribution assumptions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from calc.savings import SQFT_PER_M2, load_materials

DEFAULT_N_SAMPLES = 10_000
DEFAULT_SEED = 42
DEFAULT_TARIFF_SPREAD_FRAC = 0.20
DEFAULT_COP_MIN = 2.5
DEFAULT_COP_MAX = 3.2


@dataclass(frozen=True)
class MonteCarloInputs:
    """Validated inputs and assumed bounds for 10,000-trial vectorized simulation."""

    option_id: str
    area_sqft: float
    cost_per_sqft_min: float
    cost_per_sqft_max: float
    lifespan_years_min: float
    lifespan_years_max: float
    user_tariff_rs_per_kwh: float
    saving_kwh_per_sqft_year_min: float
    saving_kwh_per_sqft_year_max: float
    saving_source: Literal["lbnl", "engine"] = "lbnl"
    saving_is_thermal_kwh: bool = False
    cop_min: float = DEFAULT_COP_MIN
    cop_max: float = DEFAULT_COP_MAX
    tariff_spread_frac: float = DEFAULT_TARIFF_SPREAD_FRAC
    cost_lower_bound_assumed: bool = False
    n_samples: int = DEFAULT_N_SAMPLES
    seed: int = DEFAULT_SEED
    cost_distribution: Literal["uniform", "triangular"] = "uniform"
    lifespan_distribution: Literal["uniform", "triangular"] = "uniform"
    saving_distribution: Literal["uniform", "triangular"] = "uniform"


@dataclass
class MonteCarloResult:
    """Summary risk metrics, tornado rank correlations, assumption specs, and raw arrays."""

    option_id: str
    n_samples: int
    seed: int
    prob_recovered: float
    p10_net_gain_rs: float
    p50_net_gain_rs: float
    p90_net_gain_rs: float
    tornado: list[dict[str, Any]]
    assumptions: list[dict[str, Any]]
    samples: dict[str, np.ndarray]


def _sample_interval(
    rng: np.random.Generator,
    low: float,
    high: float,
    n: int,
    dist: Literal["uniform", "triangular"],
    mode: float | None = None,
) -> np.ndarray:
    """Sample n draws cleanly across [low, high], handling degenerate low == high."""
    lo = float(low)
    hi = float(high)
    if hi < lo:
        raise ValueError(f"Upper bound {hi} must be >= lower bound {lo}.")
    if abs(hi - lo) <= 1e-12:
        return np.full(n, lo, dtype=float)
    if dist == "triangular":
        md = 0.5 * (lo + hi) if mode is None else min(max(float(mode), lo), hi)
        return rng.triangular(lo, md, hi, size=n)
    return rng.uniform(lo, hi, size=n)


def _average_ranks(x: np.ndarray) -> np.ndarray:
    """Pure NumPy fractional rank computation (1-based average ranks on ties)."""
    n = x.shape[0]
    order = np.argsort(x, kind="mergesort")
    sorted_x = x[order]
    ranks_sorted = np.empty(n, dtype=float)

    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_x[j] == sorted_x[i]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        ranks_sorted[i:j] = avg_rank
        i = j

    ranks = np.empty(n, dtype=float)
    ranks[order] = ranks_sorted
    return ranks


def _spearman_rank_corr(x: np.ndarray, y: np.ndarray) -> float:
    """Pure NumPy Spearman rank correlation; returns 0.0 for constant inputs."""
    if x.shape[0] < 2 or float(np.ptp(x)) <= 1e-15 or float(np.ptp(y)) <= 1e-15:
        return 0.0
    rx = _average_ranks(x)
    ry = _average_ranks(y)
    rx_c = rx - rx.mean()
    ry_c = ry - ry.mean()
    denom = float(np.sqrt(np.sum(rx_c * rx_c) * np.sum(ry_c * ry_c)))
    if denom <= 1e-15:
        return 0.0
    return float(np.sum(rx_c * ry_c) / denom)


def run_monte_carlo(inputs: MonteCarloInputs) -> MonteCarloResult:
    """Run vectorized Monte Carlo payback and net-gain risk analysis."""
    if inputs.n_samples <= 0:
        raise ValueError(f"n_samples must be positive, got {inputs.n_samples}.")
    if inputs.area_sqft <= 0:
        raise ValueError(f"area_sqft must be positive, got {inputs.area_sqft}.")
    if inputs.user_tariff_rs_per_kwh <= 0:
        raise ValueError(f"user_tariff_rs_per_kwh must be positive, got {inputs.user_tariff_rs_per_kwh}.")

    rng = np.random.default_rng(inputs.seed)
    n = int(inputs.n_samples)

    cost_sqft = _sample_interval(
        rng,
        inputs.cost_per_sqft_min,
        inputs.cost_per_sqft_max,
        n,
        inputs.cost_distribution,
    )
    lifespan_yr = _sample_interval(
        rng,
        inputs.lifespan_years_min,
        inputs.lifespan_years_max,
        n,
        inputs.lifespan_distribution,
    )

    t_low = inputs.user_tariff_rs_per_kwh * (1.0 - inputs.tariff_spread_frac)
    t_high = inputs.user_tariff_rs_per_kwh * (1.0 + inputs.tariff_spread_frac)
    tariff = _sample_interval(
        rng,
        t_low,
        t_high,
        n,
        "triangular",
        mode=inputs.user_tariff_rs_per_kwh,
    )

    saving_kwh_sqft = _sample_interval(
        rng,
        inputs.saving_kwh_per_sqft_year_min,
        inputs.saving_kwh_per_sqft_year_max,
        n,
        inputs.saving_distribution,
    )

    if inputs.saving_is_thermal_kwh:
        cop = _sample_interval(rng, inputs.cop_min, inputs.cop_max, n, "uniform")
        elec_kwh_sqft_yr = saving_kwh_sqft / cop
    else:
        cop = np.ones(n, dtype=float)
        elec_kwh_sqft_yr = saving_kwh_sqft

    total_cost_rs = cost_sqft * float(inputs.area_sqft)
    annual_saving_rs = elec_kwh_sqft_yr * float(inputs.area_sqft) * tariff
    total_saving_rs = annual_saving_rs * lifespan_yr
    net_gain_rs = total_saving_rs - total_cost_rs

    # Recovered within lifespan means lifespan savings strictly exceed zero & cover upfront cost
    recovered_mask = (total_saving_rs > 0.0) & (net_gain_rs >= 0.0)
    prob_recovered = float(np.mean(recovered_mask))

    p10, p50, p90 = np.percentile(net_gain_rs, [10.0, 50.0, 90.0])

    # Tornado rank correlations for all varied inputs
    candidate_vectors: list[tuple[str, np.ndarray]] = [
        ("cost_per_sqft", cost_sqft),
        ("lifespan_years", lifespan_yr),
        ("tariff_rs_per_kwh", tariff),
        ("saving_kwh_sqft_yr", saving_kwh_sqft),
    ]
    if inputs.saving_is_thermal_kwh:
        candidate_vectors.append(("ac_cop", cop))

    tornado = [
        {
            "variable": name,
            "rank_corr": round(_spearman_rank_corr(vec, net_gain_rs), 4),
            "abs_rank_corr": round(abs(_spearman_rank_corr(vec, net_gain_rs)), 4),
        }
        for name, vec in candidate_vectors
    ]
    tornado.sort(key=lambda row: row["abs_rank_corr"], reverse=True)

    assumptions: list[dict[str, Any]] = [
        {
            "variable": "cost_per_sqft",
            "distribution": inputs.cost_distribution,
            "low": inputs.cost_per_sqft_min,
            "high": inputs.cost_per_sqft_max,
            "unit": "₹/sqft",
            "note": (
                "ASSUMPTION: handbook gives only upper bound (< Rs max); sampled Uniform(0, max)"
                if inputs.cost_lower_bound_assumed
                else "ASSUMPTION: Uniform over NDMA handbook cost range"
            ),
        },
        {
            "variable": "lifespan_years",
            "distribution": inputs.lifespan_distribution,
            "low": round(inputs.lifespan_years_min, 2),
            "high": round(inputs.lifespan_years_max, 2),
            "unit": "years",
            "note": "ASSUMPTION: Uniform over NDMA handbook lifespan range",
        },
        {
            "variable": "tariff_rs_per_kwh",
            "distribution": "triangular",
            "low": round(t_low, 2),
            "high": round(t_high, 2),
            "mode": inputs.user_tariff_rs_per_kwh,
            "unit": "₹/kWh",
            "note": f"ASSUMPTION: Triangular over user tariff ±{int(inputs.tariff_spread_frac * 100)}%",
        },
        {
            "variable": "saving_kwh_sqft_yr",
            "distribution": inputs.saving_distribution,
            "low": round(inputs.saving_kwh_per_sqft_year_min, 3),
            "high": round(inputs.saving_kwh_per_sqft_year_max, 3),
            "unit": "kWh_th/sqft/yr" if inputs.saving_is_thermal_kwh else "kWh_elec/sqft/yr",
            "note": (
                "ASSUMPTION: Uniform over physics engine thermal load saving range"
                if inputs.saving_is_thermal_kwh
                else "ASSUMPTION: Uniform over LBNL/IIIT AC commercial study range"
            ),
        },
    ]
    if inputs.saving_is_thermal_kwh:
        assumptions.append(
            {
                "variable": "ac_cop",
                "distribution": "uniform",
                "low": inputs.cop_min,
                "high": inputs.cop_max,
                "unit": "COP",
                "note": "ASSUMPTION: Uniform over seasonal AC COP range (physics engine only)",
            }
        )
    else:
        assumptions.append(
            {
                "variable": "ac_cop",
                "distribution": "fixed (embedded in LBNL field kWh)",
                "low": 1.0,
                "high": 1.0,
                "unit": "-",
                "note": "ASSUMPTION note: LBNL saving range is already electrical kWh; COP is not re-applied",
            }
        )

    return MonteCarloResult(
        option_id=inputs.option_id,
        n_samples=n,
        seed=inputs.seed,
        prob_recovered=prob_recovered,
        p10_net_gain_rs=float(p10),
        p50_net_gain_rs=float(p50),
        p90_net_gain_rs=float(p90),
        tornado=tornado,
        assumptions=assumptions,
        samples={
            "cost_per_sqft": cost_sqft,
            "lifespan_years": lifespan_yr,
            "tariff_rs_per_kwh": tariff,
            "saving_kwh_sqft_yr": saving_kwh_sqft,
            "ac_cop": cop,
            "total_cost_rs": total_cost_rs,
            "total_saving_rs": total_saving_rs,
            "net_gain_rs": net_gain_rs,
        },
    )


def build_mc_inputs_from_materials(
    option_id: str,
    *,
    area_sqft: float,
    user_tariff_rs_per_kwh: float,
    roof_is_dark: bool = False,
    engine_thermal_kwh_per_sqft_yr: tuple[float, float] | None = None,
    n_samples: int = DEFAULT_N_SAMPLES,
    seed: int = DEFAULT_SEED,
) -> MonteCarloInputs | None:
    """Build MonteCarloInputs from config/materials.yaml; returns None if saving bounds unavailable."""
    options = load_materials().get("options", [])
    opt = next((o for o in options if o["id"] == option_id), None)
    if opt is None:
        raise KeyError(f"Unknown option id in config/materials.yaml: {option_id!r}")

    c_min_raw = opt.get("cost_per_sqft_min")
    c_max_raw = opt.get("cost_per_sqft_max")
    l_min_m = opt.get("life_months_min")
    l_max_m = opt.get("life_months_max")
    if c_max_raw is None or l_min_m is None or l_max_m is None:
        return None

    cost_min = 0.0 if c_min_raw is None else float(c_min_raw)
    cost_lower_assumed = c_min_raw is None
    cost_max = float(c_max_raw)
    life_min_yr = float(l_min_m) / 12.0
    life_max_yr = float(l_max_m) / 12.0

    if engine_thermal_kwh_per_sqft_yr is not None:
        s_min, s_max = float(engine_thermal_kwh_per_sqft_yr[0]), float(engine_thermal_kwh_per_sqft_yr[1])
        return MonteCarloInputs(
            option_id=option_id,
            area_sqft=area_sqft,
            cost_per_sqft_min=cost_min,
            cost_per_sqft_max=cost_max,
            lifespan_years_min=life_min_yr,
            lifespan_years_max=life_max_yr,
            user_tariff_rs_per_kwh=user_tariff_rs_per_kwh,
            saving_kwh_per_sqft_year_min=s_min,
            saving_kwh_per_sqft_year_max=s_max,
            saving_source="engine",
            saving_is_thermal_kwh=True,
            cost_lower_bound_assumed=cost_lower_assumed,
            n_samples=n_samples,
            seed=seed,
        )

    # Otherwise check verified LBNL savings in materials.yaml (currently cool_roof_paint only)
    if roof_is_dark and opt.get("saving_dark_roof_kwh_per_m2_year_min") is not None:
        s_min = float(opt["saving_dark_roof_kwh_per_m2_year_min"]) / SQFT_PER_M2
        s_max = float(opt["saving_dark_roof_kwh_per_m2_year_max"]) / SQFT_PER_M2
    elif opt.get("saving_kwh_per_sqft_year_min") is not None:
        s_min = float(opt["saving_kwh_per_sqft_year_min"])
        s_max = float(opt["saving_kwh_per_sqft_year_max"])
    else:
        return None

    return MonteCarloInputs(
        option_id=option_id,
        area_sqft=area_sqft,
        cost_per_sqft_min=cost_min,
        cost_per_sqft_max=cost_max,
        lifespan_years_min=life_min_yr,
        lifespan_years_max=life_max_yr,
        user_tariff_rs_per_kwh=user_tariff_rs_per_kwh,
        saving_kwh_per_sqft_year_min=s_min,
        saving_kwh_per_sqft_year_max=s_max,
        saving_source="lbnl",
        saving_is_thermal_kwh=False,
        cost_lower_bound_assumed=cost_lower_assumed,
        n_samples=n_samples,
        seed=seed,
    )
