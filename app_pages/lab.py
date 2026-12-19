"""Feature-gated Thermal Simulation Lab workspace page (app_pages/lab.py)."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
import streamlit as st

import sim.engine as sim_engine
import sim.layers as sim_layers
from sim.engine import SimulationConfig
from sim.layers import InnerBoundaryCondition, RoofAssembly
from sim.metrics import compute_metrics
from ui.components import badge, card, empty_state, error_state, metric_tile, section_header, warning_callout
import ui.lab_logic as lab_logic
from ui.lab_logic import (
    LAB_BASELINE_SPECS,
    LAB_OPTION_SPECS,
    TrustStatus,
    extract_peak_day_24h,
)
import ui.state as ui_state
from ui.state import LANG_SESSION_KEY, RoofProfile, get_roof_profile
from ui.strings import get_strings
from ui.theme import COLORS


def _format_disabled_reason(status: TrustStatus, s: dict[str, Any]) -> str:
    reasons: list[str] = []
    if status.proxy_layers:
        reasons.append(s["lab_reason_proxy"].format(layers=", ".join(dict.fromkeys(status.proxy_layers))))
    if status.missing_properties:
        preview = ", ".join(status.missing_properties[:4])
        if len(status.missing_properties) > 4:
            preview += f" (+{len(status.missing_properties) - 4})"
        reasons.append(s["lab_reason_missing_props"].format(props=preview))
    if status.unsourced_layers:
        reasons.append(s["lab_reason_unsourced"].format(layers=", ".join(dict.fromkeys(status.unsourced_layers))))
    if not status.validation_passed:
        reasons.append(s["lab_reason_validation"].format(verdict=status.validation_verdict))
    return s["lab_disabled_reason"].format(reason="; ".join(reasons))


def _build_24h_temp_figure(
    option_label: str,
    diurnal: dict[str, list[float]],
    s: dict[str, Any],
    error_band_C: float | None = None,
) -> go.Figure:
    fig = go.Figure()
    hours = diurnal["hour"]
    outer = diurnal["outer_surface_C"]

    if error_band_C is not None and error_band_C > 0:
        upper = [t + error_band_C for t in outer]
        lower = [t - error_band_C for t in outer]
        fig.add_trace(
            go.Scatter(
                x=hours,
                y=upper,
                mode="lines",
                line=dict(width=0),
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=hours,
                y=lower,
                mode="lines",
                line=dict(width=0),
                fill="tonexty",
                fillcolor="rgba(232, 163, 61, 0.22)",
                name=s["lab_error_band_trace"].format(band=error_band_C),
            )
        )

    fig.add_trace(
        go.Scatter(
            x=hours,
            y=outer,
            name=s["lab_trace_outer"],
            mode="lines",
            line=dict(color=COLORS["amber"], width=2.5, dash="solid"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=hours,
            y=diurnal["inner_surface_C"],
            name=s["lab_trace_inner"],
            mode="lines",
            line=dict(color=COLORS["primary"], width=2.8, dash="solid"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=hours,
            y=diurnal["outdoor_air_C"],
            name=s["lab_trace_air"],
            mode="lines",
            line=dict(color=COLORS["text_body"], width=2.0, dash="dot"),
        )
    )
    fig.update_layout(
        title=s["lab_chart_24h_title"].format(option=option_label),
        xaxis_title=s["lab_axis_hour"],
        yaxis_title=s["lab_axis_temp"],
        template="plotly_white",
        height=300,
        margin=dict(l=36, r=12, t=60, b=36),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0),
    )
    return fig


def render_lab_page() -> None:
    if not ui_state.is_feature_enabled("lab"):
        st.stop()

    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    section_header(s["lab_title"], icon=":material/science:", caption=s["lab_subtitle"])
    # Mandatory validation scope warning shown on every Lab screen
    warning_callout(
        s["lab_trust_title"],
        [s["lab_scope_warning"], s["lab_temp_only_note"]],
        key="lab_scope_box",
        icon=":material/warning:",
    )

    profile: RoofProfile | None = get_roof_profile()
    if profile is None or profile.area_sqft is None or profile.tariff is None:
        empty_state(s["lab_need_profile"], icon=":material/roofing:")
        st.caption(s["footer"])
        return

    roof_label = s["roof_types"].get(profile.roof_type or "", str(profile.roof_type or ""))
    cool_label = s["cooling_options"].get(profile.cooling, profile.cooling)
    st.info(
        s["lab_profile_banner"].format(
            roof_type=roof_label,
            area=profile.area_sqft,
            cooling=cool_label,
            tariff=profile.tariff,
        ),
        icon=":material/home:",
    )

    trust_map = lab_logic.evaluate_all_lab_trust()
    option_names = s["lab_option_names"]

    with card(key="lab_trust_card"):
        section_header(s["lab_trust_title"], icon=":material/fact_check:")
        for spec in LAB_BASELINE_SPECS + LAB_OPTION_SPECS:
            st_item = trust_map[spec.id]
            name = option_names.get(spec.id, spec.id)
            st.markdown(f"**{name}**")
            if st_item.verified:
                badge(s["lab_badge_verified"], icon=":material/verified:", color="green")
            else:
                badge(s["lab_badge_disabled"], icon=":material/block:", color="orange")
                st.caption(_format_disabled_reason(st_item, s))

    verified_baselines = [b.id for b in LAB_BASELINE_SPECS if trust_map[b.id].verified]
    verified_options = [o.id for o in LAB_OPTION_SPECS if trust_map[o.id].verified]

    if not verified_baselines or not verified_options:
        st.warning(s["lab_no_verified_options"], icon=":material/warning:")
        st.caption(s["footer"])
        return

    with card(key="lab_controls_card"):
        section_header(s["lab_controls_title"], icon=":material/tune:")
        baseline_id = st.selectbox(
            s["lab_baseline_label"],
            options=verified_baselines,
            format_func=lambda k: option_names.get(k, k),
            key="lab_baseline_select",
        )
        selected_options = st.multiselect(
            s["lab_options_label"],
            options=verified_options,
            default=verified_options[: min(2, len(verified_options))],
            max_selections=3,
            format_func=lambda k: option_names.get(k, k),
            key="lab_options_select",
        )
        month_choice = st.selectbox(
            s["lab_month_label"],
            options=list(s["lab_months"].keys()),
            format_func=lambda k: s["lab_months"][k],
            key="lab_month_select",
        )
        run_clicked = st.button(
            s["lab_run_btn"],
            type="primary",
            icon=":material/play_arrow:",
            width="stretch",
            key="lab_run_btn",
            disabled=len(selected_options) == 0,
        )

    if not run_clicked:
        st.caption(s["footer"])
        return

    try:
        month_int = None if month_choice == "typical" else int(month_choice)
        weather = lab_logic.fetch_jaipur_period_weather(month_int)
    except Exception as exc:
        error_state(s["lab_weather_error"].format(err=exc))
        st.caption(s["footer"])
        return

    layers_map = sim_layers.load_layers()
    spec_by_id = {sp.id: sp for sp in (LAB_BASELINE_SPECS + LAB_OPTION_SPECS)}
    indoor_temp = 26.0 if profile.cooling == "ac" else 29.0
    inner_bc = InnerBoundaryCondition(mode="constant", air_temp_C=indoor_temp)
    sim_cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)

    base_spec = spec_by_id[baseline_id]
    base_asm = RoofAssembly([layers_map[lid] for lid in base_spec.layer_ids], inner_bc)
    base_res = sim_engine.run_simulation(base_asm, weather, sim_cfg)
    base_metrics = compute_metrics(base_res, degree_hour_base_C=35.0)
    base_peak_in = float(base_metrics["peak_inner_surface_temp_C"])
    error_band_C = lab_logic.compute_blind_temp_error_band()

    st.info(s["lab_comfort_only_note"], icon=":material/thermostat:")
    st.info(s["lab_relative_benefit_note"], icon=":material/compare_arrows:")

    for oid in selected_options:
        sp = spec_by_id[oid]
        asm = RoofAssembly([layers_map[lid] for lid in sp.layer_ids], inner_bc)
        res = sim_engine.run_simulation(asm, weather, sim_cfg)
        met = compute_metrics(res, degree_hour_base_C=35.0)
        diurnal = extract_peak_day_24h(res, weather)

        name = option_names.get(oid, oid)
        peak_drop = base_peak_in - float(met["peak_inner_surface_temp_C"])
        hours_35 = float(met["hours_inner_above_35C"])

        with card(key=f"lab_result_{oid}"):
            section_header(name, icon=":material/roofing:")
            badge(s["lab_badge_verified"], icon=":material/verified:", color="green")

            metric_tile(s["lab_tile_peak_drop"], f"{peak_drop:+.1f} °C", highlight=True)
            metric_tile(s["lab_tile_hours_35"], f"{hours_35:.1f} {s['lab_hours_unit']}")
            st.caption(s["lab_relative_benefit_note"])

            st.plotly_chart(
                _build_24h_temp_figure(name, diurnal, s, error_band_C=error_band_C),
                width="stretch",
                key=f"lab_temp_chart_{oid}",
            )
            if error_band_C is not None:
                st.caption(s["lab_error_band_caption"].format(band=error_band_C))

    st.caption(s["footer"])


render_lab_page()
