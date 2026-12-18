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
from ui.components import badge, card, empty_state, error_state, metric_tile, section_header
import ui.lab_logic as lab_logic
from ui.lab_logic import (
    LAB_BASELINE_SPECS,
    LAB_OPTION_SPECS,
    TrustStatus,
    compute_ac_physics_vs_lbnl,
    extract_peak_day_24h,
)
from ui.state import LANG_SESSION_KEY, RoofProfile, get_roof_profile, is_feature_enabled
from ui.strings import STRINGS, get_strings
from ui.theme import COLORS


def _format_inr(amount: float) -> str:
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        int_str = str(int(rounded))
        dec_str = ""
    else:
        int_part, dec_str = f"{rounded:.2f}".split(".")
        int_str = int_part
        dec_str = "." + dec_str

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
    return f"₹{grouped}{dec_str}"


def _format_disabled_reason(status: TrustStatus, s: dict[str, Any]) -> str:
    reasons: list[str] = []
    if status.missing_properties:
        preview = ", ".join(status.missing_properties[:4])
        if len(status.missing_properties) > 4:
            preview += f" (+{len(status.missing_properties) - 4})"
        reasons.append(s["lab_reason_missing_props"].format(props=preview))
    if status.unsourced_layers:
        reasons.append(s["lab_reason_unsourced"].format(layers=", ".join(status.unsourced_layers)))
    if not status.validation_passed:
        reasons.append(s["lab_reason_validation"].format(verdict=status.validation_verdict))
    return s["lab_disabled_reason"].format(reason="; ".join(reasons))


def _build_24h_temp_figure(
    option_label: str,
    diurnal: dict[str, list[float]],
    s: dict[str, Any],
) -> go.Figure:
    fig = go.Figure()
    hours = diurnal["hour"]
    fig.add_trace(
        go.Scatter(
            x=hours,
            y=diurnal["outer_surface_C"],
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
        height=290,
        margin=dict(l=36, r=12, t=54, b=36),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0),
    )
    return fig


def _build_flux_bar_figure(
    labels: list[str],
    peak_flux_vals: list[float],
    s: dict[str, Any],
) -> go.Figure:
    colors = [COLORS["text_body"]] + [COLORS["primary"]] * max(0, len(labels) - 1)
    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=peak_flux_vals,
                marker_color=colors[: len(labels)],
                text=[f"{v:.1f}" for v in peak_flux_vals],
                textposition="auto",
            )
        ]
    )
    fig.update_layout(
        title=s["lab_chart_flux_title"],
        yaxis_title=s["lab_axis_flux"],
        template="plotly_white",
        height=270,
        margin=dict(l=36, r=12, t=46, b=40),
    )
    return fig


