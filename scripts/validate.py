"""Phase C2 validation harness against LBNL/IIIT Satyam Learning Center (Hyderabad, 2006) data.

STRICT RULES:
1. Never invent material properties: reads config/layers.yaml and refuses to run
   if any required property of the validation layers is still null.
2. Calibrates PDF-missing building unknowns (T_plenum in [20, 30] C, R_ins in [1.36, 2.52] m2K/W)
   ONLY on Phase I, freezes them, and predicts Phases II and III blindly with zero retuning.
3. Primary metric: max roof outer-surface temperature (nearly independent of indoor assumptions).
   Secondary metric: peak flux at slab/insulation interface (sensor between slab underside
   and under-slab insulation per PDF pp.32, 34).
4. Uses Open-Meteo 2006 gridded reanalysis (cached under data_cache/).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sim.engine import SimulationConfig, run_simulation
from sim.layers import (
    DEFAULT_H_IN_W_M2K,
    InnerBoundaryCondition,
    MaterialLayer,
    REQUIRED_OUTER_SURFACE_PROPERTIES,
    REQUIRED_THERMAL_PROPERTIES,
    RoofAssembly,
    load_layers,
)
from sim.metrics import compute_metrics
from sim.weather import fetch_hourly_weather

VALIDATION_CASES_PATH = ROOT_DIR / "config" / "validation_cases.yaml"
REPORT_PATH = ROOT_DIR / "reports" / "validation_report.md"
PLOT_PATH = ROOT_DIR / "reports" / "validation_plot.png"

_REQUIRED_VALIDATION_LAYERS: tuple[str, ...] = (
    "bare_concrete_slab",
    "white_cool_coating",
    "black_roof_coating",
    "under_slab_insulation",
)

T_PLENUM_MIN_C = 20.0
T_PLENUM_MAX_C = 30.0
R_INS_MIN_M2K_W = 1.36  # 1.94 - 30%
R_INS_MAX_M2K_W = 2.52  # 1.94 + 30%


def _find_missing_layer_properties(layers_map: dict[str, MaterialLayer]) -> list[dict[str, Any]]:
    """Return any missing null required properties across the 4 validation layers."""
    missing: list[dict[str, Any]] = []
    for lid in _REQUIRED_VALIDATION_LAYERS:
        layer = layers_map.get(lid)
        if layer is None:
            missing.append({"layer_id": lid, "property": "<entire layer missing>", "needed_for": "validation"})
            continue
        if layer.optical_only:
            needed_props = list(REQUIRED_OUTER_SURFACE_PROPERTIES)
        elif layer.thermal_resistance_m2K_W is not None:
            needed_props = ["thermal_resistance_m2K_W"]
        else:
            needed_props = list(REQUIRED_THERMAL_PROPERTIES) + list(REQUIRED_OUTER_SURFACE_PROPERTIES)

        for prop in needed_props:
            if getattr(layer, prop) is None:
                missing.append({"layer_id": lid, "property": prop, "needed_for": layer.needed_for or ""})
    return missing


def _build_stack(
    layers_map: dict[str, MaterialLayer],
    layer_ids: list[str],
    *,
    t_plenum_C: float,
    r_ins_m2K_W: float,
    outer_reflectance_override: float | None = None,
    outer_reflectance_shift: float = 0.0,
    outer_emittance_override: float | None = None,
    concrete_k_override: float | None = None,
) -> RoofAssembly:
    """Build RoofAssembly from layer_ids with clean override hooks for sensitivity & calibration."""
    layers: list[MaterialLayer] = []
    for idx, lid in enumerate(layer_ids):
        base = layers_map[lid]
        refl = base.solar_reflectance
        emit = base.thermal_emittance
        cond = base.conductivity_W_mK
        r_val = base.thermal_resistance_m2K_W

        if idx == 0:
            if outer_reflectance_override is not None:
                refl = float(outer_reflectance_override)
            elif refl is not None and outer_reflectance_shift != 0.0:
                refl = max(0.0, min(1.0, float(refl) + outer_reflectance_shift))
            if outer_emittance_override is not None:
                emit = float(outer_emittance_override)

        if lid == "bare_concrete_slab" and concrete_k_override is not None:
            cond = float(concrete_k_override)

        if lid == "under_slab_insulation":
            r_val = float(r_ins_m2K_W)

        layers.append(
            MaterialLayer(
                id=base.id,
                name=base.name,
                thickness_m=base.thickness_m,
                conductivity_W_mK=cond,
                density_kg_m3=base.density_kg_m3,
                specific_heat_J_kgK=base.specific_heat_J_kgK,
                solar_reflectance=refl,
                thermal_emittance=emit,
                source=base.source,
                confidence=base.confidence,
                needed_for=base.needed_for,
                optical_only=base.optical_only,
                thermal_resistance_m2K_W=r_val,
            )
        )

    inner_bc = InnerBoundaryCondition(
        mode="constant",
        air_temp_C=float(t_plenum_C),
        h_in_W_m2K=DEFAULT_H_IN_W_M2K,
    )
    return RoofAssembly(layers=layers, inner_boundary=inner_bc)


def _shift_weather_temp(weather: dict[str, Any], delta_C: float) -> dict[str, Any]:
    if delta_C == 0.0:
        return weather
    shifted = dict(weather)
    shifted["temperature_2m"] = [float(t) + delta_C for t in weather["temperature_2m"]]
    return shifted


def _calibrate_phase_1(
    layers_map: dict[str, MaterialLayer],
    phase_1_weather: dict[str, Any],
    phase_1_spec: dict[str, Any],
) -> tuple[float, float, bool, bool]:
    """Coarse-to-fine grid search ONLY on Phase I strictly within bounds.

    Stage 1 explores 5 x 5 points spanning [20, 30] C and [1.36, 2.52] m2K/W at
    target_dx_m=0.015 m; Stage 2 refines a 3 x 3 neighborhood around the Stage 1
    optimum at target_dx_m=0.005 m (production mesh).
    """
    meas_t = float(phase_1_spec["buildings"]["west"]["max_surface_temp_C"])
    meas_flux_mean = 0.5 * (
        float(phase_1_spec["buildings"]["west"]["peak_flux_slab_insulation_interface_W_m2"])
        + float(phase_1_spec["buildings"]["east"]["peak_flux_slab_insulation_interface_W_m2"])
    )
    layer_ids = list(phase_1_spec["buildings"]["west"]["layer_ids"])

    def _eval_pair(t_p: float, r_ins: float, dx_m: float) -> float:
        asm = _build_stack(
            layers_map,
            layer_ids,
            t_plenum_C=t_p,
            r_ins_m2K_W=r_ins,
        )
        m = compute_metrics(
            run_simulation(asm, phase_1_weather, SimulationConfig(dt_seconds=300.0, target_dx_m=dx_m, spinup_days=3))
        )
        err_t = (float(m["peak_outer_surface_temp_C"]) - meas_t) / meas_t
        peak_flux = float(max(m["hourly_heat_flux_in_W_m2"]))
        err_q = (peak_flux - meas_flux_mean) / meas_flux_mean
        return err_t * err_t + err_q * err_q

    best_loss = float("inf")
    best_tp = 25.0
    best_r = 1.94

    # Stage 1: coarse 5x5 across full bounds
    for t_p in np.linspace(T_PLENUM_MIN_C, T_PLENUM_MAX_C, 5):
        for r_ins in np.linspace(R_INS_MIN_M2K_W, R_INS_MAX_M2K_W, 5):
            loss = _eval_pair(float(t_p), float(r_ins), 0.015)
            if loss < best_loss:
                best_loss = loss
                best_tp = float(t_p)
                best_r = float(r_ins)

    # Stage 2: fine 3x3 at full dx=0.005 m clamped to exact bounds
    tp_cand = np.unique(np.clip([best_tp - 1.25, best_tp, best_tp + 1.25], T_PLENUM_MIN_C, T_PLENUM_MAX_C))
    r_cand = np.unique(np.clip([best_r - 0.15, best_r, best_r + 0.15], R_INS_MIN_M2K_W, R_INS_MAX_M2K_W))
    best_loss = float("inf")
    for t_p in tp_cand:
        for r_ins in r_cand:
            loss = _eval_pair(float(t_p), float(r_ins), 0.005)
            if loss < best_loss:
                best_loss = loss
                best_tp = float(t_p)
                best_r = float(r_ins)

    print(f"[Calibrated Phase I] T_plenum={best_tp:.2f} C, R_ins={best_r:.2f} m2K/W", flush=True)
    tp_hit_bound = abs(best_tp - T_PLENUM_MIN_C) < 1e-6 or abs(best_tp - T_PLENUM_MAX_C) < 1e-6
    r_hit_bound = abs(best_r - R_INS_MIN_M2K_W) < 1e-6 or abs(best_r - R_INS_MAX_M2K_W) < 1e-6
    return best_tp, best_r, tp_hit_bound, r_hit_bound


def _draw_comparison_plot(rows: list[dict[str, Any]], out_path: Path) -> None:
    """Render side-by-side Predicted vs Measured PNG chart using Pillow."""
    w, h = 980, 450
    img = Image.new("RGB", (w, h), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    panels = [
        ("PRIMARY: Max Outer Surface Temp (C)", "meas_temp_C", "pred_temp_C", 80.0, (55, 50, 455, 375)),
        ("SECONDARY: Peak Slab/Insulation Flux (W/m2)", "meas_flux_W_m2", "pred_flux_W_m2", 30.0, (525, 50, 925, 375)),
    ]
    for title, m_key, p_key, max_val, (x0, y0, x1, y1) in panels:
        draw.text((x0, 18), title, fill="#1F4E79")
        draw.rectangle([x0, y0, x1, y1], outline="#999999", width=1)
        # Grid ticks
        for frac in (0.25, 0.50, 0.75):
            gy = int(y1 - frac * (y1 - y0 - 10))
            draw.line([(x0, gy), (x1, gy)], fill="#EEEEEE", width=1)
            draw.text((x0 - 38, gy - 6), f"{max_val * frac:.0f}", fill="#666666")
        n = len(rows)
        group_w = (x1 - x0) / max(n, 1)
        bar_w = max(8, int(group_w * 0.30))
        for i, row in enumerate(rows):
            cx = int(x0 + (i + 0.5) * group_w)
            mv = float(row[m_key])
            pv = float(row[p_key])
            mh = int(min(max(mv / max_val, 0.0), 1.0) * (y1 - y0 - 10))
            ph = int(min(max(pv / max_val, 0.0), 1.0) * (y1 - y0 - 10))
            draw.rectangle([cx - bar_w - 2, y1 - mh, cx - 2, y1], fill="#1F4E79")
            draw.rectangle([cx + 2, y1 - ph, cx + bar_w + 2, y1], fill="#E8A33D")
            draw.text((cx - 18, y1 + 8), row["short_label"], fill="#333333")

    draw.text((55, 412), "Blue = Measured (1026804.pdf)   |   Amber = Simulated (Chhat Thandi sim/)", fill="#333333")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main() -> int:
    cases = yaml.safe_load(VALIDATION_CASES_PATH.read_text(encoding="utf-8"))
    layers_map = load_layers()

    missing = _find_missing_layer_properties(layers_map)
    if missing:
        print("=" * 72)
        print("VALIDATION BLOCKED: Required properties are null in config/layers.yaml.")
        for item in missing:
            print(f"  - {item['layer_id']}.{item['property']} :: {item['needed_for']}")
        return 2

    site = cases["site"]
    lat = float(site["representative_lat"])
    lon = float(site["representative_lon"])

    weathers = {
        pk: fetch_hourly_weather(lat, lon, pspec["start_date"], pspec["end_date"])
        for pk, pspec in cases["phases"].items()
    }

    t_plenum_cal, r_ins_cal, tp_bound, r_bound = _calibrate_phase_1(
        layers_map, weathers["phase_1"], cases["phases"]["phase_1"]
    )

    cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)
    rows: list[dict[str, Any]] = []
    phase2_temps: dict[str, float] = {}
    sim_cache: dict[tuple[Any, ...], dict[str, Any]] = {}

    def _run_cached(
        pk: str,
        layer_ids: list[str],
        *,
        d_refl: float = 0.0,
        refl_override: float | None = None,
        d_temp: float = 0.0,
        concrete_k: float | None = None,
        emittance: float | None = None,
    ) -> dict[str, Any]:
        key = (pk, tuple(layer_ids), d_refl, refl_override, d_temp, concrete_k, emittance)
        if key not in sim_cache:
            w = _shift_weather_temp(weathers[pk], d_temp)
            asm = _build_stack(
                layers_map,
                layer_ids,
                t_plenum_C=t_plenum_cal,
                r_ins_m2K_W=r_ins_cal,
                outer_reflectance_override=refl_override,
                outer_reflectance_shift=d_refl,
                outer_emittance_override=emittance,
                concrete_k_override=concrete_k,
            )
            sim_cache[key] = compute_metrics(run_simulation(asm, w, cfg))
        return sim_cache[key]

    for pk, pspec in cases["phases"].items():
        for bname, bspec in pspec["buildings"].items():
            m = _run_cached(pk, list(bspec["layer_ids"]))
            pred_t = float(m["peak_outer_surface_temp_C"])
            pred_q = float(max(m["hourly_heat_flux_in_W_m2"]))
            meas_t = float(bspec["max_surface_temp_C"])
            meas_q = float(bspec["peak_flux_slab_insulation_interface_W_m2"])
            rows.append(
                {
                    "phase": pk,
                    "role": pspec["role"],
                    "building": bname,
                    "short_label": f"{pk[-1].upper()}-{bname[0].upper()}",
                    "meas_temp_C": meas_t,
                    "pred_temp_C": pred_t,
                    "err_temp_C": pred_t - meas_t,
                    "err_temp_pct": (pred_t - meas_t) / meas_t * 100.0,
                    "meas_flux_W_m2": meas_q,
                    "pred_flux_W_m2": pred_q,
                    "err_flux_W_m2": pred_q - meas_q,
                    "err_flux_pct": (pred_q - meas_q) / meas_q * 100.0,
                }
            )
            if pk == "phase_2":
                phase2_temps[bname] = pred_t
    print("[Baseline validation Phases I-III complete]", flush=True)

    pred_p2_diff = phase2_temps["east"] - phase2_temps["west"]
    meas_p2_diff = float(cases["phases"]["phase_2"]["black_vs_white_max_surface_temp_diff_C"])
    diff_err_c = pred_p2_diff - meas_p2_diff
    diff_err_pct = diff_err_c / meas_p2_diff * 100.0

    # Expanded sensitivity sweeps
    sens_rows: list[dict[str, Any]] = []

    def _run_sens(
        label: str,
        case_name: str,
        pk: str,
        bname: str,
        *,
        d_refl: float = 0.0,
        refl_override: float | None = None,
        d_temp: float = 0.0,
        concrete_k: float | None = None,
        emittance: float | None = None,
    ) -> None:
        bspec = cases["phases"][pk]["buildings"][bname]
        # Reuse baseline entry from sim_cache when sweep uses default concrete k / emittance
        use_default_k = None if concrete_k == 1.58 else concrete_k
        use_default_eps = None if emittance == 0.90 else emittance
        m = _run_cached(
            pk,
            list(bspec["layer_ids"]),
            d_refl=d_refl,
            refl_override=refl_override,
            d_temp=d_temp,
            concrete_k=use_default_k,
            emittance=use_default_eps,
        )
        sens_rows.append(
            {
                "sweep": label,
                "case": case_name,
                "pred_temp_C": float(m["peak_outer_surface_temp_C"]),
                "pred_flux_W_m2": float(max(m["hourly_heat_flux_in_W_m2"])),
            }
        )

    for label, d_refl, d_temp in (
        ("Reflectance -0.05", -0.05, 0.0),
        ("Reflectance +0.05", +0.05, 0.0),
        ("Air temp -1.0 C", 0.0, -1.0),
        ("Air temp +1.0 C", 0.0, +1.0),
    ):
        _run_sens(label, "Phase II West (white)", "phase_2", "west", d_refl=d_refl, d_temp=d_temp)
        _run_sens(label, "Phase II East (black)", "phase_2", "east", d_refl=d_refl, d_temp=d_temp)

    for k_val in (1.30, 1.58, 2.00):
        _run_sens(f"Concrete k = {k_val:.2f} W/(m*K)", "Phase I bare", "phase_1", "west", concrete_k=k_val)
        _run_sens(f"Concrete k = {k_val:.2f} W/(m*K)", "Phase II West (white)", "phase_2", "west", concrete_k=k_val)
        _run_sens(f"Concrete k = {k_val:.2f} W/(m*K)", "Phase II East (black)", "phase_2", "east", concrete_k=k_val)

    for eps_val in (0.80, 0.90, 0.95):
        _run_sens(f"Outer emittance = {eps_val:.2f}", "Phase I bare", "phase_1", "west", emittance=eps_val)
        _run_sens(f"Outer emittance = {eps_val:.2f}", "Phase II West (white)", "phase_2", "west", emittance=eps_val)
        _run_sens(f"Outer emittance = {eps_val:.2f}", "Phase II East (black)", "phase_2", "east", emittance=eps_val)

    for black_r in (0.10, 0.12):
        _run_sens(f"Black reflectance = {black_r:.2f}", "Phase II East (black)", "phase_2", "east", refl_override=black_r)

    _draw_comparison_plot(rows, PLOT_PATH)

    # Verdict strictly from blind validation Phases II & III (no retuning)
    blind_rows = [r for r in rows if r["role"] == "blind_validation"]
    worst_t_pct = max(abs(r["err_temp_pct"]) for r in blind_rows)
    worst_t_abs = max(abs(r["err_temp_C"]) for r in blind_rows)
    worst_q_pct = max(abs(r["err_flux_pct"]) for r in blind_rows)
    worst_q_abs = max(abs(r["err_flux_W_m2"]) for r in blind_rows)

    if worst_t_pct <= 15.0 and worst_q_pct <= 25.0:
        verdict = (
            f"reproduces the measurements within {max(worst_t_pct, worst_q_pct):.1f}% "
            f"(blind max outer surface temp within {worst_t_pct:.1f}% / {worst_t_abs:.1f} °C; "
            f"secondary slab/insulation interface flux within {worst_q_pct:.1f}% / {worst_q_abs:.1f} W/m²)"
        )
    elif worst_t_pct <= 20.0:
        verdict = (
            f"partly reproduces the measurements (PRIMARY blind max outer surface temp within "
            f"{worst_t_pct:.1f}% / {worst_t_abs:.1f} °C and Phase II ΔT={pred_p2_diff:.1f}°C vs 30.1°C; "
            f"SECONDARY slab/insulation interface flux diverges by up to {worst_q_pct:.1f}% / {worst_q_abs:.1f} W/m²)"
        )
    else:
        verdict = (
            f"does not reproduce the measurements (PRIMARY blind max outer surface temp off by up to "
            f"{worst_t_pct:.1f}% / {worst_t_abs:.1f} °C; SECONDARY flux off by up to {worst_q_pct:.1f}%)"
        )

    tp_flag = "HIT BOUND" if tp_bound else "interior"
    r_flag = "HIT BOUND" if r_bound else "interior"

    report_lines = [
        "# Phase C2 Validation Report — Satyam Learning Center (Hyderabad, 2006)",
        "",
        f"## Verdict: Model **{verdict}**",
        "",
        "## 1. Calibrated Unknowns (Fitted ONLY on Phase I, Frozen for Phases II & III)",
        f"- Effective plenum air temperature (`T_plenum` in `[20.0, 30.0] °C` per PDF p.50): **`{t_plenum_cal:.2f} °C`** (`{tp_flag}`)",
        f"- Under-slab insulation thermal resistance (`R_ins` in `[1.36, 2.52] m²·K/W`, prior `1.94 ±30%`): **`{r_ins_cal:.2f} m²·K/W`** (`{r_flag}`; heat capacity treated as negligible)",
        "- Source material properties used without tuning: `bare_concrete_slab` (`L = 0.1524 m`, `k = 1.58`, `rho = 2288`, `cp = 880`, `refl = 0.30`, `emit = 0.90`), `white_cool_coating` (`optical_only`, `refl = 0.70`, `emit = 0.90`), `black_roof_coating` (`optical_only`, `refl = 0.11`, `emit = 0.90`). Note: sensor-shield `0.85` (PDF p.34) was NOT used for any roof layer.",
        "",
        "## 2. Primary Metric: Max Roof Outer-Surface Temperature (°C)",
        "",
        "| Phase | Role | Roof | Measured (°C) | Predicted (°C) | Error (°C) | Error (%) |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        report_lines.append(
            f"| {r['phase']} | {r['role']} | {r['building']} | "
            f"{r['meas_temp_C']:.1f} | {r['pred_temp_C']:.1f} | {r['err_temp_C']:+.1f} | {r['err_temp_pct']:+.1f}% |"
        )

    report_lines.extend(
        [
            "",
            "### Cleanest Identical-Weather Test: Phase II Black minus White Max Surface Temp",
            f"- **Measured (East black minus West white):** `{meas_p2_diff:.1f} °C` (`71.3 - 41.2 °C`, identical on-site weather)",
            f"- **Predicted (Phase II East black `0.11` minus West white `0.70`):** `{pred_p2_diff:.1f} °C` (`{phase2_temps['east']:.1f} - {phase2_temps['west']:.1f} °C`, error `{diff_err_c:+.1f} °C` / `{diff_err_pct:+.1f}%`)",
            "",
            "## 3. Secondary Metric: Peak Flux at Slab/Insulation Interface (W/m²)",
            "*Note: Measured by `HFT3-L` sensors between bottom of concrete slab and top of under-slab insulation (PDF pp.32, 34). Sensitive to unknown plenum temperature schedules and under-slab R-value.*",
            "",
            "| Phase | Role | Roof | Measured (W/m²) | Predicted (W/m²) | Error (W/m²) | Error (%) |",
            "|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for r in rows:
        report_lines.append(
            f"| {r['phase']} | {r['role']} | {r['building']} | "
            f"{r['meas_flux_W_m2']:.1f} | {r['pred_flux_W_m2']:.1f} | {r['err_flux_W_m2']:+.1f} | {r['err_flux_pct']:+.1f}% |"
        )

    report_lines.extend(
        [
            "",
            f"![Measured vs Predicted Comparison]({PLOT_PATH.name})",
            "",
            "## 4. Sensitivity Analysis",
            "",
            "| Sweep | Case | Pred Max Outer Temp (°C) | Pred Peak Interface Flux (W/m²) |",
            "|---|---|---:|---:|",
        ]
    )
    for sr in sens_rows:
        report_lines.append(
            f"| {sr['sweep']} | {sr['case']} | {sr['pred_temp_C']:.2f} | {sr['pred_flux_W_m2']:.2f} |"
        )

    report_lines.extend(
        [
            "",
            "## 5. Weakest Assumptions & Honest Discrepancies",
            "1. **Gridded ERA5 reanalysis vs on-site rooftop sensors:** Open-Meteo historical hourly weather at `(17.395°N, 78.450°E)` smooths local urban microclimate, wind gusts, and instantaneous 30-second pyranometer peaks (which govern whole-phase maxima).",
            "2. **Unknown hourly plenum schedule & `under_slab_insulation` spec:** `T_plenum` is idealized as constant over all 24 hours across a phase despite the PDF reporting `20–30 °C` swings depending on outdoor surface temp (p.43), and `R = 1.94 m²·K/W` assumes imperial `R-11` units from a general PDF footnote (p.30) with zero insulation heat capacity.",
            "3. **Roof slab / `3\"` flooring ambiguity (PDF p.24):** Only the `6\"` (`0.1524 m`) slab was modeled; whether the `\"3\\\" thick flooring\"` was floor finish below or screed above the slab is unclear in the report.",
            "4. **Concrete thermal emittance proxy (`0.90`) & wind convection correlation:** Emittance (`0.90`, `0.80–0.90` concrete tile proxy) and outer film law (`5.6 + 4.0*v`) were not measured directly at Satyam Learning Center.",
            "5. **Whole-phase peak metric vs hourly weather:** Instantaneous roof surface spikes depend heavily on peak-hour solar + low wind coincidence inside each multi-month period, whereas interface heat flux lags thermally and depends directly on interior boundary conditions.",
        ]
    )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"Validation complete. Verdict: {verdict}")
    print(f"Calibrated Phase I -> T_plenum={t_plenum_cal:.2f} C ({tp_flag}), R_ins={r_ins_cal:.2f} m2K/W ({r_flag})")
    print(f"Report written to {REPORT_PATH} and plot to {PLOT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
