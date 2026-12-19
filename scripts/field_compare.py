"""Phase F1 offline-capable field comparison runner (runs the already-frozen model).

Reads field measurements conforming to data/field/field_readings_template.csv,
loads pre-registered thresholds directly from docs/FIELD_CRITERIA.md, simulates ONLY
supported RCC stacks (bare RCC, painted RCC, XPS over RCC with recorded thickness)
using the frozen Phase C2 physics model (zero parameter changes), routes all
unsimulatable roofs (mud phuska, thatch, tin, unknown) to an empirical comparison
table, flags tape-patch divergences > 3 C separately, and writes reports/field_report.md
plus reports/field_plot.png.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sim.engine import SimulationConfig, run_simulation
from sim.layers import (
    DEFAULT_H_IN_W_M2K,
    DEFAULT_LAYERS_PATH,
    DEFAULT_MATERIALS_LIBRARY_PATH,
    InnerBoundaryCondition,
    LayerPropertyError,
    build_assembly,
    load_layers,
)
from sim.metrics import compute_metrics
from sim.weather import DEFAULT_CACHE_DIR, fetch_hourly_weather

DEFAULT_TEMPLATE_CSV = ROOT_DIR / "data" / "field" / "field_readings_template.csv"
DEFAULT_CRITERIA_PATH = ROOT_DIR / "docs" / "FIELD_CRITERIA.md"
DEFAULT_REPORT_PATH = ROOT_DIR / "reports" / "field_report.md"
DEFAULT_PLOT_PATH = ROOT_DIR / "reports" / "field_plot.png"

# Frozen indoor fallback from Phase I calibration (validation_report.md); zero retuning.
FROZEN_T_PLENUM_FALLBACK_C = 27.50


@dataclass(frozen=True)
class FieldCriteria:
    """Agreement thresholds parsed strictly from docs/FIELD_CRITERIA.md."""

    max_abs_error_C: float
    min_pointwise_agreement_pct: float
    min_pairwise_order_pct: float
    tape_flag_threshold_C: float


def parse_field_criteria(criteria_path: Path = DEFAULT_CRITERIA_PATH) -> FieldCriteria:
    """Parse pre-registered criteria thresholds directly from docs/FIELD_CRITERIA.md."""
    if not criteria_path.exists():
        raise FileNotFoundError(f"Pre-registered criteria file not found: {criteria_path}")

    text = criteria_path.read_text(encoding="utf-8")

    m_err = re.search(r"must fall within\s+\*{0,2}`?(\d+(?:\.\d+)?)\s*°?C`?\*{0,2}", text, flags=re.IGNORECASE)
    m_pt = re.search(
        r"pointwise.*?at least\s+\*{0,2}`?(\d+(?:\.\d+)?)\s*(?:percent|%)`?\*{0,2}",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    m_pair = re.search(
        r"pairwise.*?at least\s+\*{0,2}`?(\d+(?:\.\d+)?)\s*(?:percent|%)`?\*{0,2}",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    m_tape = re.search(
        r"tape_patch_C\|?\s*>\s*`?(\d+(?:\.\d+)?)\s*°?C`?",
        text,
        flags=re.IGNORECASE,
    )

    if not (m_err and m_pt and m_pair and m_tape):
        raise ValueError(
            f"Could not parse all required pre-registered thresholds from {criteria_path}."
        )

    return FieldCriteria(
        max_abs_error_C=float(m_err.group(1)),
        min_pointwise_agreement_pct=float(m_pt.group(1)),
        min_pairwise_order_pct=float(m_pair.group(1)),
        tape_flag_threshold_C=float(m_tape.group(1)),
    )


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("na", "n/a", "null", "none", "-"):
        return None
    try:
        out = float(s)
        return out if math.isfinite(out) else None
    except ValueError:
        return None


def _parse_hour_fraction(time_local: str) -> float | None:
    s = (time_local or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?(?:\s*h)?$", s, flags=re.IGNORECASE)
    if not m:
        return None
    hh = int(m.group(1))
    mm = int(m.group(2) or 0)
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh + mm / 60.0


def _parse_xps_thickness_m(notes: str) -> float | None:
    """Extract positive XPS thickness in meters strictly from layer_thickness_notes."""
    s = (notes or "").strip()
    if not s:
        return None

    # Prefer numbers explicitly tagged near 'xps', else accept a single clear thickness note
    xps_patterns = (
        r"xps[^0-9]{0,20}(\d+(?:\.\d+)?)\s*(mm|cm|m)\b",
        r"(\d+(?:\.\d+)?)\s*(mm|cm|m)\b[^a-z0-9]{0,12}xps",
    )
    matches: list[tuple[str, str]] = []
    for pat in xps_patterns:
        matches.extend(re.findall(pat, s, flags=re.IGNORECASE))

    if not matches:
        generic = re.findall(r"(\d+(?:\.\d+)?)\s*(mm|cm|m)\b", s, flags=re.IGNORECASE)
        if len(generic) == 1:
            matches = generic

    if not matches:
        return None

    val_str, unit = matches[0]
    val = float(val_str)
    u = unit.lower()
    if u == "mm":
        meters = val / 1000.0
    elif u == "cm":
        meters = val / 100.0
    else:
        meters = val
    return meters if meters > 0 else None


def classify_row_stack(
    row: dict[str, Any],
    layers_map: dict[str, Any],
) -> dict[str, Any]:
    """Classify a CSV row as simulatable (frozen stack) or empirical-only."""
    roof_type = str(row.get("roof_type") or "").strip().lower()
    top_layer = str(row.get("top_layer") or "").strip().lower()
    colour = str(row.get("colour") or "").strip().lower()
    thickness_notes = str(row.get("layer_thickness_notes") or "").strip()

    if not any(k in roof_type for k in ("rcc", "concrete")):
        return {
            "simulatable": False,
            "layer_ids": (),
            "thickness_overrides": {},
            "reason": f"unsupported roof_type '{row.get('roof_type')}' (frozen model covers RCC slabs only)",
        }

    # Unverified multi-layer/traditional systems never get proxy guesses
    unverified_tokens = ("mud", "phuska", "lime", "chuna", "mosaic", "tile", "matka", "pot", "thermocrete", "cellulose", "gravel", "bitumen", "tpo", "pvc", "mist", "net", "bamboo", "thatch")
    if any(tok in top_layer for tok in unverified_tokens):
        return {
            "simulatable": False,
            "layer_ids": (),
            "thickness_overrides": {},
            "reason": f"unverified/null material properties for top_layer '{row.get('top_layer')}'",
        }

    # Check XPS over RCC
    if any(tok in top_layer for tok in ("xps", "polystyrene")):
        xps_m = _parse_xps_thickness_m(thickness_notes)
        if xps_m is None:
            return {
                "simulatable": False,
                "layer_ids": (),
                "thickness_overrides": {},
                "reason": "missing XPS thickness_m in layer_thickness_notes (no default thickness allowed)",
            }
        if any(tok in colour or tok in top_layer for tok in ("white", "cool", "light")):
            layer_ids = ("white_cool_coating", "xps_sheets", "bare_concrete_slab")
        elif any(tok in colour or tok in top_layer for tok in ("black", "dark")):
            layer_ids = ("black_roof_coating", "xps_sheets", "bare_concrete_slab")
        elif any(tok in top_layer or tok in thickness_notes.lower() for tok in ("screed", "inverted", "concrete_top")):
            layer_ids = ("bare_concrete_slab", "xps_sheets")
        else:
            return {
                "simulatable": False,
                "layer_ids": (),
                "thickness_overrides": {},
                "reason": "XPS roof lacks sourced outer optical coating (white/black coating or concrete screed not stated)",
            }
        overrides = {"xps_sheets": xps_m}
        try:
            build_assembly(layer_ids, layers_map=layers_map, thickness_overrides=overrides, validate=True)
        except LayerPropertyError as exc:
            return {
                "simulatable": False,
                "layer_ids": (),
                "thickness_overrides": {},
                "reason": str(exc),
            }
        return {
            "simulatable": True,
            "layer_ids": layer_ids,
            "thickness_overrides": overrides,
            "reason": "",
        }

    # Check painted RCC
    if any(tok in top_layer for tok in ("paint", "coat", "cool_roof")):
        if any(tok in colour or tok in top_layer for tok in ("white", "cool", "light")):
            layer_ids = ("white_cool_coating", "bare_concrete_slab")
        elif any(tok in colour or tok in top_layer for tok in ("black", "dark")):
            layer_ids = ("black_roof_coating", "bare_concrete_slab")
        else:
            return {
                "simulatable": False,
                "layer_ids": (),
                "thickness_overrides": {},
                "reason": f"unknown coating colour '{row.get('colour')}' for painted RCC",
            }
        return {
            "simulatable": True,
            "layer_ids": layer_ids,
            "thickness_overrides": {},
            "reason": "",
        }

    # Bare RCC slab
    if top_layer in ("", "none", "bare", "concrete", "bare_concrete", "bare_concrete_slab", "uncoated"):
        return {
            "simulatable": True,
            "layer_ids": ("bare_concrete_slab",),
            "thickness_overrides": {},
            "reason": "",
        }

    return {
        "simulatable": False,
        "layer_ids": (),
        "thickness_overrides": {},
        "reason": f"unknown/unverified top_layer '{row.get('top_layer')}'",
    }


def _find_covering_cached_weather(
    lat_2dp: float,
    lon_2dp: float,
    start_date: str,
    end_date: str,
    cache_dir: Path,
) -> dict[str, Any] | None:
    """Reuse any cached Open-Meteo JSON matching lat/lon (2dp) that covers [start_date, end_date]."""
    if not cache_dir.exists():
        return None
    for path in sorted(cache_dir.glob("open_meteo_*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        p_lat = _to_float(payload.get("latitude"))
        p_lon = _to_float(payload.get("longitude"))
        if p_lat is None or p_lon is None:
            continue
        if abs(round(p_lat, 2) - round(lat_2dp, 2)) > 0.02 or abs(round(p_lon, 2) - round(lon_2dp, 2)) > 0.02:
            continue
        times = payload.get("time") or []
        if not times:
            continue
        first_d = str(times[0])[:10]
        last_d = str(times[-1])[:10]
        if first_d <= start_date and last_d >= end_date:
            return payload
    return None


def _load_weather_for_group(
    lat_2dp: float,
    lon_2dp: float,
    min_date: str,
    max_date: str,
    *,
    cache_dir: Path,
    allow_network: bool,
) -> dict[str, Any]:
    spin_start = (dt.date.fromisoformat(min_date) - dt.timedelta(days=3)).isoformat()
    if not allow_network:
        covered = _find_covering_cached_weather(lat_2dp, lon_2dp, min_date, max_date, cache_dir)
        if covered is not None:
            return covered
    try:
        return fetch_hourly_weather(
            round(lat_2dp, 2),
            round(lon_2dp, 2),
            spin_start,
            max_date,
            cache_dir=cache_dir,
            allow_network=allow_network,
        )
    except FileNotFoundError:
        # Check exact [min_date, max_date] cache key before giving up offline
        return fetch_hourly_weather(
            round(lat_2dp, 2),
            round(lon_2dp, 2),
            min_date,
            max_date,
            cache_dir=cache_dir,
            allow_network=allow_network,
        )


def _interpolate_hourly_temp(
    weather_times: list[str],
    hourly_temps: np.ndarray,
    date_str: str,
    hour_frac: float,
) -> float | None:
    """Linearly interpolate hourly outer-surface prediction at (date_str, hour_frac)."""
    h0 = int(math.floor(hour_frac))
    frac = hour_frac - h0
    key0 = f"{date_str}T{h0:02d}:00"
    idx_map = {str(ts)[:16]: i for i, ts in enumerate(weather_times)}
    if key0 not in idx_map:
        return None
    i0 = idx_map[key0]
    if frac <= 1e-6 or i0 + 1 >= len(hourly_temps):
        return float(hourly_temps[i0])
    return float((1.0 - frac) * hourly_temps[i0] + frac * hourly_temps[i0 + 1])


def _draw_field_plot(sim_rows: list[dict[str, Any]], max_err_c: float, out_path: Path) -> None:
    """Render Predicted vs Measured scatter plot with +-5 C agreement band."""
    w, h = 680, 520
    img = Image.new("RGB", (w, h), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    x0, y0, x1, y1 = 80, 55, 620, 445
    draw.text((x0, 18), "Field Comparison: Frozen Model vs. Measured Outer Roof Temp (C)", fill="#1F4E79")
    draw.rectangle([x0, y0, x1, y1], outline="#888888", width=1)

    if not sim_rows:
        draw.text((x0 + 95, (y0 + y1) // 2), "No field readings available yet (template empty).", fill="#555555")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path)
        return

    vals = [r["measured_C"] for r in sim_rows] + [r["predicted_C"] for r in sim_rows]
    vmin = math.floor(min(vals) / 5.0) * 5.0 - 5.0
    vmax = math.ceil(max(vals) / 5.0) * 5.0 + 5.0
    span = max(vmax - vmin, 10.0)

    def _px(x_val: float, y_val: float) -> tuple[int, int]:
        px = int(x0 + (x_val - vmin) / span * (x1 - x0))
        py = int(y1 - (y_val - vmin) / span * (y1 - y0))
        return px, py

    # 1:1 line and +-5 C dashed-style guide lines
    p_lo = _px(vmin, vmin)
    p_hi = _px(vmax, vmax)
    draw.line([p_lo, p_hi], fill="#1F4E79", width=2)
    draw.line([_px(vmin, vmin + max_err_c), _px(vmax - max_err_c, vmax)], fill="#E8A33D", width=1)
    draw.line([_px(vmin + max_err_c, vmin), _px(vmax, vmax - max_err_c)], fill="#E8A33D", width=1)

    for step_t in range(int(vmin), int(vmax) + 1, 10):
        tx, ty = _px(float(step_t), vmin)
        draw.text((tx - 8, y1 + 8), str(step_t), fill="#555555")
        draw.text((x0 - 34, _px(vmin, float(step_t))[1] - 6), str(step_t), fill="#555555")

    for r in sim_rows:
        px, py = _px(r["measured_C"], r["predicted_C"])
        color = "#C0392B" if r["tape_flagged"] else ("#1E8449" if r["within_limit"] else "#E67E22")
        draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=color, outline="#222222")

    draw.text((x0, h - 42), "Measured surface_median_C (C)  |  Green=agree, Orange=>5C, Red=tape_diff>3C", fill="#333333")
    draw.text((12, (y0 + y1) // 2), "Pred (C)", fill="#333333")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def compare_field_data(
    csv_path: Path,
    *,
    criteria_path: Path = DEFAULT_CRITERIA_PATH,
    layers_path: Path = DEFAULT_LAYERS_PATH,
    library_path: Path = DEFAULT_MATERIALS_LIBRARY_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Run offline/online field comparison without retuning frozen parameters."""
    criteria = parse_field_criteria(criteria_path)
    layers_map = load_layers(layers_path, library_path=library_path)

    if not csv_path.exists():
        raise FileNotFoundError(f"Field CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        raw_rows = list(csv.DictReader(f))

    simulatable_rows: list[dict[str, Any]] = []
    empirical_rows: list[dict[str, Any]] = []
    tape_flagged_rows: list[dict[str, Any]] = []

    pending_sim: list[dict[str, Any]] = []
    for raw in raw_rows:
        site_id = str(raw.get("site_id") or "").strip() or "UNKNOWN"
        date_str = str(raw.get("date") or "").strip()
        time_str = str(row_time := str(raw.get("time_local") or "").strip())
        hour_frac = _parse_hour_fraction(row_time)
        lat_2dp = _to_float(raw.get("lat_2dp"))
        lon_2dp = _to_float(raw.get("lon_2dp"))
        meas_surf = _to_float(raw.get("surface_median_C"))
        tape_c = _to_float(raw.get("tape_patch_C"))
        ceil_c = _to_float(raw.get("ceiling_median_C"))
        room_c = _to_float(raw.get("room_air_C"))
        shade_c = _to_float(raw.get("shade_air_C"))

        tape_diff = (meas_surf - tape_c) if (meas_surf is not None and tape_c is not None) else None
        tape_flagged = bool(tape_diff is not None and abs(tape_diff) > criteria.tape_flag_threshold_C)

        base_entry = {
            "site_id": site_id,
            "date": date_str,
            "time_local": time_str,
            "hour_frac": hour_frac,
            "lat_2dp": None if lat_2dp is None else round(lat_2dp, 2),
            "lon_2dp": None if lon_2dp is None else round(lon_2dp, 2),
            "roof_type": str(raw.get("roof_type") or "").strip(),
            "top_layer": str(raw.get("top_layer") or "").strip(),
            "colour": str(raw.get("colour") or "").strip(),
            "measured_C": meas_surf,
            "tape_patch_C": tape_c,
            "tape_diff_C": tape_diff,
            "tape_flagged": tape_flagged,
            "ceiling_median_C": ceil_c,
            "room_air_C": room_c,
            "shade_air_C": shade_c,
            "sky": str(raw.get("sky") or "").strip(),
            "wind_estimate": str(raw.get("wind_estimate") or "").strip(),
            "cooling_in_room": str(raw.get("cooling_in_room") or "").strip(),
        }

        if tape_flagged:
            tape_flagged_rows.append(dict(base_entry))

        cls = classify_row_stack(raw, layers_map)
        if not cls["simulatable"]:
            emp = dict(base_entry)
            emp["reason_not_simulated"] = cls["reason"]
            empirical_rows.append(emp)
            continue

        if (
            not date_str
            or hour_frac is None
            or lat_2dp is None
            or lon_2dp is None
            or meas_surf is None
        ):
            emp = dict(base_entry)
            emp["reason_not_simulated"] = "missing date, time_local, coordinates, or surface_median_C"
            empirical_rows.append(emp)
            continue

        base_entry["layer_ids"] = cls["layer_ids"]
        base_entry["thickness_overrides"] = cls["thickness_overrides"]
        pending_sim.append(base_entry)

    # Group simulatable rows by rounded coordinates to minimize weather calls
    coord_groups: dict[tuple[float, float], list[dict[str, Any]]] = {}
    for item in pending_sim:
        coord_groups.setdefault((item["lat_2dp"], item["lon_2dp"]), []).append(item)

    sim_cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)
    sim_cache: dict[tuple[Any, ...], tuple[list[str], np.ndarray]] = {}

    for (lat2, lon2), group_rows in coord_groups.items():
        dates = sorted(r["date"] for r in group_rows)
        weather = _load_weather_for_group(
            lat2,
            lon2,
            dates[0],
            dates[-1],
            cache_dir=cache_dir,
            allow_network=allow_network,
        )
        for item in group_rows:
            t_in = float(item["room_air_C"]) if item["room_air_C"] is not None else FROZEN_T_PLENUM_FALLBACK_C
            override_key = tuple(sorted(item["thickness_overrides"].items()))
            cache_key = (lat2, lon2, dates[0], dates[-1], item["layer_ids"], override_key, round(t_in, 2))
            if cache_key not in sim_cache:
                asm = build_assembly(
                    item["layer_ids"],
                    InnerBoundaryCondition(mode="constant", air_temp_C=t_in, h_in_W_m2K=DEFAULT_H_IN_W_M2K),
                    thickness_overrides=item["thickness_overrides"],
                    layers_map=layers_map,
                    validate=True,
                )
                metrics = compute_metrics(run_simulation(asm, weather, sim_cfg))
                sim_cache[cache_key] = (
                    list(weather["time"]),
                    np.asarray(metrics["hourly_outer_surface_temp_C"], dtype=float),
                )
            w_times, h_out = sim_cache[cache_key]
            pred_c = _interpolate_hourly_temp(w_times, h_out, item["date"], item["hour_frac"])
            if pred_c is None:
                emp = dict(item)
                emp["reason_not_simulated"] = f"hour {item['time_local']} not present in ERA5 weather series"
                empirical_rows.append(emp)
                continue

            err_c = pred_c - float(item["measured_C"])
            row_out = dict(item)
            row_out["predicted_C"] = pred_c
            row_out["error_C"] = err_c
            row_out["abs_error_C"] = abs(err_c)
            row_out["within_limit"] = abs(err_c) <= criteria.max_abs_error_C
            row_out["inner_air_used_C"] = t_in
            simulatable_rows.append(row_out)

    # Same-day, same-time pairwise ordering across simulatable roofs
    sim_pairs: list[dict[str, Any]] = []
    by_slot: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for r in simulatable_rows:
        slot = (r["date"], int(round(r["hour_frac"])))
        by_slot.setdefault(slot, []).append(r)

    for (d_str, hr), slot_rows in sorted(by_slot.items()):
        for a, b in combinations(slot_rows, 2):
            if a["site_id"] == b["site_id"] and a["layer_ids"] == b["layer_ids"]:
                continue
            meas_diff = float(a["measured_C"]) - float(b["measured_C"])
            if abs(meas_diff) < 1e-9:
                continue  # exact tie not ordered
            pred_diff = float(a["predicted_C"]) - float(b["predicted_C"])
            correct_order = (meas_diff > 0 and pred_diff > 0) or (meas_diff < 0 and pred_diff < 0)
            sim_pairs.append(
                {
                    "date": d_str,
                    "hour": hr,
                    "roof_a": f"{a['site_id']} ({a['top_layer'] or a['roof_type']})",
                    "roof_b": f"{b['site_id']} ({b['top_layer'] or b['roof_type']})",
                    "meas_diff_C": meas_diff,
                    "pred_diff_C": pred_diff,
                    "correct_order": correct_order,
                }
            )

    # Empirical same-day pairs across ALL rows (comparing unsimulatable or mixed roofs empirically)
    all_valid_meas = [
        r for r in (simulatable_rows + empirical_rows) if r["measured_C"] is not None and r["hour_frac"] is not None
    ]
    emp_slots: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for r in all_valid_meas:
        emp_slots.setdefault((r["date"], int(round(r["hour_frac"]))), []).append(r)

    empirical_pairs: list[dict[str, Any]] = []
    for (d_str, hr), slot_rows in sorted(emp_slots.items()):
        for a, b in combinations(slot_rows, 2):
            if a["site_id"] == b["site_id"] and a["roof_type"] == b["roof_type"] and a["top_layer"] == b["top_layer"]:
                continue
            # Include pair in empirical table whenever at least one roof is unsimulatable
            if ("predicted_C" in a) and ("predicted_C" in b):
                continue
            surf_diff = float(a["measured_C"]) - float(b["measured_C"])
            ceil_diff = (
                float(a["ceiling_median_C"]) - float(b["ceiling_median_C"])
                if a["ceiling_median_C"] is not None and b["ceiling_median_C"] is not None
                else None
            )
            empirical_pairs.append(
                {
                    "date": d_str,
                    "hour": hr,
                    "roof_a": f"{a['site_id']} ({a['roof_type']}/{a['top_layer'] or a['colour']})",
                    "roof_b": f"{b['site_id']} ({b['roof_type']}/{b['top_layer'] or b['colour']})",
                    "surface_a_C": float(a["measured_C"]),
                    "surface_b_C": float(b["measured_C"]),
                    "surface_diff_C": surf_diff,
                    "ceiling_diff_C": ceil_diff,
                }
            )

    n_sim = len(simulatable_rows)
    n_agree = sum(1 for r in simulatable_rows if r["within_limit"])
    pct_agree = (100.0 * n_agree / n_sim) if n_sim > 0 else None
    pass_pointwise = (pct_agree >= criteria.min_pointwise_agreement_pct) if pct_agree is not None else None

    # Tape-consistent secondary summary (following pre-registered tape rule without deleting rows)
    unflagged_sim = [r for r in simulatable_rows if not r["tape_flagged"]]
    n_unflagged = len(unflagged_sim)
    pct_agree_unflagged = (
        100.0 * sum(1 for r in unflagged_sim if r["within_limit"]) / n_unflagged
        if n_unflagged > 0
        else None
    )

    n_pairs = len(sim_pairs)
    n_pairs_ok = sum(1 for p in sim_pairs if p["correct_order"])
    pct_order = (100.0 * n_pairs_ok / n_pairs) if n_pairs > 0 else None
    pass_pairwise = (pct_order >= criteria.min_pairwise_order_pct) if pct_order is not None else None

    # Reporting supplement (cluster breakdowns & option-vs-baseline differences; pre-registered criteria untouched)
    by_site: dict[str, list[dict[str, Any]]] = {}
    by_day: dict[str, list[dict[str, Any]]] = {}
    for r in simulatable_rows:
        by_site.setdefault(r["site_id"], []).append(r)
        by_day.setdefault(r["date"], []).append(r)

    per_site_summary = [
        {
            "site_id": sid,
            "n_readings": len(rows_s),
            "n_within_limit": sum(1 for x in rows_s if x["within_limit"]),
            "pass_rate_pct": 100.0 * sum(1 for x in rows_s if x["within_limit"]) / len(rows_s),
            "mean_abs_error_C": sum(x["abs_error_C"] for x in rows_s) / len(rows_s),
        }
        for sid, rows_s in sorted(by_site.items())
    ]

    per_day_summary = [
        {
            "date": d_str,
            "n_readings": len(rows_d),
            "n_within_limit": sum(1 for x in rows_d if x["within_limit"]),
            "pass_rate_pct": 100.0 * sum(1 for x in rows_d if x["within_limit"]) / len(rows_d),
            "mean_abs_error_C": sum(x["abs_error_C"] for x in rows_d) / len(rows_d),
        }
        for d_str, rows_d in sorted(by_day.items())
    ]

    option_vs_baseline_pairs: list[dict[str, Any]] = []
    for (d_str, hr), slot_rows in sorted(by_slot.items()):
        baselines = [r for r in slot_rows if tuple(r["layer_ids"]) == ("bare_concrete_slab",)]
        options = [r for r in slot_rows if tuple(r["layer_ids"]) != ("bare_concrete_slab",)]
        for opt in options:
            for base in baselines:
                meas_diff = float(opt["measured_C"]) - float(base["measured_C"])
                pred_diff = float(opt["predicted_C"]) - float(base["predicted_C"])
                option_vs_baseline_pairs.append(
                    {
                        "date": d_str,
                        "hour": hr,
                        "option_roof": f"{opt['site_id']} ({opt['top_layer'] or '+'.join(opt['layer_ids'])})",
                        "baseline_roof": f"{base['site_id']} (bare_concrete_slab)",
                        "meas_diff_C": meas_diff,
                        "pred_diff_C": pred_diff,
                        "diff_error_C": pred_diff - meas_diff,
                        "same_sign": (meas_diff > 0 and pred_diff > 0) or (meas_diff < 0 and pred_diff < 0),
                    }
                )

    return {
        "criteria": criteria,
        "total_rows": len(raw_rows),
        "simulatable_rows": simulatable_rows,
        "empirical_rows": empirical_rows,
        "tape_flagged_rows": tape_flagged_rows,
        "simulatable_pairs": sim_pairs,
        "empirical_pairs": empirical_pairs,
        "per_site_summary": per_site_summary,
        "per_day_summary": per_day_summary,
        "option_vs_baseline_pairs": option_vs_baseline_pairs,
        "n_simulatable": n_sim,
        "n_pointwise_agree": n_agree,
        "pct_pointwise_agree": pct_agree,
        "pass_pointwise": pass_pointwise,
        "n_unflagged_simulatable": n_unflagged,
        "pct_pointwise_agree_unflagged": pct_agree_unflagged,
        "n_pairs": n_pairs,
        "n_pairs_correct": n_pairs_ok,
        "pct_pairwise_order": pct_order,
        "pass_pairwise": pass_pairwise,
    }


