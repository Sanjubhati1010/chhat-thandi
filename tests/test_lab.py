"""Unit & AppTest checks for Phase D + Phase C3 honesty gates (app_pages/lab.py & ui/lab_logic.py)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from streamlit.testing.v1 import AppTest

from sim.engine import SimulationResult
from ui.lab_logic import (
    compute_ac_physics_vs_lbnl,
    compute_blind_temp_error_band,
    evaluate_all_lab_trust,
    parse_validation_verdict,
)
from ui.state import PROFILE_SESSION_KEY, RoofProfile

BASE_DIR = Path(__file__).resolve().parent.parent
APP_PATH = str(BASE_DIR / "app.py")


def _write_sample_layers(path: Path, *, source: str | None, confidence: str, include_null: bool) -> None:
    refl = "null" if include_null else "0.75"
    src_val = "null" if source is None else f'"{source}"'
    path.write_text(
        f"""
layers:
  - id: "bare_concrete_slab"
    name: "Concrete"
    thickness_m: 0.15
    conductivity_W_mK: 1.4
    density_kg_m3: 2300.0
    specific_heat_J_kgK: 880.0
    solar_reflectance: 0.30
    thermal_emittance: 0.90
    source: {src_val}
    confidence: "{confidence}"
  - id: "cool_roof_paint"
    name: "Paint"
    thickness_m: 0.001
    conductivity_W_mK: 0.25
    density_kg_m3: 1200.0
    specific_heat_J_kgK: 1500.0
    solar_reflectance: {refl}
    thermal_emittance: 0.90
    source: {src_val}
    confidence: "{confidence}"
""",
        encoding="utf-8",
    )


def _fake_sim_result(*, hours: int = 168, base_out: float = 55.0, base_in: float = 42.0, flux: float = 15.0) -> SimulationResult:
    dt = 300.0
    steps = hours * 12
    idx = np.arange(steps, dtype=float)
    angle = 2.0 * np.pi * (idx % (24 * 12)) / (24 * 12)
    t_out = base_out - 6.0 * np.cos(angle)
    t_in = base_in - 3.0 * np.cos(angle - 0.5)
    q_room = flux - 4.0 * np.cos(angle - 0.5)
    return SimulationResult(
        dt_seconds=dt,
        spinup_steps=864,
        time_hours=(idx + 0.5) / 12.0,
        t_surface_out_C=t_out,
        t_surface_in_C=t_in,
        q_room_in_W_m2=q_room,
        q_ext_in_W_m2=q_room,
        t_air_out_C=np.full(steps, 38.0),
        t_air_in_C=np.full(steps, 28.0),
        ghi_W_m2=np.full(steps, 500.0),
        final_cell_temps_C=np.array([35.0]),
        cell_dx_m=np.array([0.05]),
        cell_capacitance_J_m2K=np.array([10000.0]),
        stored_energy_change_J_m2=0.0,
        net_boundary_energy_J_m2=0.0,
        energy_balance_error_J_m2=0.0,
    )


def _fake_weather(hours: int = 168) -> dict[str, object]:
    return {
        "latitude": 26.9124,
        "longitude": 75.7873,
        "timezone": "Asia/Kolkata",
        "time": [f"2024-05-{10 + h // 24:02d}T{h % 24:02d}:00" for h in range(hours)],
        "temperature_2m": [38.0 + 6.0 * math.sin(2.0 * math.pi * (h % 24 - 9) / 24.0) for h in range(hours)],
        "relative_humidity_2m": [25.0] * hours,
        "shortwave_radiation": [500.0] * hours,
        "wind_speed_10m": [2.5] * hours,
        "cloud_cover": [10.0] * hours,
        "dew_point_2m": [14.0] * hours,
    }


def test_trust_badge_disabled_on_null_properties_or_bad_verdict(tmp_path: Path):
    """Trust badge is 'verified' ONLY when all layers are sourced+non-null AND verdict passes."""
    layers_file = tmp_path / "layers.yaml"
    report_file = tmp_path / "validation_report.md"

    # Case 1: valid properties + passing verdict -> verified
    _write_sample_layers(layers_file, source="IS 3792 / ASHRAE", confidence="verified", include_null=False)
    report_file.write_text("# Report\n\n## Verdict: Model reproduces the measurements within 11.2%\n", encoding="utf-8")
    ok, verdict = parse_validation_verdict(report_file)
    assert ok is True
    assert "reproduces" in verdict
    statuses = evaluate_all_lab_trust(layers_path=layers_file, validation_report_path=report_file)
    assert statuses["bare_concrete_slab"].verified is True
    assert statuses["cool_roof_paint"].verified is True
    assert statuses["cool_roof_paint"].badge_status == "verified-materials"

    # Case 2: verdict says "does not" -> MUST disable even when all properties are populated!
    report_file.write_text("# Report\n\n## Verdict: Model **does not reproduce the measurements**\n", encoding="utf-8")
    ok_bad, _ = parse_validation_verdict(report_file)
    assert ok_bad is False
    statuses_bad = evaluate_all_lab_trust(layers_path=layers_file, validation_report_path=report_file)
    assert statuses_bad["cool_roof_paint"].verified is False
    assert statuses_bad["cool_roof_paint"].badge_status == "unverified"

    # Case 3: verdict passes, but a layer property is null -> disabled naming missing property
    _write_sample_layers(layers_file, source="IS 3792", confidence="verified", include_null=True)
    report_file.write_text("# Report\n\n## Verdict: Model reproduces the measurements within 9%\n", encoding="utf-8")
    statuses_null = evaluate_all_lab_trust(layers_path=layers_file, validation_report_path=report_file)
    assert statuses_null["bare_concrete_slab"].verified is True
    assert statuses_null["cool_roof_paint"].verified is False
    assert "cool_roof_paint.solar_reflectance" in statuses_null["cool_roof_paint"].missing_properties

    # Case 3b: proxy material (e.g. common_earth_proxy) can NEVER produce a verified-materials badge
    proxy_layers = tmp_path / "proxy_layers.yaml"
    proxy_layers.write_text(
        """
