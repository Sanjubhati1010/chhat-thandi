"""1-D finite-volume implicit transient roof conduction solver in pure NumPy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Sequence

import numpy as np

from sim.layers import RoofAssembly

# Exact thermodynamic & radiative constants
STEFAN_BOLTZMANN_W_M2K4 = 5.670374419e-8
"""Stefan-Boltzmann constant sigma [W/(m^2*K^4)], CODATA 2018 exact."""

CELSIUS_TO_KELVIN = 273.15
"""Exact Celsius-to-Kelvin additive offset [K]."""

# Exterior convective film law: h_conv = H_OUT_BASE + H_OUT_WIND_SLOPE * wind_speed
# Literature note: Standard linearized low-wind exterior flat-plate correlation
# h_c = 5.6 + 4.0 * v (Jurgens/Watmuff/Duffie & Beckman, Solar Engineering of
# Thermal Processes, Chapter 6). TODO source: verify slope/intercept for Indian roof roughness.
H_OUT_BASE_W_M2K = 5.6
"""Zero-wind exterior convective heat transfer intercept [W/(m^2*K)]. Literature: Watmuff/Duffie & Beckman; TODO source for rough masonry."""

H_OUT_WIND_SLOPE_J_M3K = 4.0
"""Exterior convective wind speed coefficient [W/(m^2*K)/(m/s)]. Literature: Watmuff/Duffie & Beckman; TODO source for parapet shading."""

# Berdahl & Martin (1984) clear-sky emissivity correlation (Solar Energy 32(5):663-671):
# eps_clear = A0 + A1 * (T_dp_C / 100) + A2 * (T_dp_C / 100)^2
# Cloud-cover correction factor (Martin & Berdahl 1984 / Clark & Allen):
# C_cloud = 1 + 0.0224*n + 0.0035*n^2 + 0.00028*n^3 with sky cover tenths n = 10 * (cloud_pct / 100).
# TODO source: verify cloud-cover weight against IMD/Jaipur pyrgeometer clear/dusty-sky observations.
SKY_EPS_A0 = 0.711
"""Clear-sky emissivity constant intercept at T_dp = 0 C [-]. Source: Berdahl & Martin (1984)."""

SKY_EPS_A1 = 0.56
"""Clear-sky emissivity linear dew-point coefficient [1/100 K]. Source: Berdahl & Martin (1984)."""

SKY_EPS_A2 = 0.73
"""Clear-sky emissivity quadratic dew-point coefficient [1/100 K]^2. Source: Berdahl & Martin (1984)."""

SKY_CLOUD_C1 = 0.0224
"""Opaque cloud fraction tenths linear modifier [-]. Source: Martin & Berdahl (1984)."""

SKY_CLOUD_C2 = 0.0035
"""Opaque cloud fraction tenths quadratic modifier [-]. Source: Martin & Berdahl (1984)."""

SKY_CLOUD_C3 = 0.00028
"""Opaque cloud fraction tenths cubic modifier [-]. Source: Martin & Berdahl (1984)."""

# Default numerical discretization controls
DEFAULT_DT_SECONDS = 300.0
"""Default implicit time step [s] (5 minutes)."""

DEFAULT_TARGET_DX_M = 0.005
"""Default finite-volume cell size target [m] (5 mm)."""

DEFAULT_MIN_CELLS_PER_LAYER = 2
"""Minimum control volumes allocated to any single material layer [-]."""

DEFAULT_SPINUP_DAYS = 3
"""Minimum periodic spin-up days simulated prior to reporting window [days]."""

DEFAULT_PICARD_ITERS = 3
"""Fixed-point Picard sub-iterations per step for T^4 outer longwave linearization [-]."""


@dataclass(frozen=True)
class SimulationConfig:
    """Numerical and boundary model controls for 1-D finite-volume roof simulation."""

    dt_seconds: float = DEFAULT_DT_SECONDS
    target_dx_m: float = DEFAULT_TARGET_DX_M
    min_cells_per_layer: int = DEFAULT_MIN_CELLS_PER_LAYER
    spinup_days: int = DEFAULT_SPINUP_DAYS
    picard_iters: int = DEFAULT_PICARD_ITERS
    initial_temp_C: float | None = None
    outer_film_coeff_override_W_m2K: float | None = None
    enable_longwave_sky: bool = True
    time_scheme: Literal["backward_euler", "crank_nicolson"] = "backward_euler"


@dataclass
class SimulationResult:
    """Discrete sub-step trajectories and energy audit from a RoofAssembly run."""

    dt_seconds: float
    spinup_steps: int
    time_hours: np.ndarray
    t_surface_out_C: np.ndarray
    t_surface_in_C: np.ndarray
    q_room_in_W_m2: np.ndarray
    q_ext_in_W_m2: np.ndarray
    t_air_out_C: np.ndarray
    t_air_in_C: np.ndarray
    ghi_W_m2: np.ndarray
    final_cell_temps_C: np.ndarray
    cell_dx_m: np.ndarray
    cell_capacitance_J_m2K: np.ndarray
    stored_energy_change_J_m2: float
    net_boundary_energy_J_m2: float
    energy_balance_error_J_m2: float


def compute_convective_h_out(wind_speed_m_s: np.ndarray | float) -> np.ndarray | float:
    """Linear low-wind exterior convective film coefficient h_conv [W/(m^2*K)]."""
    v = np.maximum(np.asarray(wind_speed_m_s, dtype=float), 0.0)
    h = H_OUT_BASE_W_M2K + H_OUT_WIND_SLOPE_J_M3K * v
    return float(h) if np.isscalar(wind_speed_m_s) else h


def estimate_sky_temperature_C(
    air_temp_C: np.ndarray | float,
    dew_point_C: np.ndarray | float,
    cloud_cover_pct: np.ndarray | float,
) -> np.ndarray | float:
    """Estimate effective radiative sky temperature [C] via Berdahl & Martin (1984)."""
    t_air_k = np.asarray(air_temp_C, dtype=float) + CELSIUS_TO_KELVIN
    tdp_scaled = np.asarray(dew_point_C, dtype=float) / 100.0
    eps_clear = SKY_EPS_A0 + SKY_EPS_A1 * tdp_scaled + SKY_EPS_A2 * (tdp_scaled ** 2)
    eps_clear = np.clip(eps_clear, 0.45, 1.0)

    n_tenths = np.clip(np.asarray(cloud_cover_pct, dtype=float), 0.0, 100.0) / 10.0
    c_cloud = (
        1.0
        + SKY_CLOUD_C1 * n_tenths
        + SKY_CLOUD_C2 * (n_tenths ** 2)
        + SKY_CLOUD_C3 * (n_tenths ** 3)
    )
    eps_sky = np.clip(eps_clear * c_cloud, 0.45, 1.0)
    t_sky_c = (eps_sky ** 0.25) * t_air_k - CELSIUS_TO_KELVIN
    return float(t_sky_c) if np.isscalar(air_temp_C) else t_sky_c


def _solve_tridiagonal_thomas(
    sub_diag: np.ndarray,
    main_diag: np.ndarray,
    super_diag: np.ndarray,
    rhs: np.ndarray,
) -> np.ndarray:
    """Pure NumPy O(N) Thomas algorithm for strictly diagonally dominant tridiagonal matrices."""
    n = main_diag.shape[0]
    if n == 1:
        return np.array([rhs[0] / main_diag[0]], dtype=float)

    c_prime = np.empty(n - 1, dtype=float)
    d_prime = np.empty(n, dtype=float)

    c_prime[0] = super_diag[0] / main_diag[0]
    d_prime[0] = rhs[0] / main_diag[0]

    for i in range(1, n - 1):
        denom = main_diag[i] - sub_diag[i - 1] * c_prime[i - 1]
        c_prime[i] = super_diag[i] / denom
        d_prime[i] = (rhs[i] - sub_diag[i - 1] * d_prime[i - 1]) / denom

    denom_last = main_diag[n - 1] - sub_diag[n - 2] * c_prime[n - 2]
    d_prime[n - 1] = (rhs[n - 1] - sub_diag[n - 2] * d_prime[n - 2]) / denom_last

    x = np.empty(n, dtype=float)
    x[n - 1] = d_prime[n - 1]
    for i in range(n - 2, -1, -1):
        x[i] = d_prime[i] - c_prime[i] * x[i + 1]
    return x


def _discretize_assembly(
    assembly: RoofAssembly,
    target_dx_m: float,
    min_cells_per_layer: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]:
    """Split each solid layer into uniform finite volumes.

    Optical-only layers contribute zero thermal resistance/capacitance (their reflectance
    and emittance override the outer surface). Layers defined by ``thermal_resistance_m2K_W``
    contribute pure thermal resistance with negligible heat capacity either at interior
    interfaces, at the outer face, or below the innermost solid layer (``trailing_r_inner``).

    Returns (dx_arr, k_arr, cap_arr, k_iface, leading_r_outer, trailing_r_inner).
    """
    dx_list: list[float] = []
    k_list: list[float] = []
    cap_list: list[float] = []
    gap_r_before_cell: dict[int, float] = {}
    pending_r = 0.0
    leading_r_outer = 0.0

    for layer in assembly.layers:
        if layer.optical_only:
            continue
        if layer.thermal_resistance_m2K_W is not None:
            r_val = float(layer.thermal_resistance_m2K_W)
            if not dx_list:
                leading_r_outer += r_val
            else:
                pending_r += r_val
            continue

        L = float(layer.thickness_m)  # type: ignore[arg-type]
        k = float(layer.conductivity_W_mK)  # type: ignore[arg-type]
        rho = float(layer.density_kg_m3)  # type: ignore[arg-type]
        cp = float(layer.specific_heat_J_kgK)  # type: ignore[arg-type]
        n_cells = max(min_cells_per_layer, int(np.ceil(L / target_dx_m)))
        dx = L / n_cells
        if pending_r > 0.0 and dx_list:
            gap_r_before_cell[len(dx_list)] = pending_r
            pending_r = 0.0
        for _ in range(n_cells):
            dx_list.append(dx)
            k_list.append(k)
            cap_list.append(rho * cp * dx)

    trailing_r_inner = pending_r
    dx_arr = np.asarray(dx_list, dtype=float)
    k_arr = np.asarray(k_list, dtype=float)
    cap_arr = np.asarray(cap_list, dtype=float)

    # Inter-cell conductance between centers i and i+1 preserves exact serial resistance.
    if dx_arr.size > 1:
        r_iface = 0.5 * (dx_arr[:-1] / k_arr[:-1]) + 0.5 * (dx_arr[1:] / k_arr[1:])
        for cell_idx, extra_r in gap_r_before_cell.items():
            r_iface[cell_idx - 1] += extra_r
        k_iface = 1.0 / r_iface
    else:
        k_iface = np.empty(0, dtype=float)

    return dx_arr, k_arr, cap_arr, k_iface, leading_r_outer, trailing_r_inner


def _resample_hourly_to_steps(
    hourly_weather: dict[str, Any],
    inner_temp_hourly: np.ndarray,
    dt_seconds: float,
) -> dict[str, np.ndarray]:
    """Piecewise-linearly interpolate hourly weather onto sub-steps (dt_seconds)."""
    n_hours = len(hourly_weather["temperature_2m"])
    if n_hours < 1:
        raise ValueError("Weather dictionary must contain at least 1 hour.")
    if abs(3600.0 % dt_seconds) > 1e-6:
        raise ValueError(f"dt_seconds ({dt_seconds}) must evenly divide 3600 seconds.")

    steps_per_hour = int(round(3600.0 / dt_seconds))
    total_steps = n_hours * steps_per_hour
    t_steps_hr = (np.arange(total_steps, dtype=float) + 0.5) * (dt_seconds / 3600.0)
    hour_grid = np.arange(n_hours, dtype=float) + 0.5

    def _interp(arr_like: Sequence[float] | np.ndarray) -> np.ndarray:
        arr = np.asarray(arr_like, dtype=float)
        return np.interp(t_steps_hr, hour_grid, arr)

    # Linearly interpolate air temp, wind, cloud, dew point, indoor schedule;
    # hold solar GHI nonnegative after interpolation.
    return {
        "time_hours": t_steps_hr,
        "t_air_C": _interp(hourly_weather["temperature_2m"]),
        "rh_pct": np.clip(_interp(hourly_weather["relative_humidity_2m"]), 0.0, 100.0),
        "ghi_W_m2": np.maximum(_interp(hourly_weather["shortwave_radiation"]), 0.0),
        "wind_m_s": np.maximum(_interp(hourly_weather["wind_speed_10m"]), 0.0),
        "cloud_pct": np.clip(_interp(hourly_weather["cloud_cover"]), 0.0, 100.0),
        "dew_point_C": _interp(hourly_weather["dew_point_2m"]),
        "t_in_C": _interp(inner_temp_hourly),
    }


def _prepend_spinup(
    series_dict: dict[str, np.ndarray],
    spinup_days: int,
    dt_seconds: float,
) -> tuple[dict[str, np.ndarray], int]:
    """Repeat the first 24 hours (or full available span if < 24h) spinup_days times."""
    if spinup_days <= 0:
        return series_dict, 0
    steps_per_day = int(round(86400.0 / dt_seconds))
    n_avail = series_dict["t_air_C"].shape[0]
    if n_avail >= steps_per_day:
        cycle_len = steps_per_day
    else:
        cycle_len = n_avail

    spinup_steps = spinup_days * cycle_len
    out: dict[str, np.ndarray] = {}
    for key, arr in series_dict.items():
        if key == "time_hours":
            continue
        spin_block = np.tile(arr[:cycle_len], spinup_days)
        out[key] = np.concatenate([spin_block, arr])

    out["time_hours"] = series_dict["time_hours"]
    return out, spinup_steps


def run_simulation(
    assembly: RoofAssembly,
    hourly_weather: dict[str, Any],
    config: SimulationConfig | None = None,
) -> SimulationResult:
    """Run 1-D finite-volume implicit transient thermal simulation over hourly_weather.

    Raises LayerPropertyError if any layer lacks required thermal/optical properties.
    Prepends ``config.spinup_days`` (default 3 days) before extracting output series.
    """
    cfg = config or SimulationConfig()
    n_hours = len(hourly_weather["temperature_2m"])
    assembly.validate(require_outer_optical=True, expected_hours=n_hours)

    if assembly.inner_boundary.mode == "constant":
        t_in_hourly = np.full(n_hours, float(assembly.inner_boundary.air_temp_C), dtype=float)
    else:
        t_in_hourly = np.asarray(assembly.inner_boundary.air_temp_C, dtype=float)

    sub_main = _resample_hourly_to_steps(hourly_weather, t_in_hourly, cfg.dt_seconds)
    sub_all, spinup_steps = _prepend_spinup(sub_main, cfg.spinup_days, cfg.dt_seconds)

    dx_arr, k_arr, cap_arr, k_iface, leading_r_outer, trailing_r_inner = _discretize_assembly(
        assembly, cfg.target_dx_m, cfg.min_cells_per_layer
    )
    m = dx_arr.size

    # Half-cell conductances at outermost solid boundary and innermost solid boundary.
    # Pure-resistive layers with negligible heat capacity sit cleanly in series.
    r_surf_out = (0.5 * dx_arr[0] / k_arr[0]) + leading_r_outer
    k_surf_out = 1.0 / r_surf_out
    k_surf_in_solid = 2.0 * k_arr[-1] / dx_arr[-1]
    h_in = float(assembly.inner_boundary.h_in_W_m2K)
    r_inner_downstream = trailing_r_inner + (1.0 / h_in)
    u_in_cell = 1.0 / (r_inner_downstream + (1.0 / k_surf_in_solid))

    outer_refl, emittance = assembly.effective_outer_optical()
    solar_abs = 1.0 - outer_refl

    # Precompute exterior air & sky forcing arrays
    t_air = sub_all["t_air_C"]
    t_in = sub_all["t_in_C"]
    ghi = sub_all["ghi_W_m2"]
    if cfg.outer_film_coeff_override_W_m2K is not None:
        h_conv_arr = np.full_like(t_air, float(cfg.outer_film_coeff_override_W_m2K))
    else:
        h_conv_arr = compute_convective_h_out(sub_all["wind_m_s"])

    if cfg.enable_longwave_sky:
        t_sky_arr = estimate_sky_temperature_C(
            t_air, sub_all["dew_point_C"], sub_all["cloud_pct"]
        )
    else:
        t_sky_arr = t_air

    total_steps = t_air.shape[0]
    init_t = (
        float(cfg.initial_temp_C)
        if cfg.initial_temp_C is not None
        else float(0.5 * (t_air[0] + t_in[0]))
    )
    t_cells = np.full(m, init_t, dtype=float)
    t_s_out_guess = float(t_cells[0])

    # Preallocate post-spinup output arrays
    out_steps = total_steps - spinup_steps
    t_s_out_series = np.empty(out_steps, dtype=float)
    t_s_in_series = np.empty(out_steps, dtype=float)
    q_room_series = np.empty(out_steps, dtype=float)
    q_ext_series = np.empty(out_steps, dtype=float)

    # Energy audit over post-spinup window
    stored_energy_start = 0.0
    net_boundary_energy = 0.0

    # Time-marching (theta = 1.0 Backward Euler, theta = 0.5 Crank-Nicolson)
    theta = 1.0 if cfg.time_scheme == "backward_euler" else 0.5
    dt = float(cfg.dt_seconds)
    cap_over_dt = cap_arr / dt

    # Static interior tridiagonal template
    base_sub = -theta * k_iface if m > 1 else np.empty(0, dtype=float)
    base_sup = -theta * k_iface if m > 1 else np.empty(0, dtype=float)
    base_main = cap_over_dt.copy()
    if m > 1:
        base_main[:-1] += theta * k_iface
        base_main[1:] += theta * k_iface
    base_main[-1] += theta * u_in_cell

    # Track previous-step exterior values for optional Crank-Nicolson averaging
    prev_u_ext = 0.0
    prev_t_ext_eff = t_air[0]

    for step in range(total_steps):
        if step == spinup_steps:
            stored_energy_start = float(np.sum(cap_arr * t_cells))

        h_conv = float(h_conv_arr[step])
        t_a = float(t_air[step])
        t_sky = float(t_sky_arr[step])
        g = float(ghi[step])
        t_room_cur = float(t_in[step])
        t_room_prev = float(t_in[step - 1]) if step > 0 else t_room_cur

        # Explicit diffusion & inner BC contribution from step n when theta < 1
        rhs_static = cap_over_dt * t_cells
        if theta < 1.0:
            one_minus_t = 1.0 - theta
            if m > 1:
                flux_prev = k_iface * (t_cells[1:] - t_cells[:-1])
                rhs_static[:-1] += one_minus_t * flux_prev
                rhs_static[1:] -= one_minus_t * flux_prev
            rhs_static[-1] -= one_minus_t * u_in_cell * (t_cells[-1] - t_room_prev)
            rhs_static[0] += one_minus_t * prev_u_ext * (prev_t_ext_eff - t_cells[0])

        rhs_static[-1] += theta * u_in_cell * t_room_cur

        # Picard sub-iterations for T^4 sky radiation linearization around updated T_s_out
        t_next = t_cells
        u_ext = h_conv
        t_ext_eff = t_a
        t_s_out_cur = t_s_out_guess
        iters = cfg.picard_iters if cfg.enable_longwave_sky else 1

        for _ in range(iters):
            if cfg.enable_longwave_sky:
                t_s_k = t_s_out_cur + CELSIUS_TO_KELVIN
                t_sky_k = t_sky + CELSIUS_TO_KELVIN
                h_rad = (
                    emittance
                    * STEFAN_BOLTZMANN_W_M2K4
                    * (t_s_k * t_s_k + t_sky_k * t_sky_k)
                    * (t_s_k + t_sky_k)
                )
            else:
                h_rad = 0.0

            h_ext = h_conv + h_rad
            t_ext_eff = (solar_abs * g + h_conv * t_a + h_rad * t_sky) / h_ext
            u_ext = 1.0 / ((1.0 / h_ext) + (1.0 / k_surf_out))

            main_diag = base_main.copy()
            main_diag[0] += theta * u_ext
            rhs = rhs_static.copy()
            rhs[0] += theta * u_ext * t_ext_eff

            t_next = _solve_tridiagonal_thomas(base_sub, main_diag, base_sup, rhs)
            t_s_out_cur = (h_ext * t_ext_eff + k_surf_out * float(t_next[0])) / (h_ext + k_surf_out)

        # Evaluate consistent step fluxes at theta-weighted temperatures
        t_eval = theta * t_next + (1.0 - theta) * t_cells
        q_ext_step = u_ext * (t_ext_eff - float(t_eval[0])) if theta == 1.0 else (
            theta * u_ext * (t_ext_eff - float(t_next[0]))
            + (1.0 - theta) * prev_u_ext * (prev_t_ext_eff - float(t_cells[0]))
        )
        t_s_out_final = t_s_out_cur
        # Slab underside / inner-face temperature (above any trailing_r_inner insulation)
        g_downstream = 1.0 / r_inner_downstream
        t_s_in_final = (g_downstream * t_room_cur + k_surf_in_solid * float(t_next[-1])) / (
            g_downstream + k_surf_in_solid
        )
        q_room_step = (
            u_in_cell * (float(t_next[-1]) - t_room_cur)
            if theta == 1.0
            else theta * u_in_cell * (float(t_next[-1]) - t_room_cur)
            + (1.0 - theta) * u_in_cell * (float(t_cells[-1]) - t_room_prev)
        )

        prev_u_ext = u_ext
        prev_t_ext_eff = t_ext_eff
        t_cells = t_next
        t_s_out_guess = t_s_out_final

        if step >= spinup_steps:
            out_idx = step - spinup_steps
            t_s_out_series[out_idx] = t_s_out_final
            t_s_in_series[out_idx] = t_s_in_final
            q_room_series[out_idx] = q_room_step
            q_ext_series[out_idx] = q_ext_step
            net_boundary_energy += (q_ext_step - q_room_step) * dt

    stored_energy_end = float(np.sum(cap_arr * t_cells))
    stored_delta = stored_energy_end - stored_energy_start
    energy_err = stored_delta - net_boundary_energy

    return SimulationResult(
        dt_seconds=dt,
        spinup_steps=spinup_steps,
        time_hours=sub_main["time_hours"],
        t_surface_out_C=t_s_out_series,
        t_surface_in_C=t_s_in_series,
        q_room_in_W_m2=q_room_series,
        q_ext_in_W_m2=q_ext_series,
        t_air_out_C=sub_main["t_air_C"],
        t_air_in_C=sub_main["t_in_C"],
        ghi_W_m2=sub_main["ghi_W_m2"],
        final_cell_temps_C=t_cells.copy(),
        cell_dx_m=dx_arr,
        cell_capacitance_J_m2K=cap_arr,
        stored_energy_change_J_m2=stored_delta,
        net_boundary_energy_J_m2=net_boundary_energy,
        energy_balance_error_J_m2=energy_err,
    )
