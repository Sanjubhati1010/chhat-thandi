"""Unit tests for calc/savings.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from calc.savings import NO_SAVING_DATA, SQFT_PER_M2, calculate_options


def _base_kwargs(**overrides):
    params = {
        "roof_area_sqft": 200.0,
        "budget_rs": 25000.0,
        "monthly_bill_rs": 1500.0,
        "tariff_rs_per_kwh": 7.0,
        "roof_is_dark": False,
        "insulated": "no",
        "cooling": "ac",
        "roof_type": "RCC flat",
    }
    params.update(overrides)
    return params


def test_null_savings_never_guess_numbers():
    out = calculate_options(**_base_kwargs())
    null_opts = [o for o in out["options"] if o["id"] != "cool_roof_paint"]
    assert len(null_opts) == 15

    for opt in null_opts:
        assert opt["annual_saving_rs"] == NO_SAVING_DATA
        assert opt["annual_saving_rs_min"] is None
        assert opt["annual_saving_rs_max"] is None
        assert opt["annual_saving_kwh_min"] is None
        assert opt["annual_saving_kwh_max"] is None
        assert opt["payback_years"] == NO_SAVING_DATA
        assert opt["is_estimate"] is False


def test_budget_status_min_null_and_max_null():
    # Area=100:
    # - cool_roof_paint has cost_per_sqft_min=None, cost_per_sqft_max=100 -> total_cost_max=10000 ("up to Rs 10000")
    # - modified_bitumen_membrane has cost_per_sqft_min=200, cost_per_sqft_max=None -> total_cost_min=20000 ("from Rs 20000")
    # - green_net_shading has 150..200 -> 15000..20000
    low_budget = calculate_options(**_base_kwargs(roof_area_sqft=100.0, budget_rs=5000.0))
    by_id_low = {o["id"]: o for o in low_budget["options"]}
    assert by_id_low["cool_roof_paint"]["cost_display"] == "up to Rs 10000"
    assert by_id_low["cool_roof_paint"]["budget_status"] == "may fit"
    assert by_id_low["modified_bitumen_membrane"]["cost_display"] == "from Rs 20000"
    assert by_id_low["modified_bitumen_membrane"]["budget_status"] == "over_budget"

    mid_budget = calculate_options(**_base_kwargs(roof_area_sqft=100.0, budget_rs=17500.0))
    by_id_mid = {o["id"]: o for o in mid_budget["options"]}
    assert by_id_mid["cool_roof_paint"]["budget_status"] == "fits"
    assert by_id_mid["green_net_shading"]["budget_status"] == "may fit"
    assert by_id_mid["modified_bitumen_membrane"]["budget_status"] == "over_budget"

    high_budget = calculate_options(**_base_kwargs(roof_area_sqft=100.0, budget_rs=50000.0))
    by_id_high = {o["id"]: o for o in high_budget["options"]}
    # Never call an option "fits" when max cost is unknown
    assert by_id_high["modified_bitumen_membrane"]["budget_status"] == "may fit"
    assert by_id_high["green_net_shading"]["budget_status"] == "fits"


def test_dark_vs_normal_roof_savings():
    area = 100.0
    tariff = 8.0

    normal = calculate_options(**_base_kwargs(roof_area_sqft=area, tariff_rs_per_kwh=tariff, roof_is_dark=False))
    paint_norm = next(o for o in normal["options"] if o["id"] == "cool_roof_paint")
    assert paint_norm["is_estimate"] is True
    assert paint_norm["saving_basis"] == "concrete_to_white"
    assert paint_norm["annual_saving_rs_min"] == pytest.approx(1.21 * area * tariff, rel=1e-4)
    assert paint_norm["annual_saving_rs_max"] == pytest.approx(1.30 * area * tariff, rel=1e-4)
    assert "estimate" in paint_norm["annual_saving_rs"]["display"].lower()

    dark = calculate_options(**_base_kwargs(roof_area_sqft=area, tariff_rs_per_kwh=tariff, roof_is_dark=True))
    paint_dark = next(o for o in dark["options"] if o["id"] == "cool_roof_paint")
    assert paint_dark["is_estimate"] is True
    assert paint_dark["saving_basis"] == "dark_roof_to_white"
    expected_min_kwh = round((20.0 / SQFT_PER_M2) * area, 2)
    expected_max_kwh = round((22.0 / SQFT_PER_M2) * area, 2)
    assert paint_dark["annual_saving_rs_min"] == pytest.approx(expected_min_kwh * tariff, rel=1e-4)
    assert paint_dark["annual_saving_rs_max"] == pytest.approx(expected_max_kwh * tariff, rel=1e-4)
    assert paint_dark["annual_saving_rs_min"] > paint_norm["annual_saving_rs_min"]


def test_payback_only_when_both_ranges_exist(tmp_path: Path):
    # Real materials.yaml: cool_roof_paint has cost_per_sqft_min=null, so payback range is unavailable
    real_out = calculate_options(**_base_kwargs())
    paint = next(o for o in real_out["options"] if o["id"] == "cool_roof_paint")
    assert isinstance(paint["payback_years"], str)
    assert "unavailable" in paint["payback_years"].lower()

    # Synthetic YAML where BOTH full cost range (min & max) and saving range exist
    fixture = {
        "source_docs": {},
        "options": [
            {
                "id": "bounded_paint",
                "name_en": "Bounded Paint",
                "name_hi": "पेंट",
                "cost_per_sqft_min": 50,
                "cost_per_sqft_max": 100,
                "life_months_min": 36,
                "life_months_max": 60,
                "weight_warning": False,
                "pros": [],
                "cons": [],
                "saving_kwh_per_sqft_year_min": 1.0,
                "saving_kwh_per_sqft_year_max": 2.0,
                "saving_caveats": ["Test caveat"],
                "saving_source": {"doc": "lbnl_report"},
            }
        ],
    }
    yaml_path = tmp_path / "materials.yaml"
    yaml_path.write_text(yaml.safe_dump(fixture), encoding="utf-8")

    out = calculate_options(
        **_base_kwargs(roof_area_sqft=100.0, tariff_rs_per_kwh=10.0),
        materials_path=yaml_path,
    )
    opt = out["options"][0]
    # Cost: 5000..10000; Annual saving: 1000..2000 -> Payback: 5000/2000=2.5 .. 10000/1000=10.0
    assert opt["payback_years"]["min"] == 2.5
    assert opt["payback_years"]["max"] == 10.0
    assert opt["payback_years"]["is_estimate"] is True
    assert "estimate" in opt["payback_years"]["display"].lower()


def test_weight_warning_flag_and_safety_passthrough():
    out = calculate_options(**_base_kwargs())
    by_id = {o["id"]: o for o in out["options"]}

    assert by_id["heat_insulation_tiles"]["needs_structural_check"] is True
    assert by_id["mud_phuska"]["needs_structural_check"] is True
    assert by_id["cool_roof_paint"]["needs_structural_check"] is False
    assert by_id["cool_roof_paint"]["season_limit"] is not None
    assert any("rainy season" in note.lower() for note in by_id["cool_roof_paint"]["safety_notes"])
    assert len(out["safety_notes"]) == 4


def test_caveats_for_fan_cooler_and_insulated_without_scaling():
    ac_uninsulated = calculate_options(**_base_kwargs(cooling="ac", insulated="no"))
    fan_insulated = calculate_options(**_base_kwargs(cooling="fan", insulated="yes"))
    cooler_out = calculate_options(**_base_kwargs(cooling="cooler", insulated="unknown"))

    paint_ac = next(o for o in ac_uninsulated["options"] if o["id"] == "cool_roof_paint")
    paint_fan = next(o for o in fan_insulated["options"] if o["id"] == "cool_roof_paint")
    paint_cooler = next(o for o in cooler_out["options"] if o["id"] == "cool_roof_paint")

    # Numbers must NOT be scaled
    assert paint_fan["annual_saving_rs_min"] == paint_ac["annual_saving_rs_min"]
    assert paint_fan["annual_saving_rs_max"] == paint_ac["annual_saving_rs_max"]

    assert "study was on AC buildings; saving is likely lower, not quantified" in paint_fan["saving_caveats"]
    assert "saving is likely lower on an insulated roof, not quantified" in paint_fan["saving_caveats"]
    assert "study was on AC buildings; saving is likely lower, not quantified" in paint_cooler["saving_caveats"]
    assert paint_fan["saving_source"] is not None
    assert paint_fan["compatibility_note"] == "roof type compatibility not verified"


def test_tariff_is_required_without_default():
    with pytest.raises(TypeError):
        calculate_options(
            roof_area_sqft=100.0,
            budget_rs=10000.0,
            monthly_bill_rs=1000.0,
            roof_is_dark=False,
            insulated="no",
            cooling="ac",
            roof_type="RCC flat",
        )
