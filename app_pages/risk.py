"""Feature-gated Monte Carlo risk & sensitivity page (app_pages/risk.py)."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
import streamlit as st

import sim.montecarlo as mc
from sim.montecarlo import MonteCarloInputs, MonteCarloResult
from ui.components import badge, card, empty_state, metric_tile, section_header, warning_callout
import ui.state as ui_state
from ui.state import LANG_SESSION_KEY, RoofProfile, get_roof_profile
from ui.strings import get_strings
from ui.theme import COLORS


def _format_inr(amount: float) -> str:
    sign = "-" if amount < 0 else ""
    rounded = round(abs(float(amount)), 0)
    int_str = str(int(rounded))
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
    return f"{sign}₹{grouped}"


def _build_histogram_figure(res: MonteCarloResult, s: dict[str, Any]) -> go.Figure:
    fig = go.Figure()
    net = res.samples["net_gain_rs"]
    fig.add_trace(
        go.Histogram(
            x=net,
            nbinsx=40,
            marker_color=COLORS["primary"],
            opacity=0.85,
            name=s["risk_hist_x"],
        )
    )
    for label, x_val, col in (
        ("0", 0.0, COLORS["amber"]),
        ("P10", res.p10_net_gain_rs, COLORS["text_body"]),
        ("P50", res.p50_net_gain_rs, COLORS["primary"]),
        ("P90", res.p90_net_gain_rs, COLORS["amber"]),
    ):
        fig.add_vline(
            x=x_val,
            line_width=2,
            line_dash="dash",
            line_color=col,
            annotation_text=label,
            annotation_position="top",
        )
    fig.update_layout(
        title=s["risk_hist_title"],
        xaxis_title=s["risk_hist_x"],
        yaxis_title=s["risk_hist_y"],
        template="plotly_white",
        height=300,
        margin=dict(l=36, r=12, t=54, b=40),
        showlegend=False,
    )
    return fig


def _build_tornado_figure(res: MonteCarloResult, s: dict[str, Any]) -> go.Figure:
    var_labels = s["risk_var_names"]
    rows = list(reversed(res.tornado))
    y_names = [var_labels.get(r["variable"], r["variable"]) for r in rows]
    x_vals = [float(r["rank_corr"]) for r in rows]
    bar_colors = [COLORS["primary"] if v >= 0 else COLORS["amber"] for v in x_vals]

    fig = go.Figure(
        data=[
            go.Bar(
                y=y_names,
                x=x_vals,
                orientation="h",
                marker_color=bar_colors,
                text=[f"{v:+.2f}" for v in x_vals],
                textposition="auto",
            )
        ]
    )
    fig.add_vline(x=0.0, line_width=1.5, line_color=COLORS["text_body"])
    fig.update_layout(
        title=s["risk_tornado_title"],
        xaxis_title=s["risk_tornado_x"],
        xaxis=dict(range=[-1.05, 1.05]),
        template="plotly_white",
        height=290,
        margin=dict(l=120, r=14, t=50, b=40),
    )
    return fig


def _available_risk_options(profile: RoofProfile) -> dict[str, MonteCarloInputs]:
    """Return options backed by LBNL or supplied physics engine bounds (no invented data)."""
    out: dict[str, MonteCarloInputs] = {}
    if profile.area_sqft is None or profile.tariff is None:
        return out

    paint_inputs = mc.build_mc_inputs_from_materials(
        "cool_roof_paint",
        area_sqft=float(profile.area_sqft),
        user_tariff_rs_per_kwh=float(profile.tariff),
        roof_is_dark=profile.dark,
    )
    if paint_inputs is not None:
        out["cool_roof_paint"] = paint_inputs
    return out


def render_risk_page() -> None:
    if not ui_state.is_feature_enabled("risk"):
        st.stop()

    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    section_header(s["risk_title"], icon=":material/health_and_safety:", caption=s["risk_subtitle"])

    profile = get_roof_profile()
    if profile is None or profile.area_sqft is None or profile.tariff is None:
        empty_state(s["risk_need_profile"], icon=":material/roofing:")
        return

    if profile.cooling in ("fan", "cooler"):
        empty_state(s["risk_fan_cooler_note"], icon=":material/thermostat:")
        st.caption(s["footer"])
        return

    options_map = _available_risk_options(profile)
    if not options_map:
        empty_state(s["risk_no_saving_note"], icon=":material/info:")
        st.caption(s["footer"])
        return

    opt_names = s["lab_option_names"]
    with card(key="risk_controls"):
        chosen_id = st.selectbox(
            s["risk_option_label"],
            options=list(options_map.keys()),
            format_func=lambda k: opt_names.get(k, k),
            key="risk_option_select",
        )
        run_clicked = st.button(
            s["risk_run_btn"],
            type="primary",
            icon=":material/analytics:",
            width="stretch",
            key="risk_run_btn",
        )

    if not run_clicked and "risk_last_result" not in st.session_state:
        return

    if run_clicked or st.session_state.get("risk_last_option_id") != chosen_id:
        res = mc.run_monte_carlo(options_map[chosen_id])
        st.session_state["risk_last_result"] = res
        st.session_state["risk_last_option_id"] = chosen_id
    else:
        res = st.session_state["risk_last_result"]

    # Always show explicit ASSUMPTION notice alongside every probability output
    assumption_lines = [s["risk_assumption_body"]]
    assumption_lines.append(
        s["risk_assumptions_list_title"].format(n=res.n_samples, seed=res.seed)
    )
    var_labels = s["risk_var_names"]
    for item in res.assumptions:
        vlabel = var_labels.get(item["variable"], item["variable"])
        assumption_lines.append(
            f"{vlabel}: {item['distribution']} [{item['low']} .. {item['high']} {item['unit']}] — {item['note']}"
        )
    warning_callout(s["risk_assumption_title"], assumption_lines, key="risk_assumptions_box")

    with card(key="risk_metrics_card"):
        life_item = next(a for a in res.assumptions if a["variable"] == "lifespan_years")
        metric_tile(
            s["risk_prob_title"],
            f"{res.prob_recovered * 100.0:.1f}%",
            highlight=True,
            badge_text=s["risk_prob_note"].format(low=life_item["low"], high=life_item["high"]),
            badge_icon=":material/science:",
            badge_color="orange",
        )
        metric_tile(s["risk_p10"], _format_inr(res.p10_net_gain_rs))
        metric_tile(s["risk_p50"], _format_inr(res.p50_net_gain_rs), highlight=True)
        metric_tile(s["risk_p90"], _format_inr(res.p90_net_gain_rs))

    st.plotly_chart(_build_histogram_figure(res, s), width="stretch", key="risk_hist_chart")
    st.plotly_chart(_build_tornado_figure(res, s), width="stretch", key="risk_tornado_chart")

    with card(key="risk_explanation_card"):
        st.markdown(s["risk_hindi_meaning"])

    st.caption(s["footer"])


render_risk_page()
