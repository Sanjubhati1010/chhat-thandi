"""Cool roof advisor page (refactored onto ui/components and shared RoofProfile)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import streamlit as st

from calc.savings import FAN_COOLER_NO_SAVING, HEAVY_ROOF_STATUS, calculate_options
from llm.client import describe_roof_photo, explain_recommendations
from rag.retrieve import (
    ALIAS_UNVERIFIED_NOTE_HI,
    NO_INFO_HI,
    _get_collection,
    _get_embed_model,
    fetch_options_by_ids,
    has_energy_saving_word,
    load_settings,
    retrieve,
)
from ui.components import (
    badge,
    card,
    empty_state,
    error_state,
    metric_tile,
    section_header,
    source_chip,
    warning_callout,
)
from ui.state import (
    ADVISOR_LAST_RUN_KEY,
    LANG_SESSION_KEY,
    RoofProfile,
    get_roof_profile,
    set_roof_profile,
)
from ui.strings import get_strings


_AI_UNAVAILABLE_PREFIX = "AI की व्याख्या अभी उपलब्ध नहीं है"
_RETRY_COOLDOWN_SECONDS = 10.0


class _UncachedLLMUnavailable(Exception):
    """Raised inside st.cache_data so transient LLM failures are never cached."""

    def __init__(self, fallback_text: str) -> None:
        super().__init__("LLM unavailable")
        self.fallback_text = fallback_text


@st.cache_resource
def init_rag_resources() -> bool:
    """Warm and cache the local embedding model and ChromaDB collection once."""
    settings = load_settings()
    _get_embed_model(settings["embeddings"]["model_name"])
    chroma_dir = str(Path(__file__).resolve().parent.parent / settings["chroma"]["persist_directory"])
    _get_collection(chroma_dir, settings["chroma"]["collection_name"])
    return True


@st.cache_data(show_spinner=False)
def _cached_explain(
    user_inputs_json: str,
    calc_results_json: str,
    retrieved_chunks_json: str,
    no_relevant_result: bool,
) -> str:
    explanation = explain_recommendations(
        user_inputs=json.loads(user_inputs_json),
        calc_results=json.loads(calc_results_json),
        retrieved_chunks=json.loads(retrieved_chunks_json),
        no_relevant_result=no_relevant_result,
    )
    if explanation.startswith(_AI_UNAVAILABLE_PREFIX):
        raise _UncachedLLMUnavailable(explanation)
    return explanation


def _format_inr(amount: float) -> str:
    """Format rupees with Indian digit grouping (e.g. ₹50,000 or ₹1,50,000)."""
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        int_str = str(int(rounded))
        dec_str = ""
    else:
        int_part, dec_str = f"{rounded:.2f}".split(".")
        int_str = int_part
        dec_str = "." + dec_str

    if len(int_str) <= 3:
        grouped = int_str
    else:
        last3 = int_str[-3:]
        rest = int_str[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = ",".join(reversed(groups)) + "," + last3
    return f"₹{grouped}{dec_str}"


def _format_cost(opt: dict[str, Any], s: dict[str, Any]) -> str:
    c_min = opt.get("total_cost_min")
    c_max = opt.get("total_cost_max")
    if c_min is not None and c_max is not None:
        return f"{_format_inr(c_min)} - {_format_inr(c_max)}"
    if c_min is None and c_max is not None:
        return f"{s['cost_up_to']} {_format_inr(c_max)}"
    if c_min is not None and c_max is None:
        return f"{s['cost_from']} {_format_inr(c_min)}"
    return s["cost_unavailable"]


def _format_lifespan(lifespan: str, s: dict[str, Any]) -> str:
    return lifespan.replace("years", s["years"]).replace("months", s["months"])


def _localize_safety_notes(raw_notes: list[str], s: dict[str, Any]) -> list[str]:
    translations = s["safety_notes_translations"]
    localized: list[str] = []
    for raw in raw_notes:
        matched = None
        for prefix, text in translations.items():
            if raw.startswith(prefix):
                matched = text
                break
        localized.append(matched or raw)
    return localized


def _run_explanation(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    merged_chunks: list[dict[str, Any]],
    no_relevant_result: bool,
) -> tuple[str, bool]:
    """Return (explanation_text, failed). Failures are never cached in st.cache_data."""
    if no_relevant_result:
        return NO_INFO_HI, False
    inputs_json = json.dumps(user_inputs, sort_keys=True)
    calc_json = json.dumps(calc_results, sort_keys=True, ensure_ascii=False)
    chunks_json = json.dumps(merged_chunks, sort_keys=True, ensure_ascii=False)
    try:
        return _cached_explain(inputs_json, calc_json, chunks_json, no_relevant_result), False
    except _UncachedLLMUnavailable as exc:
        st.session_state["last_ai_failure_ts"] = time.monotonic()
        return exc.fallback_text, True


def _render_option_card(opt: dict[str, Any], s: dict[str, Any], lang: str) -> None:
    status = opt["budget_status"]
    badge_map = {
        "fits": (s["badge_fits"], ":material/check_circle:", "green"),
        "may fit": (s["badge_may_fit"], ":material/help:", "orange"),
        "over_budget": (s["badge_over"], ":material/cancel:", "red"),
        HEAVY_ROOF_STATUS: (s["badge_heavy"], ":material/engineering:", "orange"),
    }
    badge_label, badge_icon, badge_color = badge_map.get(
        status, (status, ":material/info:", "gray")
    )

    opt_name = opt["name_en"] if lang == "en" else opt["name_hi"]
    rating_raw = str(opt.get("effectiveness_label") or "-")
    rating_text = s["ratings"].get(rating_raw, rating_raw)
    cost_text = _format_cost(opt, s)
    lifespan_text = _format_lifespan(str(opt.get("lifespan") or "-"), s)
    src = opt.get("source") or {}
    printed_page = src.get("printed_page", "-")

    with card():
        st.markdown(f"### {opt_name}")
        badge(badge_label, icon=badge_icon, color=badge_color)

        st.markdown(
            f"- **{s['cost_label']}:** {cost_text}\n"
            f"- **{s['lifespan_label']}:** {lifespan_text}\n"
            f"- **{s['rating_label']}:** {rating_text}"
        )
        if opt.get("budget_note"):
            st.caption(s["upper_cost_note"])

        saving = opt.get("annual_saving_rs")
        if isinstance(saving, dict):
            saving_range = f"{_format_inr(saving['min'])} - {_format_inr(saving['max'])}"
            metric_tile(
                s["saving_heading"],
                f"{saving_range} / {s['per_year']}",
                highlight=True,
                badge_text=s["estimate_word"],
            )

            upper_yr = opt.get("payback_upper_bound_years")
            if upper_yr is not None:
                st.markdown(
                    s["payback_upper_plain"].format(
                        years=upper_yr,
                        estimate=s["estimate_word"],
                    )
                )

            be_min = opt.get("break_even_cost_per_sqft_min")
            be_max = opt.get("break_even_cost_per_sqft_max")
            if be_min is not None and be_max is not None:
                st.markdown(
                    s["breakeven_plain"].format(
                        low=_format_inr(be_min),
                        high=_format_inr(be_max),
                        estimate=s["estimate_word"],
                    )
                )
        elif saving == FAN_COOLER_NO_SAVING:
            st.caption(s["fan_cooler_saving_quiet"])
        else:
            st.caption(s["no_saving_quiet"])

        source_chip(None, printed_page, source_label=s["source_label"], page_label=s["page_label"])


def _render_results(state: dict[str, Any], s: dict[str, Any], lang: str) -> None:
    photo_info = state.get("photo_info")
    user_inputs = state["user_inputs"]
    calc_results = state["calc_results"]
    merged_chunks = state["merged_chunks"]
    no_relevant_result = state["no_relevant_result"]

    if photo_info is not None:
        with card(key="photo_result_card"):
            section_header(s["photo_box_title"], icon=":material/photo_camera:")
            if photo_info.get("error"):
                st.warning(photo_info["error"], icon=":material/warning:")
            elif photo_info.get("is_roof") is False:
                empty_state(s["photo_not_roof"])
            else:
                cond = ", ".join(photo_info.get("visible_condition", [])) or s["photo_normal"]
                uncertain = ", ".join(photo_info.get("uncertain", [])) or "-"
                st.markdown(
                    f"- **{s['photo_type']}:** {photo_info.get('roof_type') or s['photo_unknown']}\n"
                    f"- **{s['photo_colour']}:** {photo_info.get('visible_colour') or s['photo_unknown']}\n"
                    f"- **{s['photo_condition']}:** {cond}\n"
                    f"- **{s['photo_uncertain']}:** {uncertain}"
                )

    if calc_results.get("bill_sanity_warning"):
        st.warning(s["bill_sanity_warning"], icon=":material/warning:")

    safety_lines = _localize_safety_notes(calc_results.get("safety_notes", []), s)
    safety_lines.append(s["supervision_line"])
    warning_callout(s["safety_title"], safety_lines, key="safety_box")

    with card(key="ai_section"):
        section_header(s["ai_section_title"], icon=":material/psychology:")
        if state.get("alias_unverified_note"):
            empty_state(s["alias_unverified_note"])

        if no_relevant_result:
            if state.get("question_llm_unavailable"):
                st.warning(s["llm_unavail_msg"], icon=":material/schedule:")
            else:
                empty_state(s["no_info_msg"])
        elif not state.get("explanation_failed"):
            st.markdown(state.get("explanation_text", ""))
            if lang == "en" and s["ai_hindi_only_note"]:
                st.caption(s["ai_hindi_only_note"])
        else:
            retry_clicked = st.button(
                s["retry_btn"],
                key="retry_explain_btn",
                icon=":material/refresh:",
            )
            cooldown_msg: str | None = None
            still_failed_msg: str | None = None

            if retry_clicked:
                now = time.monotonic()
                elapsed = now - float(st.session_state.get("last_ai_failure_ts", 0.0))
                if elapsed < _RETRY_COOLDOWN_SECONDS:
                    wait_sec = int(_RETRY_COOLDOWN_SECONDS - elapsed) + 1
                    cooldown_msg = s["retry_cooldown"].format(sec=wait_sec)
                else:
                    new_text, still_failed = _run_explanation(
                        user_inputs, calc_results, merged_chunks, no_relevant_result
                    )
                    state["explanation_text"] = new_text
                    state["explanation_failed"] = still_failed
                    if not still_failed:
                        st.rerun()
                    still_failed_msg = s["retry_still_failed"]

            st.warning(s["ai_unavail_banner"], icon=":material/cloud_off:")
            if cooldown_msg:
                empty_state(cooldown_msg, icon=":material/schedule:")
            if still_failed_msg:
                st.warning(still_failed_msg, icon=":material/warning:")
            st.markdown(state.get("explanation_text", ""))
            if lang == "en" and s["ai_hindi_only_note"]:
                st.caption(s["ai_hindi_only_note"])

    all_opts = calc_results["options"]
    fits_opts = [o for o in all_opts if o["budget_status"] == "fits"]
    may_fit_opts = [o for o in all_opts if o["budget_status"] == "may fit"]
    over_opts = [o for o in all_opts if o["budget_status"] == "over_budget"]
    heavy_opts = [o for o in all_opts if o["budget_status"] == HEAVY_ROOF_STATUS]

    st.markdown(
        f"**{s['summary_template'].format(total=len(all_opts), fits=len(fits_opts), may_fit=len(may_fit_opts), over=len(over_opts), heavy=len(heavy_opts))}**"
    )
    st.caption(s["scope_note"])

    if fits_opts:
        section_header(s["group_fits"], icon=":material/check_circle:")
        for opt in fits_opts:
            _render_option_card(opt, s, lang)

    if may_fit_opts:
        section_header(s["group_may_fit"], icon=":material/help:")
        for opt in may_fit_opts:
            _render_option_card(opt, s, lang)

    if over_opts:
        with st.expander(
            s["group_over"].format(count=len(over_opts)),
            icon=":material/payments:",
            expanded=False,
        ):
            for opt in over_opts:
                _render_option_card(opt, s, lang)

    if heavy_opts:
        with st.expander(
            s["group_heavy"].format(count=len(heavy_opts)),
            icon=":material/engineering:",
            expanded=False,
        ):
            st.warning(s["heavy_reason"], icon=":material/warning:")
            for opt in heavy_opts:
                _render_option_card(opt, s, lang)

    with st.expander(s["sources_expander"], icon=":material/menu_book:", expanded=False):
        st.markdown(s["sources_body"])
        source_items = []
        seen_sources = set()
        for ch in merged_chunks:
            key = (ch.get("source_file"), str(ch.get("printed_page")))
            if key not in seen_sources:
                seen_sources.add(key)
                source_items.append(
                    f"- **{ch.get('source_file')}**, {s['page_label']} `{ch.get('printed_page')}`"
                )
        if source_items:
            st.markdown(f"**{s['sources_pages_heading']}**\n" + "\n".join(source_items))

        paint_opt = next((o for o in all_opts if o.get("id") == "cool_roof_paint"), None)
        if paint_opt and paint_opt.get("saving_caveats"):
            st.markdown(f"**{s['caveats_heading']}**")
            st.markdown("\n".join(f"- {c}" for c in s["caveats_list"]))


def render_advisor_page() -> None:
    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    init_rag_resources()
    saved = get_roof_profile()

    # Card 1: Roof details
    with card(key="card_roof"):
        section_header(s["card1_title"], icon=":material/roofing:")
        roof_type = st.segmented_control(
            s["roof_type_label"],
            options=["RCC flat", "sloping", "tin", "thatch"],
            default=saved.roof_type if (saved and saved.roof_type) else "RCC flat",
            format_func=lambda k: s["roof_types"][k],
            wrap=True,
            key="roof_type_input",
        )
        roof_area_sqft = st.number_input(
            s["area_label"],
            min_value=10.0,
            value=saved.area_sqft if saved else None,
            step=10.0,
            placeholder=s["area_placeholder"],
            key="area_input",
        )
        roof_is_dark_val = st.segmented_control(
            s["dark_label"],
            options=["no", "yes"],
            default=("yes" if saved.dark else "no") if saved else "no",
            format_func=lambda k: s[k],
            wrap=True,
            key="dark_input",
        )
        insulated = st.segmented_control(
            s["insulated_label"],
            options=["no", "yes", "unknown"],
            default=saved.insulated if saved else "no",
            format_func=lambda k: s[k],
            wrap=True,
            key="insulated_input",
        )
        cooling = st.segmented_control(
            s["cooling_label"],
            options=["fan", "cooler", "ac"],
            default=saved.cooling if saved else "fan",
            format_func=lambda k: s["cooling_options"][k],
            wrap=True,
            key="cooling_input",
        )

    # Card 2: Electricity & budget
    with card(key="card_electricity"):
        section_header(s["card2_title"], icon=":material/bolt:")
        budget_rs = st.number_input(
            s["budget_label"],
            min_value=0.0,
            value=saved.budget_rs if saved else None,
            step=500.0,
            placeholder=s["budget_placeholder"],
            key="budget_input",
        )
        monthly_bill_rs = st.number_input(
            s["bill_label"],
            min_value=0.0,
            value=saved.monthly_bill_rs if saved else None,
            step=100.0,
            placeholder=s["bill_placeholder"],
            key="bill_input",
        )
        tariff_rs_per_kwh = st.number_input(
            s["tariff_label"],
            min_value=0.1,
            value=saved.tariff if saved else None,
            step=0.5,
            placeholder=s["tariff_placeholder"],
            key="tariff_input",
        )
        st.caption(s["tariff_helper"])

    # Card 3: Optional photo & free-text question
    with card(key="card_optional"):
        section_header(s["card3_title"], icon=":material/photo_camera:")
        uploaded_photo = st.file_uploader(
            s["photo_label"],
            type=["jpg", "jpeg", "png"],
            key="photo_input",
        )
        st.caption(s["photo_notice"])
        free_text_question = st.text_input(
            s["question_label"],
            placeholder=s["question_placeholder"],
            key="question_input",
        )

    missing_fields: list[str] = []
    if roof_type is None:
        missing_fields.append(s["field_names"]["roof_type"])
    if roof_area_sqft is None or roof_area_sqft <= 0:
        missing_fields.append(s["field_names"]["roof_area_sqft"])
    if roof_is_dark_val is None:
        missing_fields.append(s["field_names"]["roof_is_dark"])
    if insulated is None:
        missing_fields.append(s["field_names"]["insulated"])
    if cooling is None:
        missing_fields.append(s["field_names"]["cooling"])
    if budget_rs is None or budget_rs < 0:
        missing_fields.append(s["field_names"]["budget_rs"])
    if monthly_bill_rs is None or monthly_bill_rs < 0:
        missing_fields.append(s["field_names"]["monthly_bill_rs"])
    if tariff_rs_per_kwh is None or tariff_rs_per_kwh <= 0:
        missing_fields.append(s["field_names"]["tariff_rs_per_kwh"])

    if missing_fields:
        empty_state(f"{s['missing_fields_prefix']} {', '.join(missing_fields)}")

    submit_clicked = st.button(
        s["submit_btn"],
        type="primary",
        icon=":material/search:",
        width="stretch",
        disabled=bool(missing_fields),
        key="submit_advice_btn",
    )

    if submit_clicked and not missing_fields:
        try:
            with st.spinner(s["spinner"]):
                photo_info = None
                if uploaded_photo is not None:
                    photo_bytes = uploaded_photo.getvalue()
                    photo_mime = uploaded_photo.type or "image/jpeg"
                    photo_info = describe_roof_photo(photo_bytes, photo_mime)

                profile = RoofProfile(
                    roof_type=str(roof_type),
                    area_sqft=float(roof_area_sqft),
                    budget_rs=float(budget_rs),
                    monthly_bill_rs=float(monthly_bill_rs),
                    tariff=float(tariff_rs_per_kwh),
                    dark=(roof_is_dark_val == "yes"),
                    insulated=str(insulated),
                    cooling=str(cooling),
                )
                set_roof_profile(profile)

                user_inputs = {
                    "roof_area_sqft": profile.area_sqft,
                    "budget_rs": profile.budget_rs,
                    "monthly_bill_rs": profile.monthly_bill_rs,
                    "tariff_rs_per_kwh": profile.tariff,
                    "roof_is_dark": profile.dark,
                    "insulated": profile.insulated,
                    "cooling": profile.cooling,
                    "roof_type": profile.roof_type,
                }
                calc_results = calculate_options(**user_inputs)

                main_options = [
                    o for o in calc_results["options"] if o["budget_status"] != HEAVY_ROOF_STATUS
                ]
                top_calc_opts = [
                    o for o in main_options if o["budget_status"] in {"fits", "may fit"}
                ][:5]
                if not top_calc_opts:
                    top_calc_opts = main_options[:3]
                option_chunks = fetch_options_by_ids([o["id"] for o in top_calc_opts])

                question_clean = free_text_question.strip()
                no_relevant_result = False
                question_llm_unavailable = False
                free_text_fallback_msg = NO_INFO_HI
                alias_unverified_note: str | None = None
                question_chunks: list[dict[str, Any]] = []

                if question_clean:
                    q_out = retrieve(question_clean)
                    if q_out.get("no_relevant_result", True):
                        no_relevant_result = True
                        question_llm_unavailable = bool(q_out.get("llm_unavailable", False))
                        free_text_fallback_msg = q_out.get("fallback_message") or NO_INFO_HI
                    else:
                        if q_out.get("alias_scope_unverified"):
                            alias_unverified_note = (
                                q_out.get("alias_unverified_note") or ALIAS_UNVERIFIED_NOTE_HI
                            )
                        include_lbnl = has_energy_saving_word(question_clean)
                        for ch in q_out.get("results", []):
                            if ch.get("doc_type") == "lbnl_report" and not include_lbnl:
                                continue
                            question_chunks.append(ch)

                merged_chunks: list[dict[str, Any]] = []
                seen_ids: set[str] = set()
                for ch in question_chunks + option_chunks:
                    cid = ch.get("id")
                    if cid and cid not in seen_ids:
                        seen_ids.add(cid)
                        merged_chunks.append(ch)

                if not merged_chunks:
                    no_relevant_result = True

                st.session_state.pop("last_ai_failure_ts", None)
                explanation_text, explanation_failed = _run_explanation(
                    user_inputs, calc_results, merged_chunks, no_relevant_result
                )
                st.session_state[ADVISOR_LAST_RUN_KEY] = {
                    "photo_info": photo_info,
                    "user_inputs": user_inputs,
                    "calc_results": calc_results,
                    "merged_chunks": merged_chunks,
                    "no_relevant_result": no_relevant_result,
                    "question_llm_unavailable": question_llm_unavailable,
                    "free_text_fallback_msg": free_text_fallback_msg,
                    "alias_unverified_note": alias_unverified_note,
                    "explanation_text": explanation_text,
                    "explanation_failed": explanation_failed,
                }
        except Exception:
            error_state(s["unexpected_error"])

    if st.session_state.get(ADVISOR_LAST_RUN_KEY):
        try:
            _render_results(st.session_state[ADVISOR_LAST_RUN_KEY], s, lang)
        except Exception:
            error_state(s["unexpected_error"])

    st.caption(s["footer"])


render_advisor_page()
