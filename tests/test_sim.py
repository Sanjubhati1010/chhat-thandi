"""Offline unit tests for the Phase B physics engine (sim/).

All numerical material properties in this file are explicitly labelled DEMO-ONLY
test fixtures; config/layers.yaml itself retains null for unverified values.
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path

import numpy as np
import pytest

from sim.engine import SimulationConfig, run_simulation
from sim.layers import (
    InnerBoundaryCondition,
    LayerPropertyError,
    MaterialLayer,
    RoofAssembly,
    build_assembly,
    load_do_not_use_ids,
    load_layers,
    load_materials_library,
)
from sim.metrics import compute_degree_hours_reduction, compute_metrics
from sim.weather import (
    fetch_hourly_weather,
    find_hottest_7day_window,
    typical_hot_week,
)


def _demo_concrete_layer(*, reflectance: float = 0.30) -> MaterialLayer:
    return MaterialLayer(
        id="demo_concrete",
        name="DEMO-ONLY Concrete Slab Fixture",
        thickness_m=0.12,
        conductivity_W_mK=1.40,
        density_kg_m3=2300.0,
        specific_heat_J_kgK=880.0,
        solar_reflectance=reflectance,
        thermal_emittance=0.90,
        source="DEMO-ONLY placeholder",
        confidence="demo",
    )


def _demo_insulation_layer() -> MaterialLayer:
    return MaterialLayer(
        id="demo_insulation",
        name="DEMO-ONLY Insulation Fixture",
        thickness_m=0.05,
        conductivity_W_mK=0.04,
        density_kg_m3=35.0,
        specific_heat_J_kgK=1400.0,
        solar_reflectance=None,
        thermal_emittance=None,
        source="DEMO-ONLY placeholder",
        confidence="demo",
    )


def _constant_weather(
    hours: int,
    *,
    temp_C: float = 40.0,
    ghi: float = 0.0,
    wind: float = 2.0,
    cloud: float = 20.0,
    dew_point: float = 15.0,
    rh: float = 25.0,
) -> dict[str, object]:
    return {
        "latitude": 26.91,
        "longitude": 75.79,
        "timezone": "Asia/Kolkata",
        "time": [f"2024-05-01T{h % 24:02d}:00" for h in range(hours)],
        "temperature_2m": [temp_C] * hours,
        "relative_humidity_2m": [rh] * hours,
        "shortwave_radiation": [ghi] * hours,
        "wind_speed_10m": [wind] * hours,
        "cloud_cover": [cloud] * hours,
        "dew_point_2m": [dew_point] * hours,
    }


def _diurnal_weather(days: int = 7) -> dict[str, object]:
    hours = days * 24
    temps, ghi, wind, cloud, dew, rh, times = [], [], [], [], [], [], []
    for h in range(hours):
        d = h // 24
        hr = h % 24
        times.append(f"2024-05-{10 + d:02d}T{hr:02d}:00")
        temps.append(36.0 + 9.0 * math.sin(2.0 * math.pi * (hr - 9) / 24.0))
        ghi.append(max(0.0, 920.0 * math.sin(math.pi * (hr - 6) / 12.0)) if 6 <= hr <= 18 else 0.0)
        wind.append(2.5 + 1.2 * math.cos(2.0 * math.pi * hr / 24.0))
        cloud.append(15.0 + 10.0 * (d % 2))
        dew.append(14.0 + 2.0 * math.sin(2.0 * math.pi * hr / 24.0))
        rh.append(30.0)
    return {
        "latitude": 26.91,
        "longitude": 75.79,
        "timezone": "Asia/Kolkata",
        "time": times,
        "temperature_2m": temps,
        "relative_humidity_2m": rh,
        "shortwave_radiation": ghi,
        "wind_speed_10m": wind,
        "cloud_cover": cloud,
        "dew_point_2m": dew,
    }


def test_a_steady_state_flux_matches_analytic_u_value():
    """(a) Multilayer steady-state heat flux matches analytic U-value within 0.5%."""
    outer = _demo_insulation_layer()
    # Give outer insulation optical props since it is index 0
    outer_with_opt = MaterialLayer(
        id=outer.id,
        name=outer.name,
        thickness_m=outer.thickness_m,
        conductivity_W_mK=outer.conductivity_W_mK,
        density_kg_m3=outer.density_kg_m3,
        specific_heat_J_kgK=outer.specific_heat_J_kgK,
        solar_reflectance=0.5,
        thermal_emittance=0.9,
        source="DEMO-ONLY",
        confidence="demo",
    )
    inner = _demo_concrete_layer()
    h_in = 5.88
    h_out = 20.0
    t_out = 48.0
    t_in = 26.0

    assembly = RoofAssembly(
        layers=[outer_with_opt, inner],
        inner_boundary=InnerBoundaryCondition(mode="constant", air_temp_C=t_in, h_in_W_m2K=h_in),
    )
    u_analytic = assembly.analytic_u_value_W_m2K(h_out_W_m2K=h_out, h_in_W_m2K=h_in)
    expected_flux = u_analytic * (t_out - t_in)

    weather = _constant_weather(hours=48, temp_C=t_out, ghi=0.0)
    cfg = SimulationConfig(
        dt_seconds=300.0,
        spinup_days=7,
        outer_film_coeff_override_W_m2K=h_out,
        enable_longwave_sky=False,
    )
    res = run_simulation(assembly, weather, cfg)
    q_steady = float(res.q_room_in_W_m2[-1])

    rel_err = abs(q_steady - expected_flux) / abs(expected_flux)
    assert rel_err < 0.005, f"Steady flux {q_steady:.6f} vs analytic {expected_flux:.6f} (err={rel_err:.4%})"


def test_b_discrete_energy_conservation():
    """(b) Finite-volume heat storage change equals integrated net boundary heat flow."""
    outer = _demo_concrete_layer(reflectance=0.35)
    inner = _demo_insulation_layer()
    weather = _diurnal_weather(days=7)
    schedule = [27.0 + 1.5 * math.sin(2.0 * math.pi * h / 24.0) for h in range(168)]
    assembly = RoofAssembly(
        layers=[outer, inner],
        inner_boundary=InnerBoundaryCondition(mode="schedule", air_temp_C=schedule, h_in_W_m2K=5.88),
    )
    cfg = SimulationConfig(dt_seconds=300.0, spinup_days=3, enable_longwave_sky=True)
    res = run_simulation(assembly, weather, cfg)

    assert abs(res.energy_balance_error_J_m2) < 1e-4
    rel_err = abs(res.energy_balance_error_J_m2) / max(1.0, float(np.sum(np.abs(res.q_ext_in_W_m2)) * cfg.dt_seconds))
    assert rel_err < 1e-10


def test_c_step_change_single_slab_vs_analytic_series():
    """(c) Step boundary change on a single homogeneous slab matches exact Fourier series."""
    slab = MaterialLayer(
        id="demo_slab_step",
        name="DEMO-ONLY Homogeneous Slab",
        thickness_m=0.10,
        conductivity_W_mK=1.20,
        density_kg_m3=2000.0,
        specific_heat_J_kgK=900.0,
        solar_reflectance=0.3,
        thermal_emittance=0.9,
        source="DEMO-ONLY",
        confidence="demo",
    )
    L = float(slab.thickness_m)  # type: ignore[arg-type]
    k = float(slab.conductivity_W_mK)  # type: ignore[arg-type]
    alpha = k / (float(slab.density_kg_m3) * float(slab.specific_heat_J_kgK))  # type: ignore[arg-type]

    t_init = 20.0
    t_hot = 60.0
    t_room = 20.0

    # Large h_out and h_in approximate isothermal Dirichlet boundaries T(0,t)=60 C, T(L,t)=20 C.
    assembly = RoofAssembly(
        layers=[slab],
        inner_boundary=InnerBoundaryCondition(mode="constant", air_temp_C=t_room, h_in_W_m2K=1.0e7),
    )
    weather = _constant_weather(hours=4, temp_C=t_hot, ghi=0.0)
    cfg = SimulationConfig(
        dt_seconds=60.0,
        target_dx_m=0.002,
        spinup_days=0,
        initial_temp_C=t_init,
        outer_film_coeff_override_W_m2K=1.0e7,
        enable_longwave_sky=False,
    )
    res = run_simulation(assembly, weather, cfg)

    q_steady = k * (t_hot - t_room) / L
    # Evaluate Fourier series at mid-to-late transient steps (t >= 1800s where transient evolves rapidly)
    t_sec = (np.arange(res.q_room_in_W_m2.shape[0], dtype=float) + 1.0) * cfg.dt_seconds
    n_modes = np.arange(1, 80, dtype=float)[:, None]
    tau = ((n_modes * math.pi / L) ** 2) * alpha * t_sec[None, :]
    series_sum = np.sum(((-1.0) ** n_modes) * np.exp(-tau), axis=0)
    q_analytic = q_steady * (1.0 + 2.0 * series_sum)

    # Focus on t >= 1200s (avoid discrete Dirac impulse at t = dt)
    mask = t_sec >= 1200.0
    max_err_pct = float(np.max(np.abs(res.q_room_in_W_m2[mask] - q_analytic[mask])) / q_steady * 100.0)
    assert max_err_pct < 1.5, f"Transient step flux max error vs analytic series was {max_err_pct:.2f}%"


def test_d_mesh_and_timestep_convergence_table():
    """(d) Print convergence table halving dx and dt; changes must be under 1%."""
    slab = _demo_concrete_layer(reflectance=0.30)
    assembly = RoofAssembly(
        layers=[slab],
        inner_boundary=InnerBoundaryCondition(mode="constant", air_temp_C=28.0, h_in_W_m2K=5.88),
    )
    weather = _diurnal_weather(days=7)

    grid_cases = [
        ("baseline (dx=5mm, dt=300s)", 0.005, 300.0),
        ("halve dx (dx=2.5mm, dt=300s)", 0.0025, 300.0),
        ("halve dt (dx=5mm, dt=150s)", 0.005, 150.0),
        ("halve both (dx=2.5mm, dt=150s)", 0.0025, 150.0),
    ]
    rows: list[tuple[str, float, float, float]] = []
    for label, dx, dt in grid_cases:
        res = run_simulation(
            assembly,
            weather,
            SimulationConfig(dt_seconds=dt, target_dx_m=dx, spinup_days=3),
        )
        m = compute_metrics(res)
        rows.append(
            (
                label,
                float(m["peak_outer_surface_temp_C"]),
                float(m["peak_inner_surface_temp_C"]),
                float(m["roof_heat_gain_kWh_m2_day"]),
            )
        )

    base_out, base_in, base_kwh = rows[0][1], rows[0][2], rows[0][3]
    print("\n--- Convergence Table (DEMO-ONLY concrete slab, 7-day diurnal) ---")
    print(f"{'Case':34s} | {'PeakOut(C)':>10s} | {'PeakIn(C)':>9s} | {'Gain(kWh/m2/d)':>14s} | {'dGain(%)':>8s}")
    for label, p_out, p_in, kwh in rows:
        pct_out = abs(p_out - base_out) / abs(base_out) * 100.0
        pct_in = abs(p_in - base_in) / abs(base_in) * 100.0
        pct_kwh = abs(kwh - base_kwh) / abs(base_kwh) * 100.0
        print(f"{label:34s} | {p_out:10.4f} | {p_in:9.4f} | {kwh:14.5f} | {pct_kwh:7.3f}%")
        assert pct_out < 1.0
        assert pct_in < 1.0
        assert pct_kwh < 1.0


def test_e_null_property_raises_named_error():
    """(e) Unverified null options in config/layers.yaml and single missing props raise named errors."""
    import yaml

    layers_map = load_layers()
    materials = yaml.safe_load(Path("config/materials.yaml").read_text(encoding="utf-8"))["options"]
    for opt in materials:
        assert opt["id"] in layers_map, f"Missing {opt['id']} in config/layers.yaml"
    for extra in ("bare_concrete_slab", "white_cool_coating", "black_roof_coating", "under_slab_insulation"):
        assert extra in layers_map

    # Option layers stay null and refuse simulation naming the missing property
    assert layers_map["cool_roof_paint"].conductivity_W_mK is None
    assert layers_map["cool_roof_paint"].solar_reflectance is None
    with pytest.raises(LayerPropertyError) as exc_info:
        build_assembly(["cool_roof_paint"], validate=True)
    assert "thickness_m" in str(exc_info.value)

    # Validation layers populated in Phase C2 validate cleanly including optical_only & thermal_resistance
    val_asm = build_assembly(
        ["white_cool_coating", "bare_concrete_slab", "under_slab_insulation"],
        validate=True,
    )
    assert val_asm.effective_outer_optical() == (0.70, 0.90)
    assert val_asm.conduction_resistance_m2K_W() == pytest.approx(0.1524 / 1.58 + 1.94, rel=1e-6)

    # Optical-only layer at index > 0 or standalone without solid layer must be rejected
    with pytest.raises(LayerPropertyError):
        RoofAssembly([layers_map["white_cool_coating"]], InnerBoundaryCondition()).validate()
    with pytest.raises(LayerPropertyError):
        RoofAssembly(
            [layers_map["bare_concrete_slab"], layers_map["white_cool_coating"]],
            InnerBoundaryCondition(),
        ).validate()

    # Pure resistance + optical-only stack matches analytic steady-state U-value within 0.5%
    steady_res = run_simulation(
        RoofAssembly(
            [layers_map["white_cool_coating"], layers_map["bare_concrete_slab"], layers_map["under_slab_insulation"]],
            InnerBoundaryCondition(mode="constant", air_temp_C=25.0, h_in_W_m2K=5.88),
        ),
        _constant_weather(hours=48, temp_C=45.0, ghi=0.0),
        SimulationConfig(
            dt_seconds=300.0,
            spinup_days=7,
            outer_film_coeff_override_W_m2K=20.0,
            enable_longwave_sky=False,
        ),
    )
    expected_u = val_asm.analytic_u_value_W_m2K(h_out_W_m2K=20.0, h_in_W_m2K=5.88)
    assert abs(float(steady_res.q_room_in_W_m2[-1]) - expected_u * 20.0) / (expected_u * 20.0) < 0.005

    # Verify each required property produces an error explicitly naming that property
    for missing_prop in (
        "thickness_m",
        "conductivity_W_mK",
        "density_kg_m3",
        "specific_heat_J_kgK",
        "solar_reflectance",
        "thermal_emittance",
    ):
        kwargs = dict(
            id="partial_layer",
            name="Partial",
            thickness_m=0.10,
            conductivity_W_mK=1.0,
            density_kg_m3=2000.0,
            specific_heat_J_kgK=900.0,
            solar_reflectance=0.5,
            thermal_emittance=0.9,
            source="test",
            confidence="test",
        )
        kwargs[missing_prop] = None
        assembly = RoofAssembly(
            layers=[MaterialLayer(**kwargs)],  # type: ignore[arg-type]
            inner_boundary=InnerBoundaryCondition(),
        )
        with pytest.raises(LayerPropertyError) as err:
            run_simulation(assembly, _constant_weather(24))
        assert missing_prop in str(err.value)


def test_f_weather_cache_offline_and_typical_hot_week(tmp_path: Path, monkeypatch):
    """(f) Weather API response caches to data_cache/ and subsequent calls succeed offline."""
    # Build 14 days where days 4..10 (2024-05-05 .. 2024-05-11) are visibly hottest.
    n_hours = 14 * 24
    times = [f"2024-05-{1 + h // 24:02d}T{h % 24:02d}:00" for h in range(n_hours)]
    temps = []
    for h in range(n_hours):
        day = h // 24
        hr = h % 24
        peak_bonus = 6.0 if 4 <= day <= 10 else 0.0
        temps.append(33.0 + peak_bonus + 7.0 * math.sin(2.0 * math.pi * (hr - 9) / 24.0))

    fake_payload = {
        "latitude": 26.9124,
        "longitude": 75.7873,
        "timezone": "Asia/Kolkata",
        "hourly_units": {"wind_speed_10m": "km/h"},
        "hourly": {
            "time": times,
            "temperature_2m": temps,
            "relative_humidity_2m": [25.0] * n_hours,
            "shortwave_radiation": [400.0] * n_hours,
            "wind_speed_10m": [10.8] * n_hours,  # 10.8 km/h == 3.0 m/s
            "cloud_cover": [10.0] * n_hours,
            "dew_point_2m": [14.0] * n_hours,
        },
    }

    calls = {"n": 0}

    def _fake_urlopen(req, timeout=30.0):
        calls["n"] += 1
        return io.BytesIO(json.dumps(fake_payload).encode("utf-8"))

    monkeypatch.setattr("sim.weather.urllib.request.urlopen", _fake_urlopen)

    first = fetch_hourly_weather(
        26.9124,
        75.7873,
        "2024-04-01",
        "2024-06-30",
        cache_dir=tmp_path,
    )
    assert calls["n"] == 1
    assert first["cache_hit"] is False
    assert math.isclose(first["wind_speed_10m"][0], 3.0, rel_tol=1e-6)
    assert any(tmp_path.iterdir())

    # Block network completely; subsequent reads MUST succeed purely from disk cache
    def _fail_network(*args, **kwargs):
        raise AssertionError("Network should not be called when cache exists!")

    monkeypatch.setattr("sim.weather.urllib.request.urlopen", _fail_network)

    week = typical_hot_week(
        26.9124,
        75.7873,
        years=[2024],
        cache_dir=tmp_path,
        allow_network=False,
    )
    assert len(week["time"]) == 168
    assert week["start_date"] == "2024-05-05"
    assert week["end_date"] == "2024-05-11"

    # Also check cool vs baseline degree-hours reduction helper
    base_m = compute_metrics(
        run_simulation(
            RoofAssembly([_demo_concrete_layer(reflectance=0.30)], InnerBoundaryCondition(air_temp_C=28.0)),
            week,
            SimulationConfig(spinup_days=3),
        )
    )
    cool_m = compute_metrics(
        run_simulation(
            RoofAssembly([_demo_concrete_layer(reflectance=0.75)], InnerBoundaryCondition(air_temp_C=28.0)),
            week,
            SimulationConfig(spinup_days=3),
        )
    )
    dh = compute_degree_hours_reduction(base_m, cool_m, base_temp_C=32.0)
    assert dh["degree_hours_reduction"] > 0
    assert cool_m["peak_inner_surface_temp_C"] < base_m["peak_inner_surface_temp_C"]


def test_g_phase_c4_materials_library_do_not_use_null_thickness_and_xps_u_value(tmp_path: Path):
    """Phase C4: materials_library excludes do_not_use, null thickness raises error, XPS+RCC U-value matches hand calc."""
    lib = load_materials_library()
    do_not_use_ids = load_do_not_use_ids()
    assert do_not_use_ids == {"cberd_cement_plaster", "cberd_concrete_block_volumetric_heat"}
    for bad_id in do_not_use_ids:
        assert bad_id not in lib

    # All 6 expected sourced base materials are present (including soil proxy marked is_proxy=True)
    for expected_id in (
        "rcc_slab",
        "cement_mortar_dry",
        "dry_ceramic_tile",
        "fired_clay_brick_hand_moulded",
        "xps_foam",
        "common_earth_proxy",
    ):
        assert expected_id in lib
    assert lib["common_earth_proxy"].is_proxy is True
    assert lib["xps_foam"].is_proxy is False

    # Attempting to link a layer to a do_not_use entry must raise LayerPropertyError
    bad_layers = tmp_path / "bad_layers.yaml"
    bad_layers.write_text(
        """