layers:
  - id: "bare_concrete_slab"
    name: "Concrete"
    thickness_m: 0.15
    conductivity_W_mK: 1.58
    density_kg_m3: 2288.0
    specific_heat_J_kgK: 880.0
    solar_reflectance: 0.30
    thermal_emittance: 0.90
    source: "BEE BEEP Camp 2020"
    confidence: "medium"
  - id: "mud_phuska"
    name: "Mud Phuska with Soil Proxy"
    material_id: "common_earth_proxy"
    thickness_m: 0.075
    conductivity_W_mK: null
    density_kg_m3: null
    specific_heat_J_kgK: null
    solar_reflectance: 0.35
    thermal_emittance: 0.90
    source: null
    confidence: "unverified"
""",
        encoding="utf-8",
    )
    proxy_statuses = evaluate_all_lab_trust(layers_path=proxy_layers, validation_report_path=report_file)
    assert proxy_statuses["mud_phuska"].verified is False
    assert proxy_statuses["mud_phuska"].badge_status == "unverified"
    assert "mud_phuska" in proxy_statuses["mud_phuska"].proxy_layers

    # Case 4: default repo files -> baseline concrete is verified-materials, options with missing/null thickness stay disabled
    real_statuses = evaluate_all_lab_trust()
    assert real_statuses["bare_concrete_slab"].verified is True
    assert real_statuses["bare_concrete_slab"].badge_status == "verified-materials"
    assert "xps_sheets.thickness_m" in real_statuses["xps_sheets"].missing_properties
    assert "mud_phuska_mud_layer" in real_statuses["mud_phuska"].unsourced_layers
    for oid, st_obj in real_statuses.items():
        if oid != "bare_concrete_slab":
            assert st_obj.verified is False


def test_flux_rupee_disabled_and_blind_error_band_computed():
    """Phase C3 gate: flux-based COP/rupees stay disabled; blind error band equals 6.5 C."""
    for cooling_mode in ("fan", "cooler", "ac"):
        out = compute_ac_physics_vs_lbnl(
            option_id="cool_roof_paint",
            baseline_heat_gain_kwh_m2_day=1.3,
            option_heat_gain_kwh_m2_day=0.7,
            roof_area_sqft=500.0,
            tariff_rs_per_kwh=8.0,
            cooling=cooling_mode,
            roof_is_dark=True,
            insulated="no",
            roof_type="RCC flat",
            budget_rs=30000.0,
            monthly_bill_rs=3000.0,
        )
        assert out["show_rupees"] is False
        assert out["physics_ac_estimate"] is None

    band_c = compute_blind_temp_error_band()
    assert band_c == 6.5


def test_lab_apptest_honesty_gates_error_band_and_disabled_options(tmp_path: Path, monkeypatch):
    """AppTest checks: scope banner always shown, zero flux/rupee numbers, ±6.5 C error band, null options disabled."""
    import sim.engine as sim_engine
    import sim.layers as sim_layers
    import ui.lab_logic as lab_logic
    import ui.state as ui_state

    # Enable ONLY inside test monkeypatch (config/settings.yaml stays false)
    monkeypatch.setattr(
        ui_state,
        "load_feature_flags",
        lambda *a, **k: {"lab": True, "risk": False, "ask": False, "evidence": False},
    )
    monkeypatch.setattr(ui_state, "is_feature_enabled", lambda flag, *a, **k: flag == "lab")

    # 1. With real config/layers.yaml (8 options null), null options are disabled & scope notice shown
    at_blocked = AppTest.from_file(APP_PATH, default_timeout=120)
    at_blocked.session_state[PROFILE_SESSION_KEY] = RoofProfile(
        roof_type="RCC flat",
        area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff=8.0,
        dark=True,
        insulated="no",
        cooling="ac",
    )
    at_blocked.run()
    at_blocked.switch_page("app_pages/lab.py").run()
    assert len(at_blocked.exception) == 0
    assert any("अभी कोई भी विकल्प सिमुलेशन के लिए सत्यापित नहीं है" in w.value for w in at_blocked.warning)
    assert any("केवल एक स्थान (हैदराबाद की दफ्तर इमारतें)" in m.value for m in at_blocked.markdown)

    # Check exact English scope warning text when toggled to English even with null options
    at_blocked.segmented_control(key="lang_toggle").set_value("en").run()
    assert any(
        "validated at one site (Hyderabad office buildings), hot-season maxima only; not validated for Rajasthan or for non-slab options"
        in m.value
        for m in at_blocked.markdown
    )

    # 2. Mocked engine with verified layers -> temperature curves + ±6.5 C blind band, ZERO flux/rupee outputs
    layers_file = tmp_path / "layers.yaml"
    report_file = tmp_path / "validation_report.md"
    _write_sample_layers(layers_file, source="IS 3792 / ASTM", confidence="verified", include_null=False)
    report_file.write_text("# Report\n\n## Verdict: Model reproduces the measurements within 10%\n", encoding="utf-8")

    real_eval = lab_logic.evaluate_all_lab_trust
    monkeypatch.setattr(
        lab_logic,
        "evaluate_all_lab_trust",
        lambda **kwargs: real_eval(layers_path=layers_file, validation_report_path=report_file),
    )
    monkeypatch.setattr(lab_logic, "compute_blind_temp_error_band", lambda: 6.5)

    real_load = sim_layers.load_layers
    monkeypatch.setattr(sim_layers, "load_layers", lambda path=None: real_load(layers_file))
    monkeypatch.setattr(lab_logic, "fetch_jaipur_period_weather", lambda *a, **k: _fake_weather())

    def _mock_run_simulation(assembly, weather, cfg=None):
        if assembly.layers[0].id == "bare_concrete_slab":
            return _fake_sim_result(base_out=58.0, base_in=45.0, flux=18.0)
        return _fake_sim_result(base_out=42.0, base_in=34.0, flux=9.0)

    monkeypatch.setattr(sim_engine, "run_simulation", _mock_run_simulation)

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.session_state[PROFILE_SESSION_KEY] = RoofProfile(
        roof_type="RCC flat",
        area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff=8.0,
        dark=True,
        insulated="no",
        cooling="ac",
    )
    at.run()
    at.switch_page("app_pages/lab.py").run()
    at.segmented_control(key="lang_toggle").set_value("en").run()
    at.button(key="lab_run_btn").click().run()

    assert len(at.exception) == 0
    md_all = "\n".join(m.value for m in at.markdown)
    cap_all = "\n".join(c.value for c in at.caption)
    info_all = "\n".join(i.value for i in at.info)

    assert "validated at one site (Hyderabad office buildings)" in md_all
    assert "±6.5 °C" in cap_all
    assert "absolute temperature only" in cap_all
    assert "validation_report.md" in cap_all
    assert "rupee/COP estimates are disabled" in info_all
    assert "understated the black-vs-white temperature difference by about 27 percent" in info_all
    assert "real benefit may be larger than shown" in info_all
    assert "understated the black-vs-white temperature difference by about 27 percent" in cap_all
    # Strict gate: ZERO COP, ZERO kWh/m2/day, ZERO flux-based rupee numbers
    assert "kWh/m²/day" not in md_all
    assert "₹7,432" not in md_all
    assert "COP 2.5" not in md_all
