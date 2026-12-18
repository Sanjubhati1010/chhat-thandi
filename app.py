"""Chhat Thandi (छत ठंडी) - Hindi-first cool roof advisor Streamlit UI."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from calc.savings import FAN_COOLER_NO_SAVING, HEAVY_ROOF_STATUS, NO_SAVING_DATA, calculate_options
from llm.client import describe_roof_photo, explain_recommendations
from rag.retrieve import (
    ALIAS_UNVERIFIED_NOTE_HI,
    LLM_UNAVAILABLE_HI,
    NO_INFO_HI,
    _get_collection,
    _get_embed_model,
    fetch_options_by_ids,
    has_energy_saving_word,
    load_settings,
    retrieve,
)


st.set_page_config(
    page_title="छत ठंडी (Chhat Thandi)",
    page_icon="🏠",
    layout="wide",
)

_AI_UNAVAILABLE_PREFIX = "AI की व्याख्या अभी उपलब्ध नहीं है"
_RETRY_COOLDOWN_SECONDS = 10.0
_SCOPE_NOTE_HI = (
    "यह टूल जलवायु क्षेत्र और छत के प्रकार के अनुसार विकल्प छांटता नहीं है (जांच बाकी है); "
    "भारी विकल्पों के लिए टिन/फूस की छत पर चेतावनी दी जाती है।"
)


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
    chroma_dir = str(Path(__file__).resolve().parent / settings["chroma"]["persist_directory"])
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


def _format_cost_hi(opt: dict[str, Any]) -> str:
    c_min = opt.get("total_cost_min")
    c_max = opt.get("total_cost_max")
    if c_min is not None and c_max is not None:
        base = f"{_format_inr(c_min)} - {_format_inr(c_max)}"
    elif c_min is None and c_max is not None:
        base = f"अधिकतम {_format_inr(c_max)}"
    elif c_min is not None and c_max is None:
        base = f"कम से कम {_format_inr(c_min)}"
    else:
        base = "खर्च डेटा उपलब्ध नहीं"
    if opt.get("budget_note"):
        return f"{base} (हैंडबुक में केवल ऊपरी खर्च सीमा दी गई है)"
    return base


def _format_lifespan_hi(lifespan: str) -> str:
    return lifespan.replace("years", "साल").replace("months", "महीने")


def _format_budget_status_hi(status: str) -> str:
    mapping = {
        "fits": "बजट में",
        "may fit": "बजट में आ सकता है",
        "over_budget": "बजट से अधिक",
        HEAVY_ROOF_STATUS: "संरचना जांच बिना अनुशंसित नहीं",
    }
    return mapping.get(status, status)


def _format_saving_cell_hi(opt: dict[str, Any]) -> str:
    saving = opt.get("annual_saving_rs")
    if isinstance(saving, dict):
        return f"{_format_inr(saving['min'])} - {_format_inr(saving['max'])} / साल (अनुमान)"
    if saving == FAN_COOLER_NO_SAVING:
        return "पंखे/कूलर वाले घरों के लिए बचत का अनुमान नहीं (अध्ययन डेटा AC इमारतों का है)"
    return "बचत का डेटा उपलब्ध नहीं"


def _format_payback_cell_hi(opt: dict[str, Any]) -> str:
    payback = opt.get("payback_years")
    upper_yr = opt.get("payback_upper_bound_years")
    be_note = opt.get("break_even_note_hi")
    if isinstance(payback, dict):
        text = f"{payback['min']}-{payback['max']} साल (अनुमान)"
    elif upper_yr is not None:
        text = (
            f"अधिकतम {upper_yr} साल (अनुमान) — "
            "हैंडबुक में केवल ऊपरी खर्च सीमा है; वास्तविक कोटेशन कम हो सकता है"
        )
    elif payback == FAN_COOLER_NO_SAVING:
        return "पंखे/कूलर वाले घरों के लिए अनुमान नहीं"
    elif payback == NO_SAVING_DATA:
        return "बचत का डेटा उपलब्ध नहीं"
    else:
        text = str(payback)
    if be_note:
        text += f" | {be_note}"
    return text


def _is_energy_or_study_question(question: str) -> bool:
    return has_energy_saving_word(question)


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


def _render_results(state: dict[str, Any]) -> None:
    """Render photo summary, calculator table, explanation with cooldown retry, safety & sources."""
    photo_info = state.get("photo_info")
    user_inputs = state["user_inputs"]
    calc_results = state["calc_results"]
    merged_chunks = state["merged_chunks"]
    no_relevant_result = state["no_relevant_result"]

    if photo_info is not None:
        with st.container(border=True):
            st.markdown("**छत की फोटो का विवरण:**")
            if photo_info.get("error"):
                st.warning(photo_info["error"])
            elif photo_info.get("is_roof") is False:
                st.info("यह फोटो छत की नहीं लगती — इसके बिना आगे बढ़ रहे हैं।")
            else:
                st.write(
                    f"- **छत का अनुमानित प्रकार:** {photo_info.get('roof_type') or 'अज्ञात'}\n"
                    f"- **दिखने वाला रंग:** {photo_info.get('visible_colour') or 'अज्ञात'}\n"
                    f"- **दिखने वाली स्थिति:** {', '.join(photo_info.get('visible_condition', [])) or 'सामान्य'}\n"
                    f"- **जो फोटो से स्पष्ट नहीं:** {', '.join(photo_info.get('uncertain', [])) or 'कोई नहीं'}"
                )

    main_options = [
        o for o in calc_results["options"] if o["budget_status"] != HEAVY_ROOF_STATUS
    ]
    restricted_options = [
        o for o in calc_results["options"] if o["budget_status"] == HEAVY_ROOF_STATUS
    ]

    st.subheader("विकल्पों की तुलना")
    if calc_results.get("bill_sanity_warning"):
        st.warning(calc_results["bill_sanity_warning"])

    rows = [
        {
            "विकल्प": f"{opt['name_hi']} ({opt['name_en']})",
            "कुल खर्च": _format_cost_hi(opt),
            "बजट स्थिति": _format_budget_status_hi(opt["budget_status"]),
            "जीवनकाल": _format_lifespan_hi(opt["lifespan"]),
            "संरचना जांच": "⚠️ जांच जरूरी" if opt["needs_structural_check"] else "नहीं",
            "सालाना बचत (अनुमान)": _format_saving_cell_hi(opt),
            "पेबैक अवधि (अनुमान)": _format_payback_cell_hi(opt),
        }
        for opt in main_options
    ]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption(_SCOPE_NOTE_HI)

    if restricted_options:
        with st.expander("⚠️ भारी विकल्प — बिना संरचना जांच के अनुशंसित नहीं", expanded=False):
            restricted_rows = [
                {
                    "विकल्प": f"{opt['name_hi']} ({opt['name_en']})",
                    "स्थिति": _format_budget_status_hi(opt["budget_status"]),
                    "कारण": "भारी सामग्री — संरचना की जांच जरूरी है",
                    "कुल खर्च": _format_cost_hi(opt),
                    "जीवनकाल": _format_lifespan_hi(opt["lifespan"]),
                }
                for opt in restricted_options
            ]
            st.dataframe(pd.DataFrame(restricted_rows), width="stretch", hide_index=True)

    # Explanation (cache only successes; offer 10s-cooldown retry on AI failure)
    st.subheader("सरल हिंदी में सलाह")
    if state.get("alias_unverified_note"):
        st.info(state["alias_unverified_note"])
    if no_relevant_result:
        if state.get("question_llm_unavailable"):
            st.warning(state.get("free_text_fallback_msg") or LLM_UNAVAILABLE_HI)
        else:
            st.info(state.get("free_text_fallback_msg") or NO_INFO_HI)
    elif not state.get("explanation_failed"):
        st.markdown(state.get("explanation_text", ""))
    else:
        retry_clicked = st.button("फिर कोशिश करें", key="retry_explain_btn")
        cooldown_msg: str | None = None
        still_failed_msg: str | None = None

        if retry_clicked:
            now = time.monotonic()
            elapsed = now - float(st.session_state.get("last_ai_failure_ts", 0.0))
            if elapsed < _RETRY_COOLDOWN_SECONDS:
                wait_sec = int(_RETRY_COOLDOWN_SECONDS - elapsed) + 1
                cooldown_msg = f"कृपया {wait_sec} सेकंड बाद फिर कोशिश करें।"
            else:
                new_text, still_failed = _run_explanation(
                    user_inputs, calc_results, merged_chunks, no_relevant_result
                )
                state["explanation_text"] = new_text
                state["explanation_failed"] = still_failed
                if not still_failed:
                    st.rerun()
                still_failed_msg = "AI अभी भी उपलब्ध नहीं है, कृपया थोड़ी देर बाद फिर कोशिश करें।"

        st.warning(_AI_UNAVAILABLE_PREFIX)
        if cooldown_msg:
            st.info(cooldown_msg)
        if still_failed_msg:
            st.warning(still_failed_msg)
        st.markdown(state.get("explanation_text", ""))

    # Mandatory safety notes (always shown, independent of LLM)
    st.subheader("⚠️ सुरक्षा चेतावनी")
    safety_lines = list(calc_results.get("safety_notes", []))
    safety_lines.append(
        "छत का काम किसी अनुभवी कारीगर की देखरेख में कराएं। भारी विकल्पों से पहले संरचना की जांच जरूरी है।"
    )
    st.warning("\n\n".join(f"- {line}" for line in safety_lines))

    # Data sources expander
    with st.expander("📚 डेटा स्रोत", expanded=False):
        st.markdown(
            "- **NDMA हैंडबुक (2021)** — खर्च, जीवनकाल और रेटिंग की जानकारी के लिए (`Cool-Roof-Handbook.pdf`)\n"
            "- **LBNL / IIIT अध्ययन** — बिजली बचत के आंकड़ों के लिए (`1026804.pdf`)\n"
            "- **सीमा:** बिजली बचत के आंकड़े केवल कूल रूफ पेंट के लिए उपलब्ध हैं।"
        )
        source_items = []
        seen_sources = set()
        for ch in merged_chunks:
            key = (ch.get("source_file"), str(ch.get("printed_page")))
            if key not in seen_sources:
                seen_sources.add(key)
                source_items.append(
                    f"- **{ch.get('source_file')}**, पृष्ठ `{ch.get('printed_page')}` (PDF पृष्ठ {ch.get('pdf_page')})"
                )
        if source_items:
            st.markdown("**उपयोग किए गए संदर्भ पृष्ठ:**\n" + "\n".join(source_items))

        paint_opt = next(
            (o for o in calc_results["options"] if o.get("id") == "cool_roof_paint"),
            None,
        )
        if paint_opt and paint_opt.get("saving_caveats"):
            st.markdown("**अध्ययन की सीमाएं (अनुमान):**")
            st.markdown("\n".join(f"- {c}" for c in paint_opt["saving_caveats"]))


def main() -> None:
    st.title("🏠 छत ठंडी (Chhat Thandi)")
    st.caption("कम लागत वाले कूल रूफ विकल्पों के लिए सरल हिंदी सलाहकार — राजस्थान के घरों के लिए")

    init_rag_resources()

    st.subheader("अपनी छत और बजट की जानकारी दें")
    col1, col2 = st.columns(2)

    with col1:
        roof_type_choice = st.selectbox(
            "छत का प्रकार (Roof type)",
            options=[
                ("RCC flat", "पक्की सपाट छत (RCC flat)"),
                ("sloping", "ढलान वाली छत (sloping)"),
                ("tin", "टिन की छत (tin)"),
                ("thatch", "फूस / बांस की छत (thatch)"),
            ],
            format_func=lambda x: x[1],
        )
        roof_type = roof_type_choice[0]

        roof_area_sqft = st.number_input(
            "छत का क्षेत्रफल — वर्ग फुट में (Roof area in sqft)",
            min_value=10.0,
            value=300.0,
            step=10.0,
        )
        budget_rs = st.number_input(
            "कुल बजट — रुपये में (Budget in ₹)",
            min_value=0.0,
            value=15000.0,
            step=500.0,
        )
        monthly_bill_rs = st.number_input(
            "मासिक बिजली बिल — रुपये में (Monthly electricity bill in ₹)",
            min_value=0.0,
            value=1500.0,
            step=100.0,
        )
        tariff_rs_per_kwh = st.number_input(
            "बिजली दर — ₹ प्रति यूनिट / kWh (Electricity rate) *",
            min_value=0.1,
            value=None,
            step=0.5,
            placeholder="बिजली बिल पर देखें",
            help="बिजली बिल पर देखें",
        )
        st.caption("संकेत: बिजली दर भरने के लिए अपना **बिजली बिल पर देखें**। (यह भरना जरूरी है)")

    with col2:
        roof_dark_choice = st.radio(
            "क्या छत का रंग गहरा या काला है?",
            options=[("no", "नहीं"), ("yes", "हाँ")],
            format_func=lambda x: x[1],
            horizontal=True,
        )
        roof_is_dark = roof_dark_choice[0] == "yes"

        insulated_choice = st.radio(
            "क्या छत पहले से इंसुलेटेड है?",
            options=[
                ("no", "नहीं"),
                ("yes", "हाँ"),
                ("unknown", "पता नहीं"),
            ],
            format_func=lambda x: x[1],
            horizontal=True,
        )
        insulated = insulated_choice[0]

        cooling_choice = st.radio(
            "कमरे में मुख्य कूलिंग क्या है?",
            options=[
                ("fan", "पंखा (Fan)"),
                ("cooler", "कूलर (Cooler)"),
                ("ac", "एसी (AC)"),
            ],
            format_func=lambda x: x[1],
            horizontal=True,
        )
        cooling = cooling_choice[0]

        uploaded_photo = st.file_uploader(
            "छत की फोटो अपलोड करें — वैकल्पिक (jpg/png)",
            type=["jpg", "jpeg", "png"],
        )
        st.caption(
            "फोटो AI सेवा (Gemini) को भेजी जाती है। कृपया किसी की निजी जानकारी वाली फोटो न डालें।"
        )

        free_text_question = st.text_input(
            "कोई खास सवाल पूछें — वैकल्पिक",
            placeholder="जैसे: बारिश में पेंट कर सकते हैं क्या",
        )

    rate_missing = tariff_rs_per_kwh is None or tariff_rs_per_kwh <= 0
    if rate_missing:
        st.info("आगे बढ़ने के लिए ऊपर बिजली दर (₹/kWh) भरें — बिजली बिल पर देखें।")

    submit_clicked = st.button(
        "सलाह प्राप्त करें",
        type="primary",
        disabled=rate_missing,
    )

    if submit_clicked:
        try:
            with st.spinner("जानकारी तैयार की जा रही है..."):
                photo_info = None
                if uploaded_photo is not None:
                    photo_bytes = uploaded_photo.getvalue()
                    photo_mime = uploaded_photo.type or "image/jpeg"
                    photo_info = describe_roof_photo(photo_bytes, photo_mime)

                user_inputs = {
                    "roof_area_sqft": float(roof_area_sqft),
                    "budget_rs": float(budget_rs),
                    "monthly_bill_rs": float(monthly_bill_rs),
                    "tariff_rs_per_kwh": float(tariff_rs_per_kwh),
                    "roof_is_dark": roof_is_dark,
                    "insulated": insulated,
                    "cooling": cooling,
                    "roof_type": roof_type,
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
                        include_lbnl = _is_energy_or_study_question(question_clean)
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
                st.session_state["last_run"] = {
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
            st.error("कुछ तकनीकी समस्या आ गई है। कृपया अपने इनपुट जांचें और थोड़ी देर बाद दोबारा कोशिश करें।")

    if st.session_state.get("last_run"):
        try:
            _render_results(st.session_state["last_run"])
        except Exception:
            st.error("कुछ तकनीकी समस्या आ गई है। कृपया अपने इनपुट जांचें और थोड़ी देर बाद दोबारा कोशिश करें।")

    st.divider()
    st.caption(
        "यह एक छात्र प्रोजेक्ट है और अनुमान देता है। यह इंजीनियर की सलाह का विकल्प नहीं है।"
    )


if __name__ == "__main__":
    main()
