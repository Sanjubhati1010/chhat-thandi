"""Unit and AppTest checks for Phase E Monte Carlo simulation & Risk page."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from sim.montecarlo import (
    MonteCarloInputs,
    build_mc_inputs_from_materials,
    run_monte_carlo,
)
from ui.state import PROFILE_SESSION_KEY, RoofProfile

BASE_DIR = Path(__file__).resolve().parent.parent
APP_PATH = str(BASE_DIR / "app.py")


def test_seed_reproducibility_and_n_10000():
    """Same fixed seed produces bit-identical arrays and percentiles across N=10,000 draws."""
    inp = MonteCarloInputs(
        option_id="cool_roof_paint",
        area_sqft=500.0,
        cost_per_sqft_min=30.0,
        cost_per_sqft_max=100.0,
        lifespan_years_min=3.0,
        lifespan_years_max=5.0,
        user_tariff_rs_per_kwh=8.0,
        saving_kwh_per_sqft_year_min=1.21,
        saving_kwh_per_sqft_year_max=1.30,
        saving_is_thermal_kwh=False,
        n_samples=10_000,
        seed=42,
    )
    r1 = run_monte_carlo(inp)
    r2 = run_monte_carlo(inp)

    assert r1.n_samples == 10_000
    assert r1.prob_recovered == r2.prob_recovered
    assert r1.p10_net_gain_rs == r2.p10_net_gain_rs
    assert r1.p50_net_gain_rs == r2.p50_net_gain_rs
    assert r1.p90_net_gain_rs == r2.p90_net_gain_rs
    assert np.array_equal(r1.samples["net_gain_rs"], r2.samples["net_gain_rs"])


def test_sampled_ranges_probability_bounds_and_tornado():
    """Every sampled input stays strictly inside published/assumed bounds and P10<=P50<=P90."""
    inp = MonteCarloInputs(
        option_id="demo_engine_option",
        area_sqft=400.0,
        cost_per_sqft_min=40.0,
        cost_per_sqft_max=90.0,
        lifespan_years_min=3.0,
        lifespan_years_max=5.0,
        user_tariff_rs_per_kwh=10.0,
        saving_kwh_per_sqft_year_min=4.0,
        saving_kwh_per_sqft_year_max=8.0,
        saving_source="engine",
        saving_is_thermal_kwh=True,
        cop_min=2.5,
        cop_max=3.2,
        n_samples=10_000,
        seed=123,
    )
    res = run_monte_carlo(inp)

    assert 0.0 <= res.prob_recovered <= 1.0
    assert res.p10_net_gain_rs <= res.p50_net_gain_rs <= res.p90_net_gain_rs

    s = res.samples
    assert np.all((s["cost_per_sqft"] >= 40.0) & (s["cost_per_sqft"] <= 90.0))
    assert np.all((s["lifespan_years"] >= 3.0) & (s["lifespan_years"] <= 5.0))
    assert np.all((s["tariff_rs_per_kwh"] >= 8.0) & (s["tariff_rs_per_kwh"] <= 12.0))
    assert np.all((s["saving_kwh_sqft_yr"] >= 4.0) & (s["saving_kwh_sqft_yr"] <= 8.0))
    assert np.all((s["ac_cop"] >= 2.5) & (s["ac_cop"] <= 3.2))

    # Cost and COP correlate negatively with net gain; lifespan/saving/tariff positively
    corr_map = {row["variable"]: row["rank_corr"] for row in res.tornado}
    assert corr_map["cost_per_sqft"] < 0.0
    assert corr_map["ac_cop"] < 0.0
    assert corr_map["saving_kwh_sqft_yr"] > 0.0
    assert corr_map["lifespan_years"] > 0.0
    # Tornado list sorted descending by |rank_corr|
    abs_corrs = [row["abs_rank_corr"] for row in res.tornado]
    assert abs_corrs == sorted(abs_corrs, reverse=True)


def test_zero_saving_gives_zero_probability():
    """When saving is zero and cost > 0, recovery probability MUST be strictly 0.0."""
    inp = MonteCarloInputs(
        option_id="zero_saving_case",
        area_sqft=500.0,
        cost_per_sqft_min=25.0,
        cost_per_sqft_max=75.0,
        lifespan_years_min=3.0,
        lifespan_years_max=5.0,
        user_tariff_rs_per_kwh=8.0,
        saving_kwh_per_sqft_year_min=0.0,
        saving_kwh_per_sqft_year_max=0.0,
        saving_is_thermal_kwh=False,
        n_samples=10_000,
        seed=42,
    )
    res = run_monte_carlo(inp)
    assert res.prob_recovered == 0.0
    assert res.p90_net_gain_rs < 0.0


def test_build_mc_inputs_from_materials_null_vs_paint():
    """Paint builds LBNL inputs; null-saving options return None unless engine data provided."""
    paint = build_mc_inputs_from_materials(
        "cool_roof_paint",
        area_sqft=500.0,
        user_tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
    )
    assert paint is not None
    assert paint.cost_lower_bound_assumed is True
    assert paint.cost_per_sqft_max == 100.0
    assert paint.saving_kwh_per_sqft_year_min == pytest.approx(20.0 / 10.7639, rel=1e-4)

    mud_no_engine = build_mc_inputs_from_materials(
        "mud_phuska",
        area_sqft=500.0,
        user_tariff_rs_per_kwh=8.0,
    )
    assert mud_no_engine is None


def test_risk_apptest_assumptions_hindi_meaning_and_fan_block(monkeypatch):
    """AppTest checks AC risk outputs, assumption notice, 2-sentence Hindi summary, and fan guard."""
    import ui.state as ui_state

    monkeypatch.setattr(
        ui_state,
        "load_feature_flags",
        lambda *a, **k: {"lab": False, "risk": True, "ask": False, "evidence": False},
    )
    monkeypatch.setattr(ui_state, "is_feature_enabled", lambda flag, *a, **k: flag == "risk")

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
    at.switch_page("app_pages/risk.py").run()
    at.button(key="risk_run_btn").click().run()

    assert len(at.exception) == 0
    md_all = "\n".join(m.value for m in at.markdown)
    sub_all = "\n".join(s.value for s in at.subheader)
    assert "सभी वितरण केवल मान्यताएं (Assumptions) हैं" in sub_all
    assert "Uniform" in md_all and "Triangular" in md_all
    assert "टॉरनेडो चार्ट" in md_all

    # Fan profile must block rupee risk analysis cleanly
    at.session_state[PROFILE_SESSION_KEY] = RoofProfile(
        roof_type="RCC flat",
        area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff=8.0,
        dark=True,
        insulated="no",
        cooling="fan",
    )
    at.run()
    assert len(at.exception) == 0
    assert any("रुपये वापसी की संभावना नहीं दिखाई जाती" in i.value for i in at.info)