def render_field_report(
    res: dict[str, Any],
    *,
    plot_rel_path: str = "field_plot.png",
) -> str:
    """Format aggregated markdown report strictly matching FIELD_CRITERIA.md."""
    c: FieldCriteria = res["criteria"]
    lines: list[str] = [
        "# Field Measurement Comparison Report — छत ठंडी (Chhat Thandi)",
        "",
        "> **Privacy & Pre-Registration Notice:** Raw per-home sheets stay private in gitignored `data/field/`. This aggregated report shows only anonymous `site_id` codes and 2-decimal location summaries. Evaluation thresholds (`within {err:.1f} °C` for `>= {pt:.0f}%`; warmer/cooler pair order `>= {pair:.0f}%`) are read strictly from [docs/FIELD_CRITERIA.md](../docs/FIELD_CRITERIA.md) with zero model retuning.".format(
            err=c.max_abs_error_C,
            pt=c.min_pointwise_agreement_pct,
            pair=c.min_pairwise_order_pct,
        ),
        "",
        "## 1. Sample Sizes & Pre-Registered Criteria Results",
        "",
        f"- **Total field rows read:** `{res['total_rows']}`",
        f"- **Simulatable rows (frozen RCC / painted / thickness-known XPS):** `{res['n_simulatable']}`",
        f"- **Empirical-only rows (unsimulatable roofs / unknown layers):** `{len(res['empirical_rows'])}`",
        f"- **Tape-patch divergent rows (`|surface_median_C - tape_patch_C| > {c.tape_flag_threshold_C:.1f} °C`):** `{len(res['tape_flagged_rows'])}`",
        f"- **Simulatable same-day, same-time roof pairs:** `{res['n_pairs']}`",
        f"- **Empirical same-day, same-time roof pairs:** `{len(res['empirical_pairs'])}`",
        "",
        "| Criterion (from `docs/FIELD_CRITERIA.md`) | Target | Observed Result | Sample Size | Status |",
        "|---|---:|---:|---:|---|",
    ]

    if res["pct_pointwise_agree"] is not None:
        pt_status = "**PASS**" if res["pass_pointwise"] else "**FAIL**"
        lines.append(
            f"| Pointwise `|pred - surface_median_C| <= {c.max_abs_error_C:.1f} °C` | `>= {c.min_pointwise_agreement_pct:.0f}%` | `{res['pct_pointwise_agree']:.1f}%` (`{res['n_pointwise_agree']}/{res['n_simulatable']}`) | `{res['n_simulatable']}` | {pt_status} |"
        )
    else:
        lines.append(
            f"| Pointwise `|pred - surface_median_C| <= {c.max_abs_error_C:.1f} °C` | `>= {c.min_pointwise_agreement_pct:.0f}%` | `N/A (0 simulatable rows)` | `0` | `PENDING DATA` |"
        )

    if res["pct_pairwise_order"] is not None:
        pair_status = "**PASS**" if res["pass_pairwise"] else "**FAIL**"
        lines.append(
            f"| Same-day, same-time warmer/cooler pair order | `>= {c.min_pairwise_order_pct:.0f}%` | `{res['pct_pairwise_order']:.1f}%` (`{res['n_pairs_correct']}/{res['n_pairs']}`) | `{res['n_pairs']}` | {pair_status} |"
        )
    else:
        lines.append(
            f"| Same-day, same-time warmer/cooler pair order | `>= {c.min_pairwise_order_pct:.0f}%` | `N/A (0 pairs)` | `0` | `PENDING DATA` |"
        )

    if res["pct_pointwise_agree_unflagged"] is not None and len(res["tape_flagged_rows"]) > 0:
        lines.append(
            f"\n*Tape-rule sensitivity check (excluding rows with `|surface_median_C - tape_patch_C| > {c.tape_flag_threshold_C:.1f} °C` per protocol):* `{res['pct_pointwise_agree_unflagged']:.1f}%` agreement across `{res['n_unflagged_simulatable']}` tape-consistent simulatable readings."
        )

    lines.extend(["", f"![Field Predicted vs Measured Comparison]({plot_rel_path})", ""])

    lines.extend(["## 2. Simulatable Roofs: Frozen Model vs. Measured Outer Surface", ""])
    if res["simulatable_rows"]:
        lines.append(
            "| `site_id` | Date & Time | Stack (`layers.yaml`) | Measured (`surface_median_C`) | Tape Patch (`°C`) | Frozen Pred (`°C`) | Error (`pred - meas`) | Within Limit | Tape Flag |"
        )
        lines.append("|---|---|---|---:|---:|---:|---:|---|---|")
        for r in res["simulatable_rows"]:
            tape_s = f"{r['tape_patch_C']:.1f}" if r["tape_patch_C"] is not None else "—"
            flag_s = "FLAGGED (>3 C)" if r["tape_flagged"] else "OK"
            ok_s = "Yes" if r["within_limit"] else "No"
            stack_s = " + ".join(r["layer_ids"])
            lines.append(
                f"| `{r['site_id']}` | `{r['date']} {r['time_local']}` | `{stack_s}` | {r['measured_C']:.1f} | {tape_s} | {r['predicted_C']:.1f} | {r['error_C']:+.1f} | {ok_s} | {flag_s} |"
            )
    else:
        lines.append("*No simulatable field rows yet.*")

    lines.extend(["", f"## 3. Tape-Patch Divergent Readings (`|surface_median_C - tape_patch_C| > {c.tape_flag_threshold_C:.1f} °C`)", ""])
    if res["tape_flagged_rows"]:
        lines.append("| `site_id` | Date & Time | Roof / Top Layer | Colour | `surface_median_C` | `tape_patch_C` | Diff (`surf - tape`) |")
        lines.append("|---|---|---|---|---:|---:|---:|")
        for r in res["tape_flagged_rows"]:
            lines.append(
                f"| `{r['site_id']}` | `{r['date']} {r['time_local']}` | `{r['roof_type']} / {r['top_layer'] or 'bare'}` | `{r['colour']}` | {r['measured_C']:.1f} | {r['tape_patch_C']:.1f} | {r['tape_diff_C']:+.1f} |"
            )
    else:
        lines.append("*No readings exceeded the 3 °C tape-patch divergence threshold.*")

    lines.extend(["", "## 4. Empirical Comparison Table (Unsimulatable Roofs — Never Dropped)", ""])
    if res["empirical_rows"]:
        lines.append(
            "| `site_id` | Date & Time | Roof Type & Layer | Colour | Surface (`°C`) | Tape (`°C`) | Ceiling (`°C`) | Room Air (`°C`) | Tape Flag | Reason Not Simulated |"
        )
        lines.append("|---|---|---|---|---:|---:|---:|---:|---|---|")
        for r in res["empirical_rows"]:
            surf_s = f"{r['measured_C']:.1f}" if r["measured_C"] is not None else "—"
            tape_s = f"{r['tape_patch_C']:.1f}" if r["tape_patch_C"] is not None else "—"
            ceil_s = f"{r['ceiling_median_C']:.1f}" if r["ceiling_median_C"] is not None else "—"
            room_s = f"{r['room_air_C']:.1f}" if r["room_air_C"] is not None else "—"
            flag_s = "FLAGGED (>3 C)" if r["tape_flagged"] else "OK"
            lines.append(
                f"| `{r['site_id']}` | `{r['date']} {r['time_local']}` | `{r['roof_type']} / {r['top_layer'] or '—'}` | `{r['colour']}` | {surf_s} | {tape_s} | {ceil_s} | {room_s} | {flag_s} | {r['reason_not_simulated']} |"
            )
    else:
        lines.append("*No empirical-only rows recorded.*")

    lines.extend(["", "## 5. Same-Day, Same-Time Roof Pairs (Simulatable & Empirical)", ""])
    if res["simulatable_pairs"]:
        lines.append("### Simulatable Ordered Pairs")
        lines.append("| Date & Hour | Roof A | Roof B | Measured `ΔT (A-B)` | Predicted `ΔT (A-B)` | Same Order |")
        lines.append("|---|---|---|---:|---:|---|")
        for p in res["simulatable_pairs"]:
            lines.append(
                f"| `{p['date']} {p['hour']:02d}:00` | `{p['roof_a']}` | `{p['roof_b']}` | {p['meas_diff_C']:+.1f} | {p['pred_diff_C']:+.1f} | {'Yes' if p['correct_order'] else 'No'} |"
            )
    if res["empirical_pairs"]:
        lines.append("")
        lines.append("### Empirical Pairs Involving Unsimulatable Roofs")
        lines.append("| Date & Hour | Roof A | Roof B | Surf A (`°C`) | Surf B (`°C`) | Surface `ΔT (A-B)` | Ceiling `ΔT (A-B)` |")
        lines.append("|---|---|---|---:|---:|---:|---:|")
        for p in res["empirical_pairs"]:
            c_diff = f"{p['ceiling_diff_C']:+.1f}" if p["ceiling_diff_C"] is not None else "—"
            lines.append(
                f"| `{p['date']} {p['hour']:02d}:00` | `{p['roof_a']}` | `{p['roof_b']}` | {p['surface_a_C']:.1f} | {p['surface_b_C']:.1f} | {p['surface_diff_C']:+.1f} | {c_diff} |"
            )
    if not res["simulatable_pairs"] and not res["empirical_pairs"]:
        lines.append("*No same-day, same-time pairs available yet.*")

    lines.extend(
        [
            "",
            "## 6. Reporting Supplement (Not a Change of Criteria)",
            "",
            "> **Non-independence warning:** Readings from the same roof (`site_id`) or the same calendar day (`date`) are **not independent** (shared concrete slab, thermal lag, and daily ERA5 grid forcing), so pooled pass rates above are **optimistic**. Pre-registered thresholds in [docs/FIELD_CRITERIA.md](../docs/FIELD_CRITERIA.md) remain unchanged.",
            "",
            "### 6.1 Pass Rate per Site",
        ]
    )
    if res.get("per_site_summary"):
        lines.append("| `site_id` | Readings | Within Limit | Site Pass Rate | Mean Abs Error (`°C`) |")
        lines.append("|---|---:|---:|---:|---:|")
        for s_row in res["per_site_summary"]:
            lines.append(
                f"| `{s_row['site_id']}` | `{s_row['n_readings']}` | `{s_row['n_within_limit']}` | `{s_row['pass_rate_pct']:.1f}%` | {s_row['mean_abs_error_C']:.2f} |"
            )
    else:
        lines.append("*No per-site readings available yet.*")

    lines.extend(["", "### 6.2 Pass Rate per Day"])
    if res.get("per_day_summary"):
        lines.append("| Date | Readings | Within Limit | Day Pass Rate | Mean Abs Error (`°C`) |")
        lines.append("|---|---:|---:|---:|---:|")
        for d_row in res["per_day_summary"]:
            lines.append(
                f"| `{d_row['date']}` | `{d_row['n_readings']}` | `{d_row['n_within_limit']}` | `{d_row['pass_rate_pct']:.1f}%` | {d_row['mean_abs_error_C']:.2f} |"
            )
    else:
        lines.append("*No per-day readings available yet.*")

    lines.extend(["", "### 6.3 Same-Day Option-minus-Baseline Pair Differences (Measured vs. Model)"])
    if res.get("option_vs_baseline_pairs"):
        lines.append("| Date & Hour | Option Roof | Baseline Roof | Measured (`option - baseline`, `°C`) | Model Predicted (`option - baseline`, `°C`) | Diff Error (`pred - meas`, `°C`) | Same Sign |")
        lines.append("|---|---|---|---:|---:|---:|---|")
        for p in res["option_vs_baseline_pairs"]:
            lines.append(
                f"| `{p['date']} {p['hour']:02d}:00` | `{p['option_roof']}` | `{p['baseline_roof']}` | {p['meas_diff_C']:+.1f} | {p['pred_diff_C']:+.1f} | {p['diff_error_C']:+.1f} | {'Yes' if p['same_sign'] else 'No'} |"
            )
    else:
        lines.append("*No same-day option-vs-baseline simulatable pairs available yet.*")

    lines.extend(
        [
            "",
            "## 7. Statement of Limits",
            "- **Small sample size:** Convenience field sample covers only a small number of volunteer homes and cannot represent all urban/rural Rajasthan construction details.",
            "- **IR thermometer emissivity error:** Uncalibrated handheld IR sensors can misread white coatings and bare shiny tin roofs by several °C; divergent readings (`> 3 °C` from matte black tape) are flagged above rather than silently edited.",
            "- **Gridded ERA5 weather (~9–25 km) vs. rooftop microclimate:** Open-Meteo reanalysis misses local shading, roof parapet shelter, urban street-canyon heat, and sub-hour cloud transients.",
            "- **Frozen model boundary assumptions:** No parameters, coating aged reflectances (`0.70`), or slab thicknesses were retuned against field readings.",
            "",
        ]
    )
    return "\n".join(lines)


