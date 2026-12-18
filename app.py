"""Chhat Thandi multi-page router and shared header/layout."""

from __future__ import annotations

import streamlit as st

from ui.components import badge
from ui.state import LANG_SESSION_KEY, init_shared_state, load_feature_flags
from ui.strings import get_strings
from ui.theme import inject_base_css


init_shared_state()
_pre_picked = st.session_state.get("lang_toggle")
_lang = _pre_picked if _pre_picked in ("hi", "en") else st.session_state.get(LANG_SESSION_KEY, "hi")
st.session_state[LANG_SESSION_KEY] = _lang
s = get_strings(_lang)

st.set_page_config(
    page_title=s["page_title"],
    page_icon=":material/home:",
    layout="centered",
)

inject_base_css()

flags = load_feature_flags()
pages = [
    st.Page(
        "app_pages/home.py",
        title=s["nav_home"],
        icon=":material/home:",
        default=True,
    ),
    st.Page(
        "app_pages/advisor.py",
        title=s["nav_advisor"],
        icon=":material/roofing:",
    ),
]

if flags["lab"]:
    pages.append(st.Page("app_pages/lab.py", title=s["nav_lab"], icon=":material/science:"))
if flags["risk"]:
    pages.append(st.Page("app_pages/risk.py", title=s["nav_risk"], icon=":material/health_and_safety:"))
if flags["ask"]:
    pages.append(st.Page("app_pages/ask.py", title=s["nav_ask"], icon=":material/forum:"))
if flags["evidence"]:
    pages.append(st.Page("app_pages/evidence.py", title=s["nav_evidence"], icon=":material/fact_check:"))

pages.append(
    st.Page(
        "app_pages/about.py",
        title=s["nav_about"],
        icon=":material/info:",
    )
)

nav = st.navigation(pages, position="top")

# Shared header rendered on every page
picked_lang = st.segmented_control(
    "भाषा / Language",
    options=["hi", "en"],
    default="hi",
    format_func=lambda code: "हिंदी" if code == "hi" else "English",
    label_visibility="collapsed",
    persist_state="session",
    key="lang_toggle",
)
active_lang = picked_lang if picked_lang in ("hi", "en") else _lang
st.session_state[LANG_SESSION_KEY] = active_lang
s = get_strings(active_lang)

st.title(s["app_name"], icon=":material/home:")
badge(s["student_tag"], icon=":material/school:", color="blue")

nav.run()