layers:
  - id: "bad_plaster"
    name: "Bad Plaster"
    material_id: "cberd_cement_plaster"
    thickness_m: 0.02
    conductivity_W_mK: null
    density_kg_m3: null
    specific_heat_J_kgK: null
    solar_reflectance: 0.5
    thermal_emittance: 0.9
    source: null
    confidence: "unverified"
""",
        encoding="utf-8",
    )
    with pytest.raises(LayerPropertyError) as bad_exc:
        load_layers(bad_layers)
    assert "do_not_use" in str(bad_exc.value)

    # Linked options in config/layers.yaml have thickness_m=None + thickness_source='user_input'
    layers_map = load_layers()
    assert layers_map["xps_sheets"].material_id == "xps_foam"
    assert layers_map["xps_sheets"].thickness_m is None
    assert layers_map["xps_sheets"].thickness_source == "user_input"
    assert layers_map["xps_sheets"].conductivity_W_mK == pytest.approx(0.0321)

    assert len(layers_map["broken_china_mosaic"].components) == 2
    assert layers_map["broken_china_mosaic"].components[0].material_id == "dry_ceramic_tile"
    assert layers_map["broken_china_mosaic"].components[1].material_id == "cement_mortar_dry"
    assert all(c.thickness_m is None and c.thickness_source == "user_input" for c in layers_map["broken_china_mosaic"].components)

    assert len(layers_map["mud_phuska"].components) == 2
    assert layers_map["mud_phuska"].components[0].material_id == "fired_clay_brick_hand_moulded"
    assert layers_map["mud_phuska"].components[1].conductivity_W_mK is None  # mud layer stays null

    # Null thickness MUST raise LayerPropertyError naming thickness_m (no default thickness)
    with pytest.raises(LayerPropertyError) as xps_err:
        build_assembly(["white_cool_coating", "xps_sheets", "bare_concrete_slab"], validate=True)
    assert "thickness_m" in str(xps_err.value)

    with pytest.raises(LayerPropertyError) as mos_err:
        build_assembly(["white_cool_coating", "broken_china_mosaic", "bare_concrete_slab"], validate=True)
    assert "thickness_m" in str(mos_err.value)

    # Hand calculation for XPS (0.05 m user input) over RCC (0.1524 m), optical_only white top:
    # R_se = 1 / 20.0 = 0.050000 m2*K/W
    # R_xps = 0.05 / 0.0321 = 1.557632399 m2*K/W
    # R_rcc = 0.1524 / 1.58 = 0.096455696 m2*K/W
    # R_si = 1 / 5.88 = 0.170068027 m2*K/W
    # R_total = 1.874156122 m2*K/W -> U_hand = 0.533573482 W/(m2*K)
    # With dT = 45.0 - 25.0 = 20.0 K: q_hand = 10.67146964 W/m2
    xps_stack = build_assembly(
        ["white_cool_coating", "xps_sheets", "bare_concrete_slab"],
        InnerBoundaryCondition(mode="constant", air_temp_C=25.0, h_in_W_m2K=5.88),
        thickness_overrides={"xps_sheets": 0.05},
        validate=True,
    )
    r_hand = (1.0 / 20.0) + (0.05 / 0.0321) + (0.1524 / 1.58) + (1.0 / 5.88)
    u_hand = 1.0 / r_hand
    q_hand = u_hand * 20.0
    assert xps_stack.analytic_u_value_W_m2K(h_out_W_m2K=20.0, h_in_W_m2K=5.88) == pytest.approx(u_hand, rel=1e-9)

    steady = run_simulation(
        xps_stack,
        _constant_weather(hours=72, temp_C=45.0, ghi=0.0),
        SimulationConfig(
            dt_seconds=300.0,
            spinup_days=7,
            outer_film_coeff_override_W_m2K=20.0,
            enable_longwave_sky=False,
        ),
    )
    rel_err = abs(float(steady.q_room_in_W_m2[-1]) - q_hand) / q_hand
    assert rel_err < 0.005, f"XPS+RCC steady-state flux {steady.q_room_in_W_m2[-1]:.4f} vs hand {q_hand:.4f} ({rel_err:.4%})"
