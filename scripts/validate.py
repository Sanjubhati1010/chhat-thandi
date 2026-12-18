"""Phase C validation harness against LBNL/IIIT Satyam Learning Center (Hyderabad, 2006) data.

STRICT RULES:
1. Never invent material properties: reads config/layers.yaml and refuses to run
   if any required property of the validation layers is still null.
2. Calibrates PDF-missing building unknowns ONLY on Phase I, freezes them, and
   predicts Phases II and III blindly with zero retuning.
3. Uses Open-Meteo 2006 gridded reanalysis (cached under data_cache/) when unblocked.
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
)


def _find_missing_layer_properties(
    layers_map: dict[str, MaterialLayer],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (blocking_missing_list, optional_under_slab_missing_list)."""
    blocking: list[dict[str, Any]] = []
    for lid in _REQUIRED_VALIDATION_LAYERS:
        layer = layers_map.get(lid)
        if layer is None:
            blocking.append({"layer_id": lid, "property": "<entire layer missing>", "needed_for": "validation"})
            continue
        needed_props = list(REQUIRED_THERMAL_PROPERTIES) + list(REQUIRED_OUTER_SURFACE_PROPERTIES)
        for prop in needed_props:
            if getattr(layer, prop) is None:
                blocking.append(
                    {
                        "layer_id": lid,
                        "property": prop,
                        "needed_for": layer.needed_for or "",
                    }
                )

    optional_ins: list[dict[str, Any]] = []
    ins_layer = layers_map.get("under_slab_insulation")
    if ins_layer is not None:
        for prop in REQUIRED_THERMAL_PROPERTIES:
            if getattr(ins_layer, prop) is None:
                optional_ins.append(
                    {
                        "layer_id": "under_slab_insulation",
                        "property": prop,
                        "needed_for": ins_layer.needed_for or "",
                    }
                )
    return blocking, optional_ins


