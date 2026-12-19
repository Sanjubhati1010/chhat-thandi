"""Pure Python logic, trust-badge gating, and AC/comfort helpers for app_pages/lab.py."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from calc.savings import SQFT_PER_M2, calculate_options
from sim.engine import SimulationResult
from sim.layers import (
    DEFAULT_LAYERS_PATH,
    MaterialLayer,
    REQUIRED_OUTER_SURFACE_PROPERTIES,
    REQUIRED_THERMAL_PROPERTIES,
    load_layers,
)
from sim.metrics import compute_metrics
from sim.weather import fetch_hourly_weather, find_hottest_7day_window, typical_hot_week

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_VALIDATION_REPORT_PATH = BASE_DIR / "reports" / "validation_report.md"

JAIPUR_LAT = 26.9124
JAIPUR_LON = 75.7873
JAIPUR_ARCHIVE_DEFAULT_YEAR = 2024

# Explicit COP assumption range for converting thermal roof heat-gain reduction into
# AC cooling electricity reduction. Kept strictly separate from LBNL study figures.
ASSUMED_AC_COP_MIN = 2.5
ASSUMED_AC_COP_MAX = 3.2


@dataclass(frozen=True)
class LabOptionSpec:
    """Mapping between a UI option, its physics layer stack, and calc/materials id."""

    id: str
    layer_ids: tuple[str, ...]
    calc_option_id: str | None = None
    is_baseline: bool = False


LAB_BASELINE_SPECS: tuple[LabOptionSpec, ...] = (
    LabOptionSpec(
        id="bare_concrete_slab",
        layer_ids=("bare_concrete_slab",),
        calc_option_id=None,
        is_baseline=True,
    ),
)

LAB_OPTION_SPECS: tuple[LabOptionSpec, ...] = (
    LabOptionSpec(
        id="cool_roof_paint",
        layer_ids=("cool_roof_paint", "bare_concrete_slab"),
        calc_option_id="cool_roof_paint",
    ),
    LabOptionSpec(
        id="mud_phuska",
        layer_ids=("mud_phuska", "bare_concrete_slab"),
        calc_option_id="mud_phuska",
    ),
    LabOptionSpec(
        id="lime_concrete",
        layer_ids=("lime_concrete", "bare_concrete_slab"),
        calc_option_id="lime_concrete",
    ),
    LabOptionSpec(
        id="xps_sheets",
        layer_ids=("xps_sheets", "bare_concrete_slab"),
        calc_option_id="xps_sheets",
    ),
    LabOptionSpec(
        id="broken_china_mosaic",
        layer_ids=("broken_china_mosaic", "bare_concrete_slab"),
        calc_option_id="broken_china_mosaic",
    ),
    LabOptionSpec(
        id="heat_insulation_tiles",
        layer_ids=("heat_insulation_tiles", "bare_concrete_slab"),
        calc_option_id="heat_insulation_tiles",
    ),
    LabOptionSpec(
        id="hollow_tiles",
        layer_ids=("hollow_tiles", "bare_concrete_slab"),
        calc_option_id="hollow_tiles",
    ),
    LabOptionSpec(
        id="thermocrete",
        layer_ids=("thermocrete", "bare_concrete_slab"),
        calc_option_id="thermocrete",
    ),
)


@dataclass(frozen=True)
class TrustStatus:
    """Computed trust badge state for a baseline or option stack."""

    option_id: str
    verified: bool
    badge_status: str  # "verified" | "unverified"
    missing_properties: tuple[str, ...]
    unsourced_layers: tuple[str, ...]
    validation_verdict: str
    validation_passed: bool


def parse_validation_verdict(
    report_path: Path = DEFAULT_VALIDATION_REPORT_PATH,
) -> tuple[bool, str]:
    """Read reports/validation_report.md verdict honestly.

    Returns (passed, verdict_text). `passed` is True ONLY when the report exists
    and its Status/Verdict does NOT contain 'does not' or 'blocked'.
    """
    if not report_path.exists():
        return False, "validation report missing (reports/validation_report.md)"

    text = report_path.read_text(encoding="utf-8")
    verdict_line = ""
    for line in text.splitlines():
        clean = line.strip()
        if clean.lower().startswith("## status:") or clean.lower().startswith("## verdict:"):
            verdict_line = clean.lstrip("#").strip()
            break

    if not verdict_line:
        return False, "validation verdict missing in reports/validation_report.md"

    lowered = verdict_line.lower()
    # Normalize markdown bold markers before matching
    normalized = re.sub(r"[`*]+", "", lowered)
    if "does not" in normalized or "blocked" in normalized:
        return False, re.sub(r"[`*]+", "", verdict_line).strip()

    if "reproduces" in normalized or "partly" in normalized:
        return True, re.sub(r"[`*]+", "", verdict_line).strip()

    return False, re.sub(r"[`*]+", "", verdict_line).strip()


def evaluate_stack_trust(
    spec: LabOptionSpec,
    layers_map: dict[str, MaterialLayer],
    *,
    validation_passed: bool,
    validation_verdict: str,
) -> TrustStatus:
    """Check whether all layers have sourced non-null properties AND validation passes."""
    missing_props: list[str] = []
    unsourced: list[str] = []

    for idx, lid in enumerate(spec.layer_ids):
        layer = layers_map.get(lid)
        if layer is None:
            missing_props.append(f"{lid}.<missing_layer>")
            unsourced.append(lid)
            continue

        if layer.optical_only:
            req = list(REQUIRED_OUTER_SURFACE_PROPERTIES)
        elif layer.thermal_resistance_m2K_W is not None:
            req = ["thermal_resistance_m2K_W"]
            if idx == 0:
                req.extend(REQUIRED_OUTER_SURFACE_PROPERTIES)
        else:
            req = list(REQUIRED_THERMAL_PROPERTIES)
            if idx == 0:
                req.extend(REQUIRED_OUTER_SURFACE_PROPERTIES)

        for prop in req:
            if getattr(layer, prop) is None:
                missing_props.append(f"{lid}.{prop}")

        src_ok = bool(layer.source and layer.source.strip())
        conf = (layer.confidence or "").strip().lower()
        demo_marker = "demo" in (layer.source or "").lower() or conf == "demo"
        if not src_ok or conf in ("", "unverified") or demo_marker:
            unsourced.append(lid)

    verified = bool(validation_passed and not missing_props and not unsourced)
    return TrustStatus(
        option_id=spec.id,
        verified=verified,
        badge_status="verified" if verified else "unverified",
        missing_properties=tuple(missing_props),
        unsourced_layers=tuple(unsourced),
        validation_verdict=validation_verdict,
        validation_passed=validation_passed,
    )


def evaluate_all_lab_trust(
    *,
    layers_path: Path = DEFAULT_LAYERS_PATH,
    validation_report_path: Path = DEFAULT_VALIDATION_REPORT_PATH,
) -> dict[str, TrustStatus]:
    """Compute trust badges from config/layers.yaml and reports/validation_report.md."""
    layers_map = load_layers(layers_path)
    val_ok, val_verdict = parse_validation_verdict(validation_report_path)
    statuses: dict[str, TrustStatus] = {}
    for spec in LAB_BASELINE_SPECS + LAB_OPTION_SPECS:
        statuses[spec.id] = evaluate_stack_trust(
            spec,
            layers_map,
            validation_passed=val_ok,
            validation_verdict=val_verdict,
        )
    return statuses


def extract_peak_day_24h(result: SimulationResult, weather: dict[str, Any]) -> dict[str, list[float]]:
    """Extract the 24 hourly temperatures for the day of peak outer surface temperature."""
    m = compute_metrics(result)
    out_h = np.asarray(m["hourly_outer_surface_temp_C"], dtype=float)
    in_h = np.asarray(m["hourly_inner_surface_temp_C"], dtype=float)
    air_h = np.asarray(weather["temperature_2m"], dtype=float)

    n_hours = out_h.shape[0]
    n_days = max(1, n_hours // 24)
    peak_idx = int(np.argmax(out_h[: n_days * 24]))
    peak_day = peak_idx // 24
    start = peak_day * 24
    end = min(start + 24, n_hours)

    return {
        "hour": list(range(end - start)),
        "outer_surface_C": [float(x) for x in out_h[start:end]],
        "inner_surface_C": [float(x) for x in in_h[start:end]],
        "outdoor_air_C": [float(x) for x in air_h[start:end]],
    }


def fetch_jaipur_period_weather(
    month: int | None = None,
    *,
    years: int | Sequence[int] = 3,
    cache_dir: Path | None = None,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Load Jaipur typical hot week (overall across years, or hottest 7d within a chosen month)."""
    if month is None:
        return typical_hot_week(
            JAIPUR_LAT,
            JAIPUR_LON,
            years=years,
            cache_dir=cache_dir,
            end_year=JAIPUR_ARCHIVE_DEFAULT_YEAR,
            allow_network=allow_network,
        )

    import calendar

    yr = JAIPUR_ARCHIVE_DEFAULT_YEAR if isinstance(years, int) else int(list(years)[-1])
    last_day = calendar.monthrange(yr, int(month))[1]
    start_d = f"{yr:04d}-{int(month):02d}-01"
    end_d = f"{yr:04d}-{int(month):02d}-{last_day:02d}"
    raw_month = fetch_hourly_weather(
        JAIPUR_LAT,
        JAIPUR_LON,
        start_d,
        end_d,
        cache_dir=cache_dir,
        allow_network=allow_network,
    )
    return find_hottest_7day_window(raw_month)