def run_field_compare(
    csv_path: Path = DEFAULT_TEMPLATE_CSV,
    *,
    criteria_path: Path = DEFAULT_CRITERIA_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    plot_path: Path = DEFAULT_PLOT_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    allow_network: bool = True,
) -> dict[str, Any]:
    res = compare_field_data(
        csv_path,
        criteria_path=criteria_path,
        cache_dir=cache_dir,
        allow_network=allow_network,
    )
    _draw_field_plot(res["simulatable_rows"], res["criteria"].max_abs_error_C, plot_path)
    report_md = render_field_report(res, plot_rel_path=plot_path.name)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare field readings against the frozen Chhat Thandi model.")
    parser.add_argument("csv_path", nargs="?", default=str(DEFAULT_TEMPLATE_CSV), help="Path to field CSV file")
    parser.add_argument("--report", default=str(DEFAULT_REPORT_PATH), help="Output markdown report path")
    parser.add_argument("--plot", default=str(DEFAULT_PLOT_PATH), help="Output PNG plot path")
    parser.add_argument("--offline", action="store_true", help="Use cached ERA5 weather only (no network)")
    args = parser.parse_args()

    res = run_field_compare(
        Path(args.csv_path),
        report_path=Path(args.report),
        plot_path=Path(args.plot),
        allow_network=not args.offline,
    )
    print(
        f"Field comparison complete: {res['total_rows']} rows "
        f"({res['n_simulatable']} simulatable, {len(res['empirical_rows'])} empirical, "
        f"{len(res['tape_flagged_rows'])} tape-flagged). Report: {args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
