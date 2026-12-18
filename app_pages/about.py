"""About, sources, credits, limitations, and privacy page for Chhat Thandi."""

from __future__ import annotations

import streamlit as st

from ui.components import card, empty_state, section_header
from ui.state import LANG_SESSION_KEY, get_roof_profile
from ui.strings import get_strings


lang = st.session_state.get(LANG_SESSION_KEY, "hi")
s = get_strings(lang)

section_header(s["about_title"], icon=":material/info:")

with card(key="about_purpose"):
    section_header(s["about_purpose_title"], icon=":material/flag:")
    st.markdown(s["about_purpose_body"])

with card(key="about_sources"):
    section_header(s["about_sources_title"], icon=":material/menu_book:")
    st.markdown("\n".join(f"- {item}" for item in s["about_sources_items"]))

with card(key="about_limitations"):
    section_header(s["about_limitations_title"], icon=":material/rule:")
    st.markdown("\n".join(f"- {item}" for item in s["about_limitations_items"]))

with card(key="about_privacy"):
    section_header(s["about_privacy_title"], icon=":material/lock:")
    st.markdown("\n".join(f"- {item}" for item in s["about_privacy_items"]))

profile = get_roof_profile()
with card(key="about_profile_card"):
    section_header(s["profile_summary_title"], icon=":material/roofing:")
    if profile is None or profile.area_sqft is None:
        empty_state(s["profile_empty_note"], icon=":material/info:")
    else:
        roof_label = s["roof_types"].get(profile.roof_type or "", str(profile.roof_type or ""))
        cool_label = s["cooling_options"].get(profile.cooling, profile.cooling)
        st.markdown(
            f"- **{s['field_names']['roof_type']}:** {roof_label}\n"
            f"- **{s['field_names']['roof_area_sqft']}:** {profile.area_sqft} sqft\n"
            f"- **{s['field_names']['budget_rs']}:** ₹{profile.budget_rs}\n"
            f"- **{s['field_names']['monthly_bill_rs']}:** ₹{profile.monthly_bill_rs}\n"
            f"- **{s['field_names']['tariff_rs_per_kwh']}:** ₹{profile.tariff}/kWh\n"
            f"- **{s['field_names']['cooling']}:** {cool_label}"
        )

st.info(s["about_student_body"], icon=":material/school:")