def compute_ac_physics_vs_lbnl(
    *,
    option_id: str,
    baseline_heat_gain_kwh_m2_day: float,
    option_heat_gain_kwh_m2_day: float,
    roof_area_sqft: float,
    tariff_rs_per_kwh: float,
    cooling: str,
    roof_is_dark: bool,
    insulated: str,
    roof_type: str,
    budget_rs: float,
    monthly_bill_rs: float,
) -> dict[str, Any]:
    """Return cooling-mode appropriate economics.

    - fan / cooler: strictly comfort-only (`show_rupees=False`, NO electricity or rupee estimates).
    - ac: returns BOTH a separate physics COP-assumption estimate range AND (if available)
      the LBNL-based study range from calc/savings.py side-by-side, never merged.
    """
    cooling_norm = (cooling or "").strip().lower()
    if cooling_norm in ("fan", "cooler"):
        return {
            "show_rupees": False,
            "physics_ac_estimate": None,
            "lbnl_study_estimate": None,
        }

    area_m2 = float(roof_area_sqft) / SQFT_PER_M2
    thermal_drop_kwh_m2_day = max(0.0, float(baseline_heat_gain_kwh_m2_day) - float(option_heat_gain_kwh_m2_day))
    daily_thermal_kwh = thermal_drop_kwh_m2_day * area_m2

    # Conservative min saving uses higher COP; max saving uses lower COP
    daily_elec_min = round(daily_thermal_kwh / ASSUMED_AC_COP_MAX, 3)
    daily_elec_max = round(daily_thermal_kwh / ASSUMED_AC_COP_MIN, 3)
    daily_rs_min = round(daily_elec_min * float(tariff_rs_per_kwh), 2)
    daily_rs_max = round(daily_elec_max * float(tariff_rs_per_kwh), 2)

    # Compute LBNL-based annual benchmark strictly via calc/savings.py without blending
    calc_out = calculate_options(
        roof_area_sqft=float(roof_area_sqft),
        budget_rs=float(budget_rs),
        monthly_bill_rs=float(monthly_bill_rs),
        tariff_rs_per_kwh=float(tariff_rs_per_kwh),
        roof_is_dark=bool(roof_is_dark),
        insulated=insulated,
        cooling="ac",
        roof_type=roof_type or "RCC flat",
    )
    lbnl_match = next((o for o in calc_out["options"] if o["id"] == option_id), None)
    lbnl_saving = lbnl_match["annual_saving_rs"] if lbnl_match else None

    return {
        "show_rupees": True,
        "physics_ac_estimate": {
            "cop_min": ASSUMED_AC_COP_MIN,
            "cop_max": ASSUMED_AC_COP_MAX,
            "daily_kwh_min": daily_elec_min,
            "daily_kwh_max": daily_elec_max,
            "daily_rs_min": daily_rs_min,
            "daily_rs_max": daily_rs_max,
            "is_assumption": True,
        },
        "lbnl_study_estimate": lbnl_saving if isinstance(lbnl_saving, dict) else None,
        "lbnl_study_source": lbnl_match.get("saving_source") if lbnl_match else None,
    }
