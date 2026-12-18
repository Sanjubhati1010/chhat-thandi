"""Reusable design-system UI components built on native Streamlit primitives."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import streamlit as st


@contextmanager
def card(*, key: str | None = None, border: bool = True, height: str | int = "content") -> Iterator[None]:
    """Render a consistent white card container."""
    with st.container(border=border, key=key, height=height):
        yield


def badge(label: str, *, icon: str | None = None, color: str = "blue") -> None:
    """Render an accessible status pill pairing colour + Material icon + text."""
    st.badge(label, icon=icon, color=color)


def metric_tile(
    label: str,
    value: str,
    *,
    highlight: bool = False,
    badge_text: str | None = None,
    badge_icon: str = ":material/analytics:",
    badge_color: str = "blue",
) -> None:
    """Render a clear numeric callout with optional estimate badge."""
    st.markdown(f"**{label}**")
    css_cls = "ct-saving-big" if highlight else "ct-metric-value"
    st.html(f"<div class='{css_cls}'>{value}</div>")
    if badge_text:
        badge(badge_text, icon=badge_icon, color=badge_color)


def section_header(title: str, *, icon: str | None = None, caption: str | None = None) -> None:
    """Render a consistent subheader with optional Material icon and mute caption."""
    st.subheader(title, icon=icon)
    if caption:
        st.caption(caption)


def warning_callout(
    title: str,
    lines: list[str],
    *,
    key: str = "safety_box",
    icon: str = ":material/warning:",
) -> None:
    """Render the prominent amber-bordered safety box."""
    with card(key=key, border=True):
        st.subheader(title, icon=icon)
        st.markdown("\n".join(f"- {line}" for line in lines))


def source_chip(
    source_file: str | None,
    page: str | int,
    *,
    source_label: str = "स्रोत",
    page_label: str = "पृष्ठ",
) -> None:
    """Render a compact citation line showing document file and printed page."""
    if source_file:
        st.caption(f":material/menu_book: {source_label}: {source_file}, {page_label} {page}")
    else:
        st.caption(f":material/menu_book: {source_label}: {page_label} {page}")


def empty_state(message: str, *, icon: str = ":material/info:") -> None:
    """Render an informational empty-state callout."""
    st.info(message, icon=icon)


def error_state(message: str, *, icon: str = ":material/error:") -> None:
    """Render a clear user-facing error callout."""
    st.error(message, icon=icon)