def _write_blocked_report(
    cases: dict[str, Any],
    blocking: list[dict[str, Any]],
    optional_ins: list[dict[str, Any]],
) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    site = cases["site"]
    constr = cases["construction_found_in_pdf"]

    grouped: dict[str, list[str]] = {}
    notes: dict[str, str] = {}
    for row in blocking:
        grouped.setdefault(row["layer_id"], []).append(row["property"])
        if row["needed_for"]:
            notes[row["layer_id"]] = row["needed_for"]

    lines = [
        "# Phase C Validation Report — Satyam Learning Center (Hyderabad, 2006)",
        "",
        "## Status: BLOCKED BY NULL MATERIAL PROPERTIES IN `config/layers.yaml`",
        "",
        "No synthetic or guessed material properties were substituted. Execution stopped before calibration/prediction because `config/layers.yaml` leaves required physical properties `null`.",
        "",
        "## 1. What Was Found vs Not Found in `data/1026804.pdf`",
        "",
        "### Found (with exact PDF & printed page citations)",
        f"- **Site & roof area:** {site['name']} ({site['city']}, {site['year']}); two adjacent buildings (`700 m²` each) — *PDF p.15 / report p.8*.",
        f"- **Structure & slab:** {constr['structure']}; **`6\"` (`{constr['concrete_slab_thickness_m']} m`) concrete slab**, `{constr['flooring_thickness_in']}\" thick flooring`, `{constr['plenum_height_ft']}'` air-conditioning plenum, **{constr['false_ceiling']}** false ceiling — *PDF p.31 / report p.24*.",
        f"- **Underside insulation & sensor position:** Roof insulation is installed on the **underside of the concrete slab**; `Campbell Scientific HFT3-L` heat flux sensors sit **between the bottom surface of the concrete slab and the top of the underside roof insulation** — *PDF p.32, 34 / report p.25, 27*.",
        "- **Plenum temperature span:** Ceiling return plenum temperature ranges across `10 K` (**`20 °C` to `30 °C`**) — *PDF p.50 / report p.43*.",
        "- **Measured targets & reflectances (whole-phase maxima):** Phase I (`0.30`, `54.7 °C`, flux `12.8`/`11.0 W/m²`), Phase II (`0.70` aged / `0.80` fresh white `41.2 °C`, `12.6 W/m²`; `0.10`–`0.12` black `71.3 °C`, `21.9 W/m²`; `ΔT = 30.1 °C`), Phase III (`0.70` white `38.3`/`39.6 °C`, `7.6`/`8.6 W/m²`) — *PDF p.13–15, 36 / report p.6–8, 29*.",
        f"- **Urban modeling coordinate box:** `{site['lat_range_in_pdf'][0]}°N–{site['lat_range_in_pdf'][1]}°N, {site['lon_range_in_pdf'][0]}°E–{site['lon_range_in_pdf'][1]}°E` — *PDF p.79 / report p.72*.",
        "",
        "### NOT Found in `data/1026804.pdf` (unknown parameters)",
        "- Thermal conductivity `k`, density `ρ`, specific heat `c_p`, and thermal emittance `ε` of the concrete slab, `3\"` flooring/screed, white coating, and black coating.",
        "- Dry-film thickness of white and black coatings.",
        "- Material, thickness, or `R`-value of the underside roof insulation (and whether `\"3\\\" thick flooring\"` is an interior floor finish or a top roof screed).",
        "- Conditioned lab/plenum indoor air temperature time series or AC setpoint schedules.",
        "- Exact street address / lat-lon of the Satyam Learning Center campus (only the regional Hyderabad box is stated).",
        "- Note: Phase II lists black coating reflectance as `0.10` in Table 2 (p.8) and `0.12` in Sections 4.3 & A2.3 (p.6, p.29).",
        "",
        "## 2. Exact Values Needed in `config/layers.yaml` to Unblock Validation",
        "",
        "| Layer ID (`config/layers.yaml`) | Missing `null` Properties Needed | Purpose / Context |",
        "|---|---|---|",
    ]
    for lid, props in grouped.items():
        lines.append(f"| `{lid}` | `{'`, `'.join(props)}` | {notes.get(lid, '')} |")

    if optional_ins:
        ins_props = ", ".join(f"`{r['property']}`" for r in optional_ins)
        lines.extend(
            [
                "",
                f"**Optional / Calibrated Unknown Note (`under_slab_insulation`):** {ins_props} are also `null`. "
                "If populated from a verified spec, they will be used directly; otherwise `under_slab_R` and `T_plenum` remain the Phase I calibration free parameters.",
            ]
        )

    lines.extend(
        [
            "",
            "## 3. Verdict",
            "",
            "**Blocked (did not run):** Simulation validation cannot be judged credible or non-credible until the published material properties in `config/layers.yaml` are filled in.",
        ]
    )
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_stack(
    layers_map: dict[str, MaterialLayer],
    layer_ids: list[str],
    *,
    outer_reflectance_shift: float = 0.0,
    t_plenum_C: float,
    r_under_slab_m2K_W: float,
) -> RoofAssembly:
    layers: list[MaterialLayer] = []
    for idx, lid in enumerate(layer_ids):
        base = layers_map[lid]
        if idx == 0 and outer_reflectance_shift != 0.0:
            shifted_refl = max(0.0, min(1.0, float(base.solar_reflectance) + outer_reflectance_shift))
            base = MaterialLayer(
                id=base.id,
                name=base.name,
                thickness_m=base.thickness_m,
                conductivity_W_mK=base.conductivity_W_mK,
                density_kg_m3=base.density_kg_m3,
                specific_heat_J_kgK=base.specific_heat_J_kgK,
                solar_reflectance=shifted_refl,
                thermal_emittance=base.thermal_emittance,
                source=base.source,
                confidence=base.confidence,
                needed_for=base.needed_for,
            )
        layers.append(base)

    # Effective indoor boundary combines under-slab insulation R_ins and underside convective film:
    # q_slab_bottom = (T_slab_bottom - T_plenum) / (R_ins + 1 / h_in_plenum)
    r_eff = max(1e-3, float(r_under_slab_m2K_W) + (1.0 / DEFAULT_H_IN_W_M2K))
    inner_bc = InnerBoundaryCondition(
        mode="constant",
        air_temp_C=float(t_plenum_C),
        h_in_W_m2K=1.0 / r_eff,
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
) -> tuple[float, float]:
    """Grid-search ONLY (t_plenum_C, r_under_slab_m2K_W) on Phase I bare concrete."""
    meas_t = float(phase_1_spec["buildings"]["west"]["max_surface_temp_C"])
    meas_flux_mean = 0.5 * (
        float(phase_1_spec["buildings"]["west"]["peak_ceiling_flux_W_m2"])
        + float(phase_1_spec["buildings"]["east"]["peak_ceiling_flux_W_m2"])
    )

    cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)
    best_loss = float("inf")
    best_pair = (25.0, 1.5)

    for t_p in np.linspace(20.0, 30.0, 11):
        for r_ins in np.linspace(0.2, 3.0, 15):
            asm = _build_stack(
                layers_map,
                ["bare_concrete_slab"],
                t_plenum_C=float(t_p),
                r_under_slab_m2K_W=float(r_ins),
            )
            m = compute_metrics(run_simulation(asm, phase_1_weather, cfg))
            err_t = (float(m["peak_outer_surface_temp_C"]) - meas_t) / meas_t
            # Peak flux leaves bottom of bare concrete slab into HFT3-L + insulation boundary
            peak_flux = float(max(m["hourly_heat_flux_in_W_m2"]))
            err_q = (peak_flux - meas_flux_mean) / meas_flux_mean
            loss = err_t * err_t + err_q * err_q
            if loss < best_loss:
                best_loss = loss
                best_pair = (float(t_p), float(r_ins))

    return best_pair


