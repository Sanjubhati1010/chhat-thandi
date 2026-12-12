"""Chhat Thandi (छत ठंडी) - Hindi-first cool roof advisor Streamlit UI."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from calc.savings import calculate_options
from llm.client import describe_roof_photo, explain_recommendations
from rag.retrieve import NO_INFO_HI, _get_collection, _get_embed_model, load_settings, retrieve


st.set_page_config(
    page_title="छत ठंडी (Chhat Thandi)",
    page_icon="🏠",
    layout="wide",
)


@st.cache_resource
def init_rag_resources() -> bool:
    """Warm and cache the local embedding model and ChromaDB collection once."""
    settings = load_settings()
    _get_embed_model(settings["embeddings"]["model_name"])
    chroma_dir = str(Path(__file__).resolve().parent / settings["chroma"]["persist_directory"])
    _get_collection(chroma_dir, settings["chroma"]["collection_name"])
    return True


def _format_budget_status_hi(status: str) -> str:
    mapping = {
        "fits": "बजट में (Fits)",
        "may fit": "बजट में आ सकता है (May fit)",
        "over_budget": "बजट से अधिक (Over budget)",
    }
    return mapping.get(status, status)


def _format_saving_cell(opt: dict) -> str:
    saving = opt.get("annual_saving_rs")
    if isinstance(saving, dict):
        return f"Rs {saving['min']:.0f} - Rs {saving['max']:.0f} / वर्ष — अनुमान (estimate)"
    return "saving data not available"


def _format_payback_cell(opt: dict) -> str:
    payback = opt.get("payback_years")
    if isinstance(payback, dict):
        return f"{payback['min']}-{payback['max']} वर्ष — अनुमान (estimate)"
    if payback == "saving data not available":
        return "saving data not available"
    return str(payback)


def main() -> None:
    st.title("🏠 छत ठंडी (Chhat Thandi)")
    st.caption("कम लागत वाले कूल रूफ विकल्पों के लिए सरल हिंदी सलाहकार — राजस्थान के घरों के लिए")

    init_rag_resources()

    st.subheader("अपनी छत और बजट की जानकारी दें (Enter Roof & Budget Details)")
    col1, col2 = st.columns(2)

    with col1:
        roof_type_choice = st.selectbox(
            "छत का प्रकार (Roof type)",
            options=[
                ("RCC flat", "RCC flat (पक्की सपाट छत)"),
                ("sloping", "sloping (ढलान वाली छत)"),
                ("tin", "tin (टिन की छत)"),
                ("thatch", "thatch (फूस / बांस की छत)"),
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
            "कुल बजट — रुपये में (Budget in Rs)",
            min_value=0.0,
            value=15000.0,
            step=500.0,
        )
        monthly_bill_rs = st.number_input(
            "मासिक बिजली बिल — रुपये में (Monthly electricity bill in Rs)",
            min_value=0.0,
            value=1500.0,
            step=100.0,
        )
        tariff_rs_per_kwh = st.number_input(
            "बिजली दर — Rs प्रति यूनिट / kWh (Electricity rate) *",
            min_value=0.1,
            value=None,
            step=0.5,
            placeholder="बिजली बिल पर देखें",
            help="बिजली बिल पर देखें",
        )
        st.caption("संकेत: बिजली दर भरने के लिए अपना **बिजली बिल पर देखें**। (यह भरना जरूरी है)")

    with col2:
        roof_dark_choice = st.radio(
            "क्या छत का रंग गहरा या काला है? (Is the roof dark/black?)",
            options=[("no", "नहीं (No)"), ("yes", "हाँ (Yes)")],
            format_func=lambda x: x[1],
            horizontal=True,
        )
        roof_is_dark = roof_dark_choice[0] == "yes"

        insulated_choice = st.radio(
            "क्या छत पहले से इंसुलेटेड है? (Is the roof already insulated?)",
            options=[
                ("no", "नहीं (No)"),
                ("yes", "हाँ (Yes)"),
                ("unknown", "पता नहीं (Don't know)"),
            ],
            format_func=lambda x: x[1],
            horizontal=True,
        )
        insulated = insulated_choice[0]

        cooling_choice = st.radio(
            "कमरे में मुख्य कूलिंग क्या है? (Cooling used)",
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
            "छत की फोटो अपलोड करें — वैकल्पिक (Optional roof photo: jpg/png)",
            type=["jpg", "jpeg", "png"],
        )
        st.caption(
            "फोटो AI सेवा (Gemini) को भेजी जाती है। कृपया किसी की निजी जानकारी वाली फोटो न डालें।"
        )

        free_text_question = st.text_input(
            "कोई खास सवाल पूछें — वैकल्पिक (Optional question in Hindi/English)",
            placeholder="जैसे: barish mein paint kar sakte hain kya",
        )

    rate_missing = tariff_rs_per_kwh is None or tariff_rs_per_kwh <= 0
    if rate_missing:
        st.info("आगे बढ़ने के लिए ऊपर बिजली दर (Rs/kWh) भरें — बिजली बिल पर देखें।")

    submit_clicked = st.button(
        "सलाह प्राप्त करें (Get advice)",
        type="primary",
        disabled=rate_missing,
    )

    if submit_clicked:
        try:
            with st.spinner("जानकारी तैयार की जा रही है..."):
                # 1. Optional photo description (never changes numbers)
                if uploaded_photo is not None:
                    photo_bytes = uploaded_photo.getvalue()
                    photo_mime = uploaded_photo.type or "image/jpeg"
                    photo_info = describe_roof_photo(photo_bytes, photo_mime)
                    with st.container(border=True):
                        st.markdown("**छत की फोटो का विवरण (Photo Observation):**")
                        if photo_info.get("error"):
                            st.warning(photo_info["error"])
                        elif photo_info.get("is_roof") is False:
                            st.info("यह फोटो छत की नहीं लगती — इसके बिना आगे बढ़ रहे हैं।")
                        else:
                            st.write(
                                f"- **छत का अनुमानित प्रकार (Roof type):** {photo_info.get('roof_type', 'unknown')}\n"
                                f"- **दिखने वाला रंग (Visible colour):** {photo_info.get('visible_colour', 'unknown')}\n"
                                f"- **दिखने वाली स्थिति (Visible condition):** {', '.join(photo_info.get('visible_condition', [])) or 'सामान्य'}\n"
                                f"- **जो फोटो से स्पष्ट नहीं (Uncertain):** {', '.join(photo_info.get('uncertain', [])) or 'कोई नहीं'}"
                            )

                # 2. Deterministic calculator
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

                st.subheader("विकल्पों की तुलना (Cool Roof Options Table)")
                st.caption(f"नोट: {calc_results['compatibility_note']} (छत के प्रकार की उपयुक्तता सत्यापित नहीं है)")

                rows = []
                for opt in calc_results["options"]:
                    rows.append(
                        {
                            "विकल्प (Option)": f"{opt['name_hi']} ({opt['name_en']})",
                            "कुल खर्च (Total Cost)": opt["cost_display"],
                            "बजट स्थिति (Budget Status)": _format_budget_status_hi(opt["budget_status"]),
                            "जीवनकाल (Lifespan)": opt["lifespan"],
                            "संरचना जांच (Structural Check)": (
                                "⚠️ जरूरी (Needs structural check)"
                                if opt["needs_structural_check"]
                                else "नहीं"
                            ),
                            "सालाना बचत — अनुमान (Annual Saving Estimate)": _format_saving_cell(opt),
                            "पेबैक अवधि (Payback)": _format_payback_cell(opt),
                        }
                    )
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

                # 3. Retrieval query
                if free_text_question.strip():
                    query = free_text_question.strip()
                else:
                    query = f"{roof_type} roof cool roof options for {cooling}"

                retrieval_out = retrieve(query)
                retrieved_chunks = retrieval_out.get("results", [])
                no_relevant_result = bool(retrieval_out.get("no_relevant_result", True))

                # 4. Hindi explanation
                st.subheader("सरल हिंदी में सलाह (Explanation)")
                if no_relevant_result:
                    st.info(NO_INFO_HI)
                else:
                    explanation = explain_recommendations(
                        user_inputs=user_inputs,
                        calc_results=calc_results,
                        retrieved_chunks=retrieved_chunks,
                        no_relevant_result=no_relevant_result,
                    )
                    st.markdown(explanation)

                # 5. Mandatory safety notes (always shown, independent of LLM)
                st.subheader("⚠️ सुरक्षा चेतावनी (Safety Notes)")
                safety_lines = list(calc_results.get("safety_notes", []))
                safety_lines.append(
                    "छत का काम किसी अनुभवी कारीगर की देखरेख में कराएं। भारी विकल्पों से पहले संरचना की जांच जरूरी है।"
                )
                st.warning("\n\n".join(f"- {line}" for line in safety_lines))

                # 6. Sources & study caveats
                st.subheader("📚 स्रोत और अध्ययन की सीमाएं (स्रोत)")
                source_items = []
                seen_sources = set()
                for ch in retrieved_chunks:
                    key = (ch.get("source_file"), str(ch.get("printed_page")))
                    if key not in seen_sources:
                        seen_sources.add(key)
                        source_items.append(
                            f"- **{ch.get('source_file')}**, पृष्ठ `{ch.get('printed_page')}` (PDF पृष्ठ {ch.get('pdf_page')})"
                        )
                if not source_items:
                    source_items.append(
                        "- **Cool-Roof-Handbook.pdf** (NDMA House Owners' Guide, पृष्ठ 7–22)"
                    )
                    source_items.append(
                        "- **1026804.pdf** (LBNL / IIIT Hyderabad Field Study)"
                    )
                st.markdown("\n".join(source_items))

                paint_opt = next(
                    (o for o in calc_results["options"] if o.get("id") == "cool_roof_paint"),
                    None,
                )
                if paint_opt and paint_opt.get("saving_caveats"):
                    st.markdown("**बचत अनुमान की सीमाएं (LBNL/IIIT Study Caveats — Estimate Only):**")
                    st.markdown(
                        "\n".join(f"- {c}" for c in paint_opt["saving_caveats"])
                    )
        except Exception:
            st.error("कुछ तकनीकी समस्या आ गई है। कृपया अपने इनपुट जांचें और थोड़ी देर बाद दोबारा कोशिश करें।")

    st.divider()
    st.caption(
        "यह एक छात्र प्रोजेक्ट है और अनुमान देता है। यह इंजीनियर की सलाह का विकल्प नहीं है।"
    )


if __name__ == "__main__":
    main()
