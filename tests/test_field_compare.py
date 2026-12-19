"""Offline unit tests for Phase F1 field protocol, criteria parsing, and scripts/field_compare.py."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import pytest

from scripts.field_compare import (
    DEFAULT_CRITERIA_PATH,
    DEFAULT_TEMPLATE_CSV,
    compare_field_data,
    parse_field_criteria,
    run_field_compare,
)
from sim.engine import SimulationConfig, run_simulation
from sim.layers import InnerBoundaryCondition, build_assembly
from sim.metrics import compute_metrics
from sim.weather import fetch_hourly_weather

BASE_DIR = Path(__file__).resolve().parent.parent


def _write_cached_jaipur_hot_weather(cache_dir: Path, start_date: str = "2026-05-12", days: int = 5) -> dict[str, object]:
    """Write a deterministic synthetic ERA5-format Open-Meteo cache file for (26.91, 75.79)."""
    import datetime as dt

    d0 = dt.date.fromisoformat(start_date)
    n_hours = days * 24
    times: list[str] = []
    temps: list[float] = []
    rh: list[float] = []
    ghi: list[float] = []
    wind: list[float] = []
    cloud: list[float] = []
    dew: list[float] = []

    for h in range(n_hours):
        day_offset = h // 24
        hr = h % 24
        cur_d = (d0 + dt.timedelta(days=day_offset)).isoformat()
        times.append(f"{cur_d}T{hr:02d}:00")
        t_air = 34.0 + 9.0 * math.sin(2.0 * math.pi * (hr - 9) / 24.0)
        solar = max(0.0, 920.0 * math.sin(math.pi * (hr - 6) / 12.0)) if 6 <= hr <= 18 else 0.0
        temps.append(t_air)
        rh.append(22.0)
        ghi.append(solar)
        wind.append(2.0)
        cloud.append(5.0)
        dew.append(12.0)

    payload = {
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
        "cache_hit": True,
    }
    end_date = (d0 + dt.timedelta(days=days - 1)).isoformat()
    cache_path = cache_dir / f"open_meteo_26.910_75.790_{start_date}_{end_date}_Asia_Kolkata_synthetic.json"
    cache_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def test_docs_protocol_criteria_and_privacy_gitignore():
    """Phase F1 docs exist, criteria parse cleanly, template has 19 columns, and data/field/ is gitignored."""
    assert (BASE_DIR / "docs" / "FIELD_PROTOCOL.md").exists()
    assert (BASE_DIR / "docs" / "FIELD_CRITERIA.md").exists()
    assert DEFAULT_TEMPLATE_CSV.exists()

    protocol_text = (BASE_DIR / "docs" / "FIELD_PROTOCOL.md").read_text(encoding="utf-8")
    assert "30 सेमी" in protocol_text and "30 cm" in protocol_text
    assert "09:00" in protocol_text and "17:00" in protocol_text
    assert "टेप" in protocol_text and "black electrical tape" in protocol_text

    criteria = parse_field_criteria(DEFAULT_CRITERIA_PATH)
    assert criteria.max_abs_error_C == 5.0
    assert criteria.min_pointwise_agreement_pct == 70.0
    assert criteria.min_pairwise_order_pct == 80.0
    assert criteria.tape_flag_threshold_C == 3.0

    header = DEFAULT_TEMPLATE_CSV.read_text(encoding="utf-8").strip().split(",")
    assert len(header) == 19
    assert "tape_patch_C" in header and "lat_2dp" in header and "lon_2dp" in header

    gitignore_text = (BASE_DIR / ".gitignore").read_text(encoding="utf-8")
    assert "data/field/" in gitignore_text

    readme_text = (BASE_DIR / "README.md").read_text(encoding="utf-8")
    assert "only aggregated results may be shared" in readme_text

    proc = subprocess.run(
        ["git", "check-ignore", "-q", "data/field/test_site.csv"],
        cwd=str(BASE_DIR),
    )
    assert proc.returncode == 0


def test_field_compare_offline_synthetic_routing_tape_flag_and_criteria(tmp_path: Path, monkeypatch):
    """Offline synthetic run: simulatable RCC/paint/XPS agree, mud/thatch/tin go to empirical table, tape >3 C flagged."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    weather = _write_cached_jaipur_hot_weather(cache_dir, start_date="2026-05-12", days=5)

    # Disallow any network calls
    def _no_net(*args, **kwargs):
        raise AssertionError("Network must NOT be called during offline field comparison!")

    monkeypatch.setattr("sim.weather.urllib.request.urlopen", _no_net)

    # Precompute expected model temperatures on 2026-05-15 at 13:00 and 15:00 so synthetic
    # site readings reflect realistic agree/disagree behaviors without randomness.
    cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)
    bc_30 = InnerBoundaryCondition(mode="constant", air_temp_C=30.0)
    bare_m = compute_metrics(run_simulation(build_assembly(["bare_concrete_slab"], bc_30), weather, cfg))
    white_m = compute_metrics(
        run_simulation(build_assembly(["white_cool_coating", "bare_concrete_slab"], bc_30), weather, cfg)
    )
    xps_m = compute_metrics(
        run_simulation(
            build_assembly(["white_cool_coating", "xps_sheets", "bare_concrete_slab"], bc_30, thickness_overrides={"xps_sheets": 0.05}),
            weather,
            cfg,
        )
    )

    idx_13 = list(weather["time"]).index("2026-05-15T13:00")
    pred_bare_13 = float(bare_m["hourly_outer_surface_temp_C"][idx_13])
    pred_white_13 = float(white_m["hourly_outer_surface_temp_C"][idx_13])
    pred_xps_13 = float(xps_m["hourly_outer_surface_temp_C"][idx_13])

    # Verify the frozen model preserves bare > white (~warm/cool physics ordering)
    assert pred_bare_13 > pred_white_13 + 8.0

    csv_path = tmp_path / "synthetic_field.csv"
    csv_path.write_text(
        "\n".join(
            [
                "site_id,date,time_local,lat_2dp,lon_2dp,roof_type,top_layer,colour,age_years,layer_thickness_notes,surface_median_C,tape_patch_C,ceiling_median_C,room_air_C,shade_air_C,sky,wind_estimate,cooling_in_room,notes",
                # 1. Simulatable bare RCC (agrees within 5 C, consistent with tape)
                f"S-01,2026-05-15,13:00,26.91,75.79,RCC flat,bare,grey,10,RCC 150 mm,{pred_bare_13 - 1.2:.1f},{pred_bare_13 - 0.8:.1f},38.5,30.0,41.0,clear,light,fan,synthetic",
                # 2. Simulatable white painted RCC (agrees with model, BUT shiny/white IR misreads by > 3 C vs black tape!)
                f"S-02,2026-05-15,13:00,26.91,75.79,RCC flat,cool_roof_paint,white,1,RCC 150 mm,{pred_white_13 - 3.8:.1f},{pred_white_13 + 0.2:.1f},34.0,30.0,41.0,clear,light,fan,white IR bias",
                # 3. Simulatable XPS over RCC with recorded 50 mm thickness (agrees cleanly)
                f"S-03,2026-05-15,13:00,26.91,75.79,RCC flat,xps,white,2,XPS 50 mm + white coat,{pred_xps_13 + 0.7:.1f},{pred_xps_13 + 0.5:.1f},31.5,30.0,41.0,clear,light,AC,synthetic",
                # 4. XPS WITHOUT thickness -> must NOT use a default; goes to empirical table
                "S-04,2026-05-15,13:00,26.91,75.79,RCC flat,xps,white,2,unknown thickness,39.0,39.5,32.0,30.0,41.0,clear,light,fan,missing thickness",
                # 5. Unsimulatable Mud Phuska -> empirical table
                "S-05,2026-05-15,13:00,26.91,75.79,RCC flat,mud_phuska,terracotta,12,approx 75 mm mud + brick,49.5,49.0,35.5,30.0,41.0,clear,light,cooler,traditional roof",
                # 6. Unsimulatable Tin roof with large shiny-surface IR error vs black tape (> 3 C) -> empirical + tape flagged
                "S-06,2026-05-15,13:00,26.91,75.79,tin,bare_metal,silver,5,thin corrugated sheet,44.0,58.5,49.0,34.0,41.0,clear,light,fan,shiny tin",
                # 7. Unsimulatable Thatch roof -> empirical table
                "S-07,2026-05-15,13:00,26.91,75.79,thatch,bamboo_thatch,brown,2,unknown,41.0,41.5,33.5,29.5,41.0,clear,light,none,shaded underside",
            ]
        ),
        encoding="utf-8",
    )

    report_path = tmp_path / "field_report.md"
    plot_path = tmp_path / "field_plot.png"

    res = run_field_compare(
        csv_path,
        criteria_path=DEFAULT_CRITERIA_PATH,
        report_path=report_path,
        plot_path=plot_path,
        cache_dir=cache_dir,
        allow_network=False,
    )

    assert res["total_rows"] == 7
    assert res["n_simulatable"] == 3
    assert {r["site_id"] for r in res["simulatable_rows"]} == {"S-01", "S-02", "S-03"}
    # Unsimulatable rows (missing XPS thickness, mud phuska, tin, thatch) are NEVER dropped
    assert {r["site_id"] for r in res["empirical_rows"]} == {"S-04", "S-05", "S-06", "S-07"}
    # Both S-02 (white IR offset 4.0 C) and S-06 (tin offset 14.5 C) exceed > 3.0 C tape threshold
    assert {r["site_id"] for r in res["tape_flagged_rows"]} == {"S-02", "S-06"}

    # Agreement check against parsed 70% / 80% criteria
    assert res["pass_pointwise"] is True  # 3/3 = 100% >= 70%
    assert res["pass_pairwise"] is True
    assert report_path.exists() and plot_path.exists()
    assert len(res["per_site_summary"]) == 3
    assert len(res["per_day_summary"]) == 1 and res["per_day_summary"][0]["pass_rate_pct"] == 100.0
    assert len(res["option_vs_baseline_pairs"]) == 2
    assert all(p["meas_diff_C"] < 0 and p["pred_diff_C"] < 0 for p in res["option_vs_baseline_pairs"])

    report_md = report_path.read_text(encoding="utf-8")
    assert "S-05" in report_md and "mud_phuska" in report_md
    assert "S-06" in report_md and "tin" in report_md
    assert "S-07" in report_md and "thatch" in report_md
    assert "FLAGGED (>3 C)" in report_md
    assert "missing XPS thickness_m" in report_md
    assert "Pass Rate per Site" in report_md and "Pass Rate per Day" in report_md
    assert "not independent" in report_md and "optimistic" in report_md
    assert "Option-minus-Baseline Pair Differences" in report_md

    # Prove thresholds come directly from criteria_path (NOT hardcoded):
    # Setting a stricter max_abs_error_C (e.g. 0.5 C) in a temporary criteria file MUST flip pass_pointwise to False.
    strict_criteria = tmp_path / "strict_criteria.md"
    strict_criteria.write_text(
        DEFAULT_CRITERIA_PATH.read_text(encoding="utf-8").replace("5.0 °C", "0.5 °C"),
        encoding="utf-8",
    )
    strict_res = compare_field_data(
        csv_path,
        criteria_path=strict_criteria,
        cache_dir=cache_dir,
        allow_network=False,
    )
    assert strict_res["criteria"].max_abs_error_C == 0.5
    assert strict_res["pass_pointwise"] is False
