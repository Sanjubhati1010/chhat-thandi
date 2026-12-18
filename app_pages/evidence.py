"""Feature-gated Evidence page (registered only when features.evidence is true)."""

from __future__ import annotations

import streamlit as st

from ui.components import card, empty_state, section_header
from ui.state import LANG_SESSION_KEY, get_roof_profile, is_feature_enabled
from ui.strings import get_strings


if not is_feature_enabled("evidence"):
    st.stop()

lang = st.session_state.get(LANG_SESSION_KEY, "hi")
s = get_strings(lang)

with card(key="evidence_shell"):
    section_header(s["nav_evidence"], icon=":material/fact_check:")
    profile = get_roof_profile()
    if profile is None:
        empty_state(s["profile_empty_note"])
    else:
        st.markdown(f"- {profile.roof_type}, {profile.area_sqft} sqft")
