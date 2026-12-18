"""Feature-gated Risk page (registered only when features.risk is true)."""

from __future__ import annotations

import streamlit as st

from ui.components import card, empty_state, section_header
from ui.state import LANG_SESSION_KEY, get_roof_profile, is_feature_enabled
from ui.strings import get_strings


if not is_feature_enabled("risk"):
    st.stop()

lang = st.session_state.get(LANG_SESSION_KEY, "hi")
s = get_strings(lang)

with card(key="risk_shell"):
    section_header(s["nav_risk"], icon=":material/health_and_safety:")
    profile = get_roof_profile()
    if profile is None:
        empty_state(s["profile_empty_note"])
    else:
        st.markdown(f"- {profile.roof_type}, {profile.area_sqft} sqft")