def render_lab_page() -> None:
    if not is_feature_enabled("lab"):
        st.stop()

    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    section_header(s["lab_title"], icon=":material/science:", caption=s["lab_subtitle"])

    profile: RoofProfile | None = get_roof_profile()
    if profile is None or profile.area_sqft is None or profile.tariff is None:
        empty_state(s["lab_need_profile"], icon=":material/roofing:")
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
        return

    try:
        month_int = None if month_choice == "typical" else int(month_choice)
        weather = lab_logic.fetch_jaipur_period_weather(month_int)
    except Exception as exc:
        error_state(s["lab_weather_error"].format(err=exc))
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
    base_peak_flux = float(max(base_metrics["hourly_heat_flux_in_W_m2"]))
    base_peak_in = float(base_metrics["peak_inner_surface_temp_C"])
    base_gain = float(base_metrics["roof_heat_gain_kWh_m2_day"])

    flux_labels = [option_names.get(baseline_id, baseline_id)]
    flux_values = [base_peak_flux]
    opt_outputs: list[tuple[str, dict[str, Any], dict[str, list[float]], dict[str, Any]]] = []

    for oid in selected_options:
        sp = spec_by_id[oid]
        asm = RoofAssembly([layers_map[lid] for lid in sp.layer_ids], inner_bc)
        res = sim_engine.run_simulation(asm, weather, sim_cfg)
        met = compute_metrics(res, degree_hour_base_C=35.0)
        diurnal = extract_peak_day_24h(res, weather)
        econ = compute_ac_physics_vs_lbnl(
            option_id=sp.calc_option_id or oid,
            baseline_heat_gain_kwh_m2_day=base_gain,
            option_heat_gain_kwh_m2_day=float(met["roof_heat_gain_kWh_m2_day"]),
            roof_area_sqft=float(profile.area_sqft),
            tariff_rs_per_kwh=float(profile.tariff),
            cooling=profile.cooling,
            roof_is_dark=profile.dark,
            insulated=profile.insulated,
            roof_type=profile.roof_type or "RCC flat",
            budget_rs=float(profile.budget_rs or 0.0),
            monthly_bill_rs=float(profile.monthly_bill_rs or 0.0),
        )
        flux_labels.append(option_names.get(oid, oid))
        flux_values.append(float(max(met["hourly_heat_flux_in_W_m2"])))
        opt_outputs.append((oid, met, diurnal, econ))

    if profile.cooling in ("fan", "cooler"):
        st.info(s["lab_comfort_only_note"], icon=":material/thermostat:")

    st.plotly_chart(
        _build_flux_bar_figure(flux_labels, flux_values, s),
        width="stretch",
        key="lab_flux_chart",
    )

    for oid, met, diurnal, econ in opt_outputs:
        name = option_names.get(oid, oid)
        peak_drop = base_peak_in - float(met["peak_inner_surface_temp_C"])
        hours_35 = float(met["hours_inner_above_35C"])
        heat_gain = float(met["roof_heat_gain_kWh_m2_day"])

        with card(key=f"lab_result_{oid}"):
            section_header(name, icon=":material/roofing:")
            badge(s["lab_badge_verified"], icon=":material/verified:", color="green")

            metric_tile(s["lab_tile_peak_drop"], f"{peak_drop:+.1f} °C", highlight=True)
            metric_tile(s["lab_tile_hours_35"], f"{hours_35:.1f} {s['lab_hours_unit']}")
            metric_tile(s["lab_tile_heat_gain"], f"{heat_gain:.2f} kWh/m²/day")

            st.plotly_chart(
                _build_24h_temp_figure(name, diurnal, s),
                width="stretch",
                key=f"lab_temp_chart_{oid}",
            )

            if econ["show_rupees"]:
                section_header(s["lab_ac_section_title"], icon=":material/bolt:")
                col_phys, col_lbnl = st.columns(2)
                phys = econ["physics_ac_estimate"]
                with col_phys:
                    with card(key=f"lab_ac_phys_{oid}"):
                        st.markdown(
                            f"**{s['lab_ac_physics_title'].format(cop_min=phys['cop_min'], cop_max=phys['cop_max'])}**"
                        )
                        badge(s["lab_ac_assumption_tag"], icon=":material/science:", color="orange")
                        st.markdown(
                            s["lab_ac_physics_body"].format(
                                kwh_min=phys["daily_kwh_min"],
                                kwh_max=phys["daily_kwh_max"],
                                rs_min=_format_inr(phys["daily_rs_min"]),
                                rs_max=_format_inr(phys["daily_rs_max"]),
                                tariff=profile.tariff,
                            )
                        )
                with col_lbnl:
                    with card(key=f"lab_ac_lbnl_{oid}"):
                        st.markdown(f"**{s['lab_ac_lbnl_title']}**")
                        lbnl = econ["lbnl_study_estimate"]
                        if isinstance(lbnl, dict):
                            badge(s["estimate_word"], icon=":material/menu_book:", color="blue")
                            st.markdown(
                                f"**{_format_inr(lbnl['min'])} - {_format_inr(lbnl['max'])}** / {s['per_year']}"
                            )
                        else:
                            empty_state(s["lab_ac_lbnl_unavailable"], icon=":material/info:")

    st.caption(s["footer"])


render_lab_page()
