"""Pure-Python deterministic cost, budget, safety, and saving-estimate calculator.

Reads all material numbers exclusively from config/materials.yaml.
Never invents or scales saving numbers for missing data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


BASE_DIR = Path(__file__).resolve().parent.parent
MATERIALS_PATH = BASE_DIR / "config" / "materials.yaml"
SQFT_PER_M2 = 10.7639
NO_SAVING_DATA = "saving data not available"
FAN_COOLER_NO_SAVING = "saving not estimated for fan/cooler homes (study data is from AC buildings)"
COMPATIBILITY_NOTE = "roof type compatibility not verified"
BILL_SANITY_WARNING_HI = "आपके दिए आंकड़े मेल नहीं खा रहे, कृपया बिल और रेट दोबारा जांचें"
UPPER_COST_LIMIT_NOTE = "handbook gives only an upper cost limit"
PAYBACK_UPPER_LIMIT_NOTE = "handbook gives only an upper cost limit; the real quote may be lower"
HEAVY_ROOF_STATUS = "not_recommended_without_structural_check"
HEAVY_ROOF_REASON = "heavy, structural evaluation necessary"


def load_materials(materials_path: Path = MATERIALS_PATH) -> dict[str, Any]:
    with materials_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _format_rs(value: float) -> str:
    if float(value).is_integer():
        return f"Rs {int(value)}"
    return f"Rs {value:.2f}"


def _format_cost_display(cost_min: float | None, cost_max: float | None) -> str:
    if cost_min is not None and cost_max is not None:
        return f"{_format_rs(cost_min)} - {_format_rs(cost_max)}"
    if cost_min is None and cost_max is not None:
        return f"up to {_format_rs(cost_max)}"
    if cost_min is not None and cost_max is None:
        return f"from {_format_rs(cost_min)}"
    return "cost data not available"


def _compute_budget_status(
    cost_min: float | None,
    cost_max: float | None,
    budget_rs: float,
) -> str:
    """Classify option affordability strictly without assuming unknown bounds."""
    if cost_max is not None and cost_max <= budget_rs:
        return "fits"
    if cost_min is not None and cost_max is not None:
        if cost_min <= budget_rs < cost_max:
            return "may fit"
        return "over_budget"
    if cost_min is None and cost_max is not None:
        return "may fit" if budget_rs > 0 else "over_budget"
    if cost_min is not None and cost_max is None:
        return "may fit" if budget_rs >= cost_min else "over_budget"
    return "may fit"


def _format_lifespan(life_months_min: int | None, life_months_max: int | None) -> str:
    if life_months_min is None or life_months_max is None:
        return "lifespan data not available"
    if life_months_max < 12:
        return f"{life_months_min}-{life_months_max} months"
    min_y = life_months_min // 12 if life_months_min % 12 == 0 else round(life_months_min / 12, 1)
    max_y = life_months_max // 12 if life_months_max % 12 == 0 else round(life_months_max / 12, 1)
    return f"{min_y}-{max_y} years"


def _lifespan_years_bounds(
    life_months_min: int | None,
    life_months_max: int | None,
) -> tuple[float | None, float | None]:
    if life_months_min is None or life_months_max is None:
        return None, None
    return round(float(life_months_min) / 12.0, 2), round(float(life_months_max) / 12.0, 2)


def calculate_options(
    *,
    roof_area_sqft: float,
    budget_rs: float,
    monthly_bill_rs: float,
    tariff_rs_per_kwh: float,
    roof_is_dark: bool,
    insulated: str,
    cooling: str,
    roof_type: str,
    materials_path: Path = MATERIALS_PATH,
) -> dict[str, Any]:
    """Evaluate all cool-roof options in materials.yaml for a household.

    All numeric parameters (cost per sqft, lifespan, saving kWh/sqft) are read
    only from materials.yaml. Rupee savings and payback are estimated only when
    cooling == 'ac' and saving data exists.
    """
    if roof_area_sqft <= 0:
        raise ValueError("roof_area_sqft must be positive")
    if budget_rs < 0:
        raise ValueError("budget_rs cannot be negative")
    if monthly_bill_rs < 0:
        raise ValueError("monthly_bill_rs cannot be negative")
    if tariff_rs_per_kwh <= 0:
        raise ValueError("tariff_rs_per_kwh must be positive")

    insulated_norm = insulated.strip().lower()
    cooling_norm = cooling.strip().lower()
    roof_type_norm = roof_type.strip().lower()
    if insulated_norm not in {"yes", "no", "unknown"}:
        raise ValueError("insulated must be one of: yes, no, unknown")
    if cooling_norm not in {"fan", "cooler", "ac"}:
        raise ValueError("cooling must be one of: fan, cooler, ac")

    data = load_materials(materials_path)
    source_docs = data.get("source_docs", {})
    results: list[dict[str, Any]] = []

    for opt in data.get("options", []):
        c_min_sqft = opt.get("cost_per_sqft_min")
        c_max_sqft = opt.get("cost_per_sqft_max")

        total_cost_min = (
            round(roof_area_sqft * float(c_min_sqft), 2) if c_min_sqft is not None else None
        )
        total_cost_max = (
            round(roof_area_sqft * float(c_max_sqft), 2) if c_max_sqft is not None else None
        )
        cost_display = _format_cost_display(total_cost_min, total_cost_max)
        budget_status = _compute_budget_status(total_cost_min, total_cost_max, budget_rs)
        budget_note = UPPER_COST_LIMIT_NOTE if c_min_sqft is None else None

        needs_structural_check = bool(opt.get("weight_warning", False))
        structural_reason: str | None = None
        if roof_type_norm in {"tin", "thatch"} and needs_structural_check:
            budget_status = HEAVY_ROOF_STATUS
            structural_reason = HEAVY_ROOF_REASON

        season_limit = opt.get("season_limit")
        cons = list(opt.get("cons", []))
        safety_notes: list[str] = []
        if needs_structural_check:
            safety_notes.append("Needs structural check before installation")
        if season_limit:
            safety_notes.append(season_limit)
        safety_notes.extend(cons)

        life_min_m = opt.get("life_months_min")
        life_max_m = opt.get("life_months_max")
        life_min_y, life_max_y = _lifespan_years_bounds(life_min_m, life_max_m)
        lifespan_str = _format_lifespan(life_min_m, life_max_m)

        has_norm_saving = (
            opt.get("saving_kwh_per_sqft_year_min") is not None
            and opt.get("saving_kwh_per_sqft_year_max") is not None
        )
        has_dark_saving = (
            opt.get("saving_dark_roof_kwh_per_m2_year_min") is not None
            and opt.get("saving_dark_roof_kwh_per_m2_year_max") is not None
        )

        # Initialize saving/payback/break-even fields
        saving_basis: str | None = None
        annual_kwh_min: float | None = None
        annual_kwh_max: float | None = None
        annual_saving_rs_min: float | None = None
        annual_saving_rs_max: float | None = None
        payback_upper: float | None = None
        payback_upper_label: str | None = None
        payback_upper_note: str | None = None
        break_even_min: float | None = None
        break_even_max: float | None = None
        break_even_label: str | None = None
        break_even_note_hi: str | None = None

        if has_norm_saving and cooling_norm in {"fan", "cooler"}:
            # Never estimate rupee savings or payback for fan/cooler homes
            annual_saving_rs: str | dict[str, Any] = FAN_COOLER_NO_SAVING
            payback_years: dict[str, Any] | str = FAN_COOLER_NO_SAVING
            is_estimate = False
            caveats = list(opt.get("saving_caveats", []))
            caveats.append("study was on AC buildings; saving is likely lower, not quantified")
            if insulated_norm == "yes":
                caveats.append("saving is likely lower on an insulated roof, not quantified")
            saving_source = opt.get("saving_source")
        elif has_norm_saving:
            if roof_is_dark and has_dark_saving:
                kwh_sqft_min = float(opt["saving_dark_roof_kwh_per_m2_year_min"]) / SQFT_PER_M2
                kwh_sqft_max = float(opt["saving_dark_roof_kwh_per_m2_year_max"]) / SQFT_PER_M2
                saving_basis = "dark_roof_to_white"
            else:
                kwh_sqft_min = float(opt["saving_kwh_per_sqft_year_min"])
                kwh_sqft_max = float(opt["saving_kwh_per_sqft_year_max"])
                saving_basis = "concrete_to_white"

            annual_kwh_min = round(kwh_sqft_min * roof_area_sqft, 2)
            annual_kwh_max = round(kwh_sqft_max * roof_area_sqft, 2)
            annual_saving_rs_min = round(annual_kwh_min * tariff_rs_per_kwh, 2)
            annual_saving_rs_max = round(annual_kwh_max * tariff_rs_per_kwh, 2)
            annual_saving_rs = {
                "min": annual_saving_rs_min,
                "max": annual_saving_rs_max,
                "display": f"{_format_rs(annual_saving_rs_min)} - {_format_rs(annual_saving_rs_max)} / year (estimate)",
            }
            is_estimate = True

            if (
                total_cost_min is not None
                and total_cost_max is not None
                and annual_saving_rs_min > 0
                and annual_saving_rs_max > 0
            ):
                payback_min = round(total_cost_min / annual_saving_rs_max, 2)
                payback_max = round(total_cost_max / annual_saving_rs_min, 2)
                payback_years = {
                    "min": payback_min,
                    "max": payback_max,
                    "display": f"{payback_min}-{payback_max} years (estimate)",
                    "is_estimate": True,
                }
            else:
                payback_years = (
                    NO_SAVING_DATA
                    if total_cost_min is None and total_cost_max is None
                    else "payback range unavailable (cost lower bound unknown)"
                )

            if total_cost_max is not None and annual_saving_rs_min > 0:
                payback_upper = round(total_cost_max / annual_saving_rs_min, 1)
                payback_upper_label = (
                    f"at most {payback_upper} years, using the handbook's upper cost limit (estimate)"
                )
                payback_upper_note = PAYBACK_UPPER_LIMIT_NOTE

            if life_min_y is not None and life_max_y is not None:
                break_even_min = round((annual_saving_rs_min * life_min_y) / roof_area_sqft, 1)
                break_even_max = round((annual_saving_rs_max * life_max_y) / roof_area_sqft, 1)
                break_even_label = f"Rs {break_even_min} - Rs {break_even_max} / sqft (estimate)"
                break_even_note_hi = (
                    f"अगर कारीगर का रेट ₹{break_even_min} प्रति वर्ग फुट से कम है तो इसके अपनी उम्र में "
                    f"पैसा वसूल होने की संभावना है; ₹{break_even_max} से ज्यादा हो तो कम है (अनुमान)"
                )

            caveats = list(opt.get("saving_caveats", []))
            if insulated_norm == "yes":
                caveats.append("saving is likely lower on an insulated roof, not quantified")
            saving_source = opt.get("saving_source")
        else:
            annual_saving_rs = NO_SAVING_DATA
            payback_years = NO_SAVING_DATA
            is_estimate = False
            caveats = []
            if cooling_norm in {"fan", "cooler"}:
                caveats.append("study was on AC buildings; saving is likely lower, not quantified")
            if insulated_norm == "yes":
                caveats.append("saving is likely lower on an insulated roof, not quantified")
            saving_source = opt.get("saving_source")

        results.append(
            {
                "id": opt.get("id"),
                "name_en": opt.get("name_en"),
                "name_hi": opt.get("name_hi"),
                "cost_raw": opt.get("cost_raw"),
                "total_cost_min": total_cost_min,
                "total_cost_max": total_cost_max,
                "cost_display": cost_display,
                "budget_status": budget_status,
                "status": budget_status,
                "budget_note": budget_note,
                "lifespan": lifespan_str,
                "lifespan_min_years": life_min_y,
                "lifespan_max_years": life_max_y,
                "effectiveness_label": opt.get("effectiveness_label"),
                "skill": opt.get("skill"),
                "needs_structural_check": needs_structural_check,
                "structural_reason": structural_reason,
                "season_limit": season_limit,
                "pros": list(opt.get("pros", [])),
                "cons": cons,
                "safety_notes": safety_notes,
                "compatibility_note": structural_reason or COMPATIBILITY_NOTE,
                "saving_basis": saving_basis,
                "annual_saving_kwh_min": annual_kwh_min,
                "annual_saving_kwh_max": annual_kwh_max,
                "annual_saving_rs_min": annual_saving_rs_min,
                "annual_saving_rs_max": annual_saving_rs_max,
                "annual_saving_rs": annual_saving_rs,
                "payback_years": payback_years,
                "payback_upper_bound_years": payback_upper,
                "payback_upper_bound_label": payback_upper_label,
                "payback_upper_bound_note": payback_upper_note,
                "break_even_cost_per_sqft_min": break_even_min,
                "break_even_cost_per_sqft_max": break_even_max,
                "break_even_label": break_even_label,
                "break_even_note_hi": break_even_note_hi,
                "saving_caveats": caveats,
                "saving_source": saving_source,
                "is_estimate": is_estimate,
                "source": opt.get("source"),
            }
        )

    global_safety_notes = _build_global_safety_notes(results, roof_type)
    annual_bill_rs = monthly_bill_rs * 12.0
    bill_sanity_warning = (
        BILL_SANITY_WARNING_HI
        if any(
            opt.get("annual_saving_rs_max") is not None
            and opt["annual_saving_rs_max"] > annual_bill_rs
            for opt in results
        )
        else None
    )

    return {
        "inputs": {
            "roof_area_sqft": roof_area_sqft,
            "budget_rs": budget_rs,
            "monthly_bill_rs": monthly_bill_rs,
            "tariff_rs_per_kwh": tariff_rs_per_kwh,
            "roof_is_dark": roof_is_dark,
            "insulated": insulated_norm,
            "cooling": cooling_norm,
            "roof_type": roof_type,
        },
        "compatibility_note": COMPATIBILITY_NOTE,
        "bill_sanity_warning": bill_sanity_warning,
        "safety_notes": global_safety_notes,
        "source_docs": source_docs,
        "options": results,
    }


def _build_global_safety_notes(options: list[dict[str, Any]], roof_type: str) -> list[str]:
    """Collect mandatory safety notes directly from option metadata (independent of LLM)."""
    notes: list[str] = []
    if (
        "thatch" in roof_type.lower()
        or any("fire risk" in c.lower() for opt in options for c in opt.get("cons", []))
    ):
        notes.append(
            "आग का खतरा (Fire risk): फूस/बांस की छत में आग लगने का खतरा रहता है — सावधानी बरतें। (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 7)"
        )
    if any(opt.get("needs_structural_check") for opt in options):
        notes.append(
            "मजबूती की जांच (Structural check): भारी विकल्प (टाइल्स, मड फुस्का, उल्टे घड़े, चूना कंक्रीट, चाइना मोज़ेक आदि) लगाने से पहले इंजीनियर से छत की भार-क्षमता की जांच अवश्य कराएं। (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 14-22)"
        )
    if any(opt.get("season_limit") for opt in options):
        notes.append(
            "मौसम की सीमा (Season limit): वॉटर-बेस्ड कूल रूफ पेंट बारिश और सर्दी के मौसम में नहीं लगाया जा सकता। (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)"
        )
    notes.append(
        "विशेषज्ञ की देखरेख (Professional supervision): छत पर कोई भी कूलिंग कार्य विशेषज्ञ की देखरेख और सुरक्षा नियमों के साथ ही करवाएं। (स्रोत: Cool-Roof-Handbook.pdf, Introduction)"
    )
    return notes
