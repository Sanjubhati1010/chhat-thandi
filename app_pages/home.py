"""Home landing page for Chhat Thandi."""

from __future__ import annotations

import streamlit as st

from ui.components import badge, card, empty_state, section_header
from ui.state import LANG_SESSION_KEY, get_roof_profile
from ui.strings import get_strings


lang = st.session_state.get(LANG_SESSION_KEY, "hi")
s = get_strings(lang)

st.markdown(f"**{s['app_purpose']}**")

profile = get_roof_profile()
if profile is not None and profile.area_sqft is not None and profile.budget_rs is not None:
    roof_label = s["roof_types"].get(profile.roof_type or "", str(profile.roof_type or ""))
    st.info(
        s["home_profile_saved"].format(
            roof_type=roof_label,
            area=int(profile.area_sqft) if float(profile.area_sqft).is_integer() else profile.area_sqft,
            budget=int(profile.budget_rs) if float(profile.budget_rs).is_integer() else profile.budget_rs,
        ),
        icon=":material/home:",
    )

section_header(s["home_how_title"], icon=":material/alt_route:")
for idx, (step_tag, step_title, step_desc) in enumerate(s["home_steps"], start=1):
    with card(key=f"home_step_{idx}"):
        badge(step_tag, icon=":material/looks_one:" if idx == 1 else (":material/looks_two:" if idx == 2 else ":material/looks_3:"), color="blue")
        st.markdown(f"### {step_title}")
        st.markdown(step_desc)

with card(key="home_verified_panel"):
    section_header(s["home_verified_title"], icon=":material/fact_check:")
    st.markdown("\n".join(f"- {pt}" for pt in s["home_verified_points"]))

if st.button(
    s["home_start_btn"],
    type="primary",
    icon=":material/arrow_forward:",
    width="stretch",
    key="home_start_advisor_btn",
):
    st.switch_page("app_pages/advisor.py")

st.caption(s["footer"])