def _draw_comparison_plot(rows: list[dict[str, Any]], out_path: Path) -> None:
    """Render side-by-side Predicted vs Measured PNG chart using Pillow."""
    w, h = 960, 440
    img = Image.new("RGB", (w, h), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    # Panels: Left = Max Surface Temp (C), Right = Peak Heat Flux (W/m2)
    panels = [
        ("Max Surface Temp (C)", "meas_temp_C", "pred_temp_C", 80.0, (60, 50, 450, 370)),
        ("Peak Roof Heat Flux (W/m2)", "meas_flux_W_m2", "pred_flux_W_m2", 30.0, (520, 50, 910, 370)),
    ]
    for title, m_key, p_key, max_val, (x0, y0, x1, y1) in panels:
        draw.text((x0, 18), title, fill="#1F4E79")
        draw.rectangle([x0, y0, x1, y1], outline="#999999", width=1)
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
            draw.text((cx - 22, y1 + 8), row["short_label"], fill="#333333")

    draw.text((60, 408), "Blue = Measured (1026804.pdf)   |   Amber = Simulated (Chhat Thandi sim/)", fill="#333333")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main() -> int:
    cases = yaml.safe_load(VALIDATION_CASES_PATH.read_text(encoding="utf-8"))
    layers_map = load_layers()

    blocking, optional_ins = _find_missing_layer_properties(layers_map)
    if blocking:
        _write_blocked_report(cases, blocking, optional_ins)
        print("=" * 72)
        print("VALIDATION BLOCKED: Required properties are null in config/layers.yaml.")
        print("No guessed material values were used. Missing properties needed:")
        for item in blocking:
            print(f"  - {item['layer_id']}.{item['property']} :: {item['needed_for']}")
        if optional_ins:
            ins_names = ", ".join(x["property"] for x in optional_ins)
            print(f"Optional (currently null -> calibrated on Phase I if omitted): under_slab_insulation.{ins_names}")
        print(f"Honest blocked status written to: {REPORT_PATH}")
        print("=" * 72)
        return 2

    site = cases["site"]
    lat = float(site["representative_lat"])
    lon = float(site["representative_lon"])

    weathers = {
        pk: fetch_hourly_weather(lat, lon, pspec["start_date"], pspec["end_date"])
        for pk, pspec in cases["phases"].items()
    }

    t_plenum_cal, r_ins_cal = _calibrate_phase_1(
        layers_map, weathers["phase_1"], cases["phases"]["phase_1"]
    )

    cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)
    rows: list[dict[str, Any]] = []
    phase2_temps: dict[str, float] = {}

    for pk, pspec in cases["phases"].items():
        w = weathers[pk]
        for bname, bspec in pspec["buildings"].items():
            asm = _build_stack(
                layers_map,
                list(bspec["layer_ids"]),
                t_plenum_C=t_plenum_cal,
                r_under_slab_m2K_W=r_ins_cal,
            )
            m = compute_metrics(run_simulation(asm, w, cfg))
            pred_t = float(m["peak_outer_surface_temp_C"])
            pred_q = float(max(m["hourly_heat_flux_in_W_m2"]))
            meas_t = float(bspec["max_surface_temp_C"])
            meas_q = float(bspec["peak_ceiling_flux_W_m2"])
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

    pred_p2_diff = phase2_temps["east"] - phase2_temps["west"]
    meas_p2_diff = float(cases["phases"]["phase_2"]["black_vs_white_max_surface_temp_diff_C"])

    # Sensitivity checks (+-0.05 reflectance, +-1 C air temperature)
    sens_rows = []
    for label, d_refl, d_temp in (
        ("Reflectance -0.05", -0.05, 0.0),
        ("Reflectance +0.05", +0.05, 0.0),
        ("Air temp -1.0 C", 0.0, -1.0),
        ("Air temp +1.0 C", 0.0, +1.0),
    ):
        w2 = _shift_weather_temp(weathers["phase_2"], d_temp)
        for bname in ("west", "east"):
            bspec = cases["phases"]["phase_2"]["buildings"][bname]
            asm = _build_stack(
                layers_map,
                list(bspec["layer_ids"]),
                outer_reflectance_shift=d_refl,
                t_plenum_C=t_plenum_cal,
                r_under_slab_m2K_W=r_ins_cal,
            )
            m = compute_metrics(run_simulation(asm, w2, cfg))
            sens_rows.append(
                {
                    "perturbation": label,
                    "building": f"Phase II {bname}",
                    "pred_temp_C": float(m["peak_outer_surface_temp_C"]),
                    "pred_flux_W_m2": float(max(m["hourly_heat_flux_in_W_m2"])),
                }
            )

    _draw_comparison_plot(rows, PLOT_PATH)

    blind_rows = [r for r in rows if r["role"] == "blind_validation"]
    worst_t_pct = max(abs(r["err_temp_pct"]) for r in blind_rows)
    worst_q_pct = max(abs(r["err_flux_pct"]) for r in blind_rows)
    worst_overall = max(worst_t_pct, worst_q_pct)

    if worst_overall <= 15.0:
        verdict = f"reproduces the measurements within {worst_overall:.1f}%"
    elif worst_t_pct <= 25.0:
        verdict = (
            f"partly reproduces the measurements (max surface temp within {worst_t_pct:.1f}%, "
            f"peak heat flux off by up to {worst_q_pct:.1f}%)"
        )
    else:
        verdict = (
            f"does not reproduce the measurements (blind temp error up to {worst_t_pct:.1f}%, "
            f"flux error up to {worst_q_pct:.1f}%)"
        )

    report_lines = [
        "# Phase C Validation Report — Satyam Learning Center (Hyderabad, 2006)",
        "",
        f"## Verdict: Model **{verdict}**",
        "",
        "## Calibrated Unknowns (Fitted ONLY on Phase I, Then Frozen)",
        f"- Effective plenum boundary air temperature (`T_plenum`): `{t_plenum_cal:.2f} °C` (PDF p.43 reports `20–30 °C`)",
        f"- Effective under-slab thermal resistance (`R_ins`): `{r_ins_cal:.2f} m²·K/W`",
        "",
        "## Measured vs Predicted Results (Phases I–III)",
        "",
        "| Phase | Role | Roof | Meas Temp (°C) | Pred Temp (°C) | Error (°C / %) | Meas Flux (W/m²) | Pred Flux (W/m²) | Error (W/m² / %) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        report_lines.append(
            f"| {r['phase']} | {r['role']} | {r['building']} | "
            f"{r['meas_temp_C']:.1f} | {r['pred_temp_C']:.1f} | {r['err_temp_C']:+.1f} ({r['err_temp_pct']:+.1f}%) | "
            f"{r['meas_flux_W_m2']:.1f} | {r['pred_flux_W_m2']:.1f} | {r['err_flux_W_m2']:+.1f} ({r['err_flux_pct']:+.1f}%) |"
        )

    report_lines.extend(
        [
            "",
            "## Phase II Identical-Weather Black vs White Surface Difference",
            f"- Measured (East black minus West white): `{meas_p2_diff:.1f} °C`",
            f"- Simulated (same Phase II weather): `{pred_p2_diff:.1f} °C` (error `{pred_p2_diff - meas_p2_diff:+.1f} °C`)",
            "",
            f"![Measured vs Predicted Comparison]({PLOT_PATH.name})",
            "",
            "## Sensitivity Analysis (Phase II Perturbations)",
            "",
            "| Perturbation | Case | Pred Max Temp (°C) | Pred Peak Flux (W/m²) |",
            "|---|---|---:|---:|",
        ]
    )
    for sr in sens_rows:
        report_lines.append(
            f"| {sr['perturbation']} | {sr['building']} | {sr['pred_temp_C']:.2f} | {sr['pred_flux_W_m2']:.2f} |"
        )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"Validation complete. Verdict: {verdict}")
    print(f"Report written to {REPORT_PATH} and plot to {PLOT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
