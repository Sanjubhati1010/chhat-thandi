"""Unit tests for calc/savings.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from calc.savings import (
    BILL_SANITY_WARNING_HI,
    FAN_COOLER_NO_SAVING,
    NO_SAVING_DATA,
    SQFT_PER_M2,
    calculate_options,
)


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


def test_caveats_and_no_rupee_saving_for_fan_cooler():
    ac_uninsulated = calculate_options(**_base_kwargs(cooling="ac", insulated="no"))
    fan_insulated = calculate_options(**_base_kwargs(cooling="fan", insulated="yes"))
    cooler_out = calculate_options(**_base_kwargs(cooling="cooler", insulated="unknown"))

    paint_ac = next(o for o in ac_uninsulated["options"] if o["id"] == "cool_roof_paint")
    paint_fan = next(o for o in fan_insulated["options"] if o["id"] == "cool_roof_paint")
    paint_cooler = next(o for o in cooler_out["options"] if o["id"] == "cool_roof_paint")

    assert paint_ac["is_estimate"] is True
    assert paint_fan["annual_saving_rs"] == FAN_COOLER_NO_SAVING
    assert paint_fan["annual_saving_rs_min"] is None
    assert paint_fan["annual_saving_rs_max"] is None
    assert paint_fan["payback_years"] == FAN_COOLER_NO_SAVING
    assert paint_fan["is_estimate"] is False
    assert paint_fan["cost_display"] == paint_ac["cost_display"]
    assert paint_fan["lifespan"] == paint_ac["lifespan"]

    assert paint_cooler["annual_saving_rs"] == FAN_COOLER_NO_SAVING
    assert paint_cooler["payback_years"] == FAN_COOLER_NO_SAVING
    assert paint_cooler["is_estimate"] is False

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


def test_budget_note_and_xps_china_mosaic_ranges():
    out = calculate_options(**_base_kwargs(roof_area_sqft=100.0, budget_rs=12000.0))
    by_id = {o["id"]: o for o in out["options"]}

    assert by_id["cool_roof_paint"]["budget_status"] == "fits"
    assert by_id["cool_roof_paint"]["budget_note"] == "handbook gives only an upper cost limit"
    assert by_id["bamboo_thatch_screen"]["budget_note"] == "handbook gives only an upper cost limit"

    # xps_sheets and broken_china_mosaic now use 150-200/sqft
    assert by_id["xps_sheets"]["total_cost_min"] == 15000.0
    assert by_id["xps_sheets"]["total_cost_max"] == 20000.0
    assert by_id["xps_sheets"]["budget_status"] == "over_budget"
    assert by_id["broken_china_mosaic"]["total_cost_min"] == 15000.0
    assert by_id["broken_china_mosaic"]["total_cost_max"] == 20000.0
    assert by_id["broken_china_mosaic"]["budget_status"] == "over_budget"


def test_roof_type_safety_for_tin_and_thatch():
    tin_out = calculate_options(**_base_kwargs(roof_type="tin", budget_rs=100000.0))
    thatch_out = calculate_options(**_base_kwargs(roof_type="thatch", budget_rs=100000.0))

    for out in (tin_out, thatch_out):
        for opt in out["options"]:
            if opt["needs_structural_check"]:
                assert opt["budget_status"] == "not_recommended_without_structural_check"
                assert opt["status"] == "not_recommended_without_structural_check"
                assert opt["structural_reason"] == "heavy, structural evaluation necessary"
            else:
                assert opt["budget_status"] in {"fits", "may fit", "over_budget"}
                assert opt["compatibility_note"] == "roof type compatibility not verified"

    assert any("fire risk" in n.lower() for n in thatch_out["safety_notes"])


def test_payback_upper_bound_and_break_even_cases_a_b_d():
    # Case A: RCC flat, 500 sqft, budget 30000, bill 3000, rate 8, dark=True, ac
    case_a = calculate_options(
        roof_area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
        insulated="no",
        cooling="ac",
        roof_type="RCC flat",
    )
    paint_a = next(o for o in case_a["options"] if o["id"] == "cool_roof_paint")
    assert paint_a["lifespan_min_years"] == 3.0
    assert paint_a["lifespan_max_years"] == 5.0
    assert paint_a["payback_upper_bound_years"] == pytest.approx(6.7, abs=0.1)
    assert "at most 6.7 years" in paint_a["payback_upper_bound_label"]
    assert paint_a["payback_upper_bound_note"] == "handbook gives only an upper cost limit; the real quote may be lower"
    assert paint_a["break_even_cost_per_sqft_min"] == pytest.approx(44.6, abs=0.1)
    assert paint_a["break_even_cost_per_sqft_max"] == pytest.approx(81.8, abs=0.1)
    assert "estimate" in paint_a["break_even_label"].lower()
    assert "44.6" in paint_a["break_even_note_hi"]
    assert "annual_saving_pct_of_annual_bill" not in paint_a

    # Case B: tin, 300 sqft, budget 8000, bill 1500, rate 7, dark=False, cooler -> no rupee saving/payback
    case_b = calculate_options(
        roof_area_sqft=300.0,
        budget_rs=8000.0,
        monthly_bill_rs=1500.0,
        tariff_rs_per_kwh=7.0,
        roof_is_dark=False,
        insulated="unknown",
        cooling="cooler",
        roof_type="tin",
    )
    paint_b = next(o for o in case_b["options"] if o["id"] == "cool_roof_paint")
    assert paint_b["annual_saving_rs"] == FAN_COOLER_NO_SAVING
    assert paint_b["payback_years"] == FAN_COOLER_NO_SAVING
    assert paint_b["payback_upper_bound_years"] is None
    assert paint_b["break_even_cost_per_sqft_min"] is None

    # Case D: tin, 300 sqft, budget 100000, bill 2000, rate 8, dark=False, ac
    case_d = calculate_options(
        roof_area_sqft=300.0,
        budget_rs=100000.0,
        monthly_bill_rs=2000.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=False,
        insulated="no",
        cooling="ac",
        roof_type="tin",
    )
    paint_d = next(o for o in case_d["options"] if o["id"] == "cool_roof_paint")
    assert paint_d["break_even_cost_per_sqft_min"] == pytest.approx(29.0, abs=0.1)
    assert paint_d["break_even_cost_per_sqft_max"] == pytest.approx(52.0, abs=0.1)


def test_golden_calculator_cases_a_b_c2_d():
    heavy_expected = {
        "heat_insulation_tiles",
        "hollow_tiles",
        "inverted_earthen_pots",
        "mud_phuska",
        "lime_concrete",
        "broken_china_mosaic",
        "thermocrete",
        "cellulose_fibre",
    }

    def _status_map(out: dict) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for o in out["options"]:
            grouped.setdefault(o["budget_status"], []).append(o["id"])
        return grouped

    def _assert_null_options_have_no_numbers(out: dict) -> None:
        for opt in out["options"]:
            if opt["id"] == "cool_roof_paint":
                continue
            assert opt["annual_saving_rs"] == NO_SAVING_DATA
            assert opt["annual_saving_rs_min"] is None
            assert opt["annual_saving_rs_max"] is None
            assert opt["annual_saving_kwh_min"] is None
            assert opt["annual_saving_kwh_max"] is None
            assert opt["payback_years"] == NO_SAVING_DATA
            assert opt["payback_upper_bound_years"] is None
            assert opt["break_even_cost_per_sqft_min"] is None
            assert opt["break_even_cost_per_sqft_max"] is None
            assert opt["is_estimate"] is False

    # Case A
    out_a = calculate_options(
        roof_area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
        insulated="no",
        cooling="ac",
        roof_type="RCC flat",
    )
    st_a = _status_map(out_a)
    assert st_a.get("fits", []) == []
    assert st_a["may fit"] == ["bamboo_thatch_screen", "cool_roof_paint"]
    assert len(st_a["over_budget"]) == 14
    paint_a = next(o for o in out_a["options"] if o["id"] == "cool_roof_paint")
    assert paint_a["annual_saving_rs_min"] == 7432.24
    assert paint_a["annual_saving_rs_max"] == 8175.44
    assert paint_a["break_even_cost_per_sqft_min"] == 44.6
    assert paint_a["break_even_cost_per_sqft_max"] == 81.8
    _assert_null_options_have_no_numbers(out_a)

    # Case B
    out_b = calculate_options(
        roof_area_sqft=300.0,
        budget_rs=8000.0,
        monthly_bill_rs=1500.0,
        tariff_rs_per_kwh=7.0,
        roof_is_dark=False,
        insulated="unknown",
        cooling="cooler",
        roof_type="tin",
    )
    st_b = _status_map(out_b)
    assert st_b.get("fits", []) == []
    assert st_b["may fit"] == ["bamboo_thatch_screen", "cool_roof_paint"]
    assert set(st_b["not_recommended_without_structural_check"]) == heavy_expected
    paint_b = next(o for o in out_b["options"] if o["id"] == "cool_roof_paint")
    assert paint_b["annual_saving_rs"] == FAN_COOLER_NO_SAVING
    assert paint_b["annual_saving_rs_min"] is None
    assert paint_b["payback_years"] == FAN_COOLER_NO_SAVING
    assert paint_b["is_estimate"] is False
    _assert_null_options_have_no_numbers(out_b)

    # Case C2
    out_c2 = calculate_options(
        roof_area_sqft=200.0,
        budget_rs=20000.0,
        monthly_bill_rs=1000.0,
        tariff_rs_per_kwh=6.0,
        roof_is_dark=False,
        insulated="no",
        cooling="fan",
        roof_type="thatch",
    )
    st_c2 = _status_map(out_c2)
    assert st_c2["fits"] == ["bamboo_thatch_screen", "cool_roof_paint"]
    assert st_c2["may fit"] == ["roof_mist_cooling"]
    assert len(st_c2["over_budget"]) == 5
    assert set(st_c2["not_recommended_without_structural_check"]) == heavy_expected
    paint_c2 = next(o for o in out_c2["options"] if o["id"] == "cool_roof_paint")
    assert paint_c2["annual_saving_rs"] == FAN_COOLER_NO_SAVING
    assert paint_c2["annual_saving_rs_min"] is None
    assert paint_c2["payback_years"] == FAN_COOLER_NO_SAVING
    assert paint_c2["is_estimate"] is False
    _assert_null_options_have_no_numbers(out_c2)

    # Case D
    out_d = calculate_options(
        roof_area_sqft=300.0,
        budget_rs=100000.0,
        monthly_bill_rs=2000.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=False,
        insulated="no",
        cooling="ac",
        roof_type="tin",
    )
    st_d = _status_map(out_d)
    assert st_d["fits"] == [
        "bamboo_thatch_screen",
        "green_net_shading",
        "roof_mist_cooling",
        "cool_roof_paint",
        "gravel_roof",
        "xps_sheets",
    ]
    assert st_d["may fit"] == ["modified_bitumen_membrane", "thermoplastic_membrane"]
    assert set(st_d["not_recommended_without_structural_check"]) == heavy_expected
    paint_d = next(o for o in out_d["options"] if o["id"] == "cool_roof_paint")
    assert paint_d["annual_saving_rs_min"] == 2904.0
    assert paint_d["annual_saving_rs_max"] == 3120.0
    assert paint_d["break_even_cost_per_sqft_min"] == 29.0
    assert paint_d["break_even_cost_per_sqft_max"] == 52.0
    _assert_null_options_have_no_numbers(out_d)


def test_bill_sanity_warning():
    # 500 sqft, dark, AC, rate=8 -> max saving 8175.44; monthly_bill=500 -> annual=6000 < 8175.44 -> warn
    bad = calculate_options(
        roof_area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=500.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
        insulated="no",
        cooling="ac",
        roof_type="RCC flat",
    )
    assert bad["bill_sanity_warning"] == BILL_SANITY_WARNING_HI

    # monthly_bill=1000 -> annual=12000 >= 8175.44 -> no warning
    ok = calculate_options(
        roof_area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=1000.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
        insulated="no",
        cooling="ac",
        roof_type="RCC flat",
    )
    assert ok["bill_sanity_warning"] is None

    # fan with monthly_bill=0 -> no saving estimated -> no warning
    fan = calculate_options(
        roof_area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=0.0,
        tariff_rs_per_kwh=8.0,
        roof_is_dark=True,
        insulated="no",
        cooling="fan",
        roof_type="RCC flat",
    )
    assert fan["bill_sanity_warning"] is None
