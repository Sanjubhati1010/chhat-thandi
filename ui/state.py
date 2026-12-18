"""Session-only shared state (RoofProfile dataclass) and feature flag helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import streamlit as st
import yaml

_SETTINGS_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
PROFILE_SESSION_KEY = "roof_profile"
LANG_SESSION_KEY = "_active_lang"
ADVISOR_LAST_RUN_KEY = "advisor_last_run"


@dataclass
class RoofProfile:
    """User roof & electricity profile shared across pages in st.session_state only."""

    roof_type: str | None = None
    area_sqft: float | None = None
    budget_rs: float | None = None
    monthly_bill_rs: float | None = None
    tariff: float | None = None
    dark: bool = False
    insulated: str = "no"
    cooling: str = "fan"
    city: str | None = None


def load_feature_flags(settings_path: Path = _SETTINGS_PATH) -> dict[str, bool]:
    """Read feature flags from config/settings.yaml without persisting state."""
    if not settings_path.exists():
        return {"lab": False, "risk": False, "ask": False, "evidence": False}
    with settings_path.open("r", encoding="utf-8") as f:
        cfg: dict[str, Any] = yaml.safe_load(f) or {}
    raw_flags = cfg.get("features") or {}
    return {
        "lab": bool(raw_flags.get("lab", False)),
        "risk": bool(raw_flags.get("risk", False)),
        "ask": bool(raw_flags.get("ask", False)),
        "evidence": bool(raw_flags.get("evidence", False)),
    }


def is_feature_enabled(flag_name: str, settings_path: Path = _SETTINGS_PATH) -> bool:
    return bool(load_feature_flags(settings_path).get(flag_name, False))


def init_shared_state() -> None:
    """Ensure session state slots exist without touching disk."""
    if LANG_SESSION_KEY not in st.session_state:
        st.session_state[LANG_SESSION_KEY] = "hi"
    if PROFILE_SESSION_KEY not in st.session_state:
        st.session_state[PROFILE_SESSION_KEY] = None


def get_roof_profile() -> RoofProfile | None:
    val = st.session_state.get(PROFILE_SESSION_KEY)
    return val if isinstance(val, RoofProfile) else None


def set_roof_profile(profile: RoofProfile) -> None:
    st.session_state[PROFILE_SESSION_KEY] = profile
