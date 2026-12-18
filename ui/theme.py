"""Design system tokens and accessible mobile-first CSS for Chhat Thandi."""

from __future__ import annotations

import streamlit as st

COLORS = {
    "bg_page": "#FBF7F0",
    "bg_card": "#FFFFFF",
    "bg_safety": "#FFFBF2",
    "primary": "#1F4E79",
    "amber": "#E8A33D",
    "amber_bg": "#FEF3C7",
    "amber_text": "#7A4B00",
    "text_body": "#4A4A4A",
    "border": "#E2DCD1",
}

SPACING = {
    "xs": "0.25rem",
    "sm": "0.5rem",
    "md": "1rem",
    "lg": "1.5rem",
}

RADIUS = {
    "base": "12px",
    "button": "10px",
    "card": "12px",
}

FONT_SIZES = {
    "base_px": 17,
    "h1": "30px",
    "h2": "23px",
    "h3": "19px",
    "saving_big": "1.45rem",
    "line_height": 1.6,
}


def inject_base_css() -> None:
    """Apply accessible focus outlines, 390px overflow safety, and component styling."""
    st.html(
        f"""
        <style>
        html, body, .stApp {{
            overflow-x: hidden;
            line-height: {FONT_SIZES["line_height"]};
            font-size: {FONT_SIZES["base_px"]}px;
        }}
        p, li, label, .stMarkdown {{
            line-height: {FONT_SIZES["line_height"]} !important;
        }}
        button, [role="radio"], [data-baseweb="select"], a[role="tab"] {{
            min-height: 44px;
        }}
        *:focus-visible {{
            outline: 3px solid {COLORS["primary"]} !important;
            outline-offset: 2px !important;
        }}
        .st-key-safety_box {{
            border: 1.5px solid {COLORS["amber"]} !important;
            border-left: 6px solid {COLORS["amber"]} !important;
            background-color: {COLORS["bg_safety"]} !important;
            border-radius: {RADIUS["card"]} !important;
        }}
        .ct-saving-big {{
            font-size: {FONT_SIZES["saving_big"]};
            font-weight: 700;
            color: {COLORS["primary"]};
            line-height: 1.35;
            margin: {SPACING["xs"]} 0;
        }}
        .ct-step-num {{
            font-size: 0.9rem;
            font-weight: 700;
            color: {COLORS["primary"]};
            letter-spacing: 0.02em;
            margin-bottom: {SPACING["xs"]};
        }}
        .ct-metric-label {{
            font-size: 0.92rem;
            color: {COLORS["text_body"]};
            margin-bottom: 0.15rem;
        }}
        .ct-metric-value {{
            font-size: 1.35rem;
            font-weight: 700;
            color: {COLORS["primary"]};
            line-height: 1.35;
        }}
        </style>
        """
    )
