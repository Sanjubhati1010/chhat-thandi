"""Feature-gated Evidence, Validation, Data Sources & Limits page (app_pages/evidence.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
import yaml

from sim.layers import (
    DEFAULT_LAYERS_PATH,
    DEFAULT_MATERIALS_LIBRARY_PATH,
    REQUIRED_OUTER_SURFACE_PROPERTIES,
    REQUIRED_THERMAL_PROPERTIES,
    load_layers,
)
from ui.components import badge, card, empty_state, section_header, warning_callout
from ui.lab_logic import DEFAULT_VALIDATION_REPORT_PATH, parse_validation_verdict
import ui.state as ui_state
from ui.state import LANG_SESSION_KEY
from ui.strings import get_strings

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_VALIDATION_PLOT_PATH = BASE_DIR / "reports" / "validation_plot.png"
DEFAULT_MATERIALS_YAML_PATH = BASE_DIR / "config" / "materials.yaml"


def build_material_coverage_rows(
    layers_map: dict[str, Any],
    *,
    materials_path: Path = DEFAULT_MATERIALS_YAML_PATH,
) -> list[dict[str, str]]:
    """Build per-option table rows (option, layers, sourced, missing) from materials.yaml + layers.yaml."""
    if not materials_path.exists():
        return []
    payload = yaml.safe_load(materials_path.read_text(encoding="utf-8")) or {}
    options = payload.get("options") or []
    rows: list[dict[str, str]] = []

    for opt in options:
        oid = str(opt.get("id", ""))
        oname = str(opt.get("name", oid))
        layer = layers_map.get(oid)

        if layer is None:
            rows.append(
                {
                    "option": f"{oname} ({oid})",
                    "layers": oid,
                    "sourced": "None",
                    "missing": f"{oid} (not defined in layers.yaml)",
                }
            )
            continue

        if layer.components:
            layer_names = " + ".join(c.material_id or c.id for c in layer.components)
            sourced_parts: list[str] = []
            missing_parts: list[str] = []
            for comp in layer.components:
                comp_name = comp.material_id or comp.id
                conf = (comp.confidence or "").strip().lower()
                is_proxy = bool(comp.is_proxy) or ("proxy" in conf)
                thermal_ok = all(
                    getattr(comp, p) is not None
                    for p in ("conductivity_W_mK", "density_kg_m3", "specific_heat_J_kgK")
                )
                if thermal_ok and comp.source and not is_proxy and conf not in ("", "unverified", "partial"):
                    sourced_parts.append(f"{comp_name} ({comp.source})")
                    if comp.thickness_m is None:
                        missing_parts.append(f"{comp_name}.thickness_m (user_input)")
                else:
                    missing_parts.append(f"{comp.id} (all properties null)")
            if layer.solar_reflectance is None or layer.thermal_emittance is None:
                missing_parts.append("outer solar_reflectance, thermal_emittance")
            sourced_str = "; ".join(sourced_parts) if sourced_parts else "None"
            missing_str = "; ".join(missing_parts) if missing_parts else "None"
        else:
            layer_label = layer.material_id or layer.id
            if oid == "cool_roof_paint" and "white_cool_coating" in layers_map:
                wcc = layers_map["white_cool_coating"]
                layer_names = f"{oid} (optical twin: white_cool_coating)"
                sourced_str = f"white_cool_coating optical_only ({wcc.source})"
                missing_str = f"{oid} thermal film & optical entry (k, rho, cp, thickness_m null)"
            else:
                layer_names = layer_label
                conf = (layer.confidence or "").strip().lower()
                is_proxy = bool(layer.is_proxy) or ("proxy" in conf)
                thermal_ok = all(
                    getattr(layer, p) is not None
                    for p in ("conductivity_W_mK", "density_kg_m3", "specific_heat_J_kgK")
                )
                if thermal_ok and layer.source and not is_proxy and conf not in ("", "unverified", "partial"):
                    sourced_str = f"{layer_label} ({layer.source})"
                    miss_list: list[str] = []
                    if layer.thickness_m is None:
                        miss_list.append("thickness_m (user_input)")
                    if layer.solar_reflectance is None or layer.thermal_emittance is None:
                        miss_list.append("solar_reflectance, thermal_emittance")
                    missing_str = "; ".join(miss_list) if miss_list else "None"
                else:
                    sourced_str = "None"
                    missing_str = f"{oid} (all properties null; thickness_m user_input)"

        rows.append(
            {
                "option": f"{oname} ({oid})",
                "layers": layer_names,
                "sourced": sourced_str,
                "missing": missing_str,
            }
        )
    return rows


def summarize_evidence_state(
    *,
    report_path: Path = DEFAULT_VALIDATION_REPORT_PATH,
    plot_path: Path = DEFAULT_VALIDATION_PLOT_PATH,
    layers_path: Path = DEFAULT_LAYERS_PATH,
    library_path: Path = DEFAULT_MATERIALS_LIBRARY_PATH,
    materials_path: Path = DEFAULT_MATERIALS_YAML_PATH,
) -> dict[str, Any]:
    """Read live validation report, plot, exploration_*.md files, and layers.yaml sourcing status."""
    val_passed, verdict_text = parse_validation_verdict(report_path)
    report_md = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    reports_dir = report_path.parent
    exploration_reports: list[dict[str, str]] = []
    if reports_dir.exists():
        posthoc_files = sorted(reports_dir.glob("exploration_*.md"))
        hourly_path = reports_dir / "hourly_figures_table.md"
        if hourly_path.exists():
            posthoc_files.append(hourly_path)
        for exp_path in posthoc_files:
            exploration_reports.append(
                {"filename": exp_path.name, "content": exp_path.read_text(encoding="utf-8")}
            )

    layers_map = load_layers(layers_path, library_path=library_path)
    sourced_sources: list[str] = []
    null_layers: list[str] = []

    for lid, layer in layers_map.items():
        if layer.components:
            has_null = True
        elif layer.optical_only:
            has_null = any(getattr(layer, p) is None for p in REQUIRED_OUTER_SURFACE_PROPERTIES)
        elif layer.thermal_resistance_m2K_W is not None:
            has_null = False
        else:
            has_null = any(getattr(layer, p) is None for p in REQUIRED_THERMAL_PROPERTIES)
        src_ok = bool(layer.source and layer.source.strip())
        conf = (layer.confidence or "").strip().lower()
        is_proxy = bool(layer.is_proxy) or ("proxy" in conf)
        if not has_null and src_ok and not is_proxy and conf not in ("", "unverified", "demo", "partial"):
            sourced_sources.append(f"`{lid}` ({layer.source})")
        else:
            null_layers.append(lid)

    material_coverage_rows = build_material_coverage_rows(
        layers_map,
        materials_path=materials_path,
    )

    verdict_low = verdict_text.lower()
    return {
        "validation_passed": val_passed,
        "verdict_text": verdict_text,
        "is_blocked": "blocked" in verdict_low or "missing" in verdict_low,
        "is_partly": "partly" in verdict_low,
        "is_does_not": "does not" in verdict_low,
        "report_md": report_md,
        "exploration_reports": exploration_reports,
        "plot_exists": plot_path.exists(),
        "plot_path": plot_path,
        "total_layers": len(layers_map),
        "sourced_count": len(sourced_sources),
        "null_count": len(null_layers),
        "sourced_sources": sourced_sources,
        "material_coverage_rows": material_coverage_rows,
    }


def render_evidence_page(
    *,
    report_path: Path = DEFAULT_VALIDATION_REPORT_PATH,
    plot_path: Path = DEFAULT_VALIDATION_PLOT_PATH,
    layers_path: Path = DEFAULT_LAYERS_PATH,
) -> None:
    if not ui_state.is_feature_enabled("evidence"):
        st.stop()

    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    section_header(s["evidence_title"], icon=":material/fact_check:", caption=s["evidence_subtitle"])

    ev = summarize_evidence_state(
        report_path=report_path,
        plot_path=plot_path,
        layers_path=layers_path,
    )

    with card(key="evidence_validation_card"):
        section_header(s["evidence_val_title"], icon=":material/science:")
        if ev["is_blocked"]:
            badge(s["evidence_badge_blocked"], icon=":material/block:", color="orange")
        elif ev["is_partly"]:
            badge(s["evidence_badge_partly"], icon=":material/warning:", color="orange")
        elif ev["validation_passed"]:
            badge(s["evidence_badge_pass"], icon=":material/verified:", color="green")
        else:
            badge(s["evidence_badge_failed"], icon=":material/error:", color="red")

        st.markdown(f"**{ev['verdict_text']}**")
        st.info(s["evidence_predeclared_note"], icon=":material/flag:")

        if not ev["is_blocked"]:
            warning_callout(
                s["evidence_main_weakness_title"],
                [s["evidence_main_weakness_body"]],
                key="evidence_weakness_box",
                icon=":material/warning:",
            )
            st.markdown(f"**{s['evidence_hypotheses_title']}**")
            st.markdown("\n".join(f"- {h}" for h in s["evidence_hypotheses_items"]))
            st.warning(s["evidence_freeze_mismatch_note"], icon=":material/lock:")

        if ev["report_md"]:
            st.markdown(ev["report_md"])
        else:
            empty_state(ev["verdict_text"])

        if ev["plot_exists"]:
            st.image(str(ev["plot_path"]), caption=s["evidence_plot_caption"])

    with card(key="evidence_log_card"):
        section_header(s["evidence_log_title"], icon=":material/history:")
        st.info(s["evidence_log_disclosure"], icon=":material/visibility:")
        log_df = pd.DataFrame(
            s["evidence_log_rows"],
            columns=list(s["evidence_log_cols"]),
        )
        st.dataframe(log_df, width="stretch", hide_index=True)

    if ev["exploration_reports"]:
        with st.expander(
            s["evidence_posthoc_expander"],
            icon=":material/science:",
            expanded=False,
        ):
            for exp in ev["exploration_reports"]:
                st.markdown(f"### {exp['filename']}")
                st.markdown(exp["content"])

    with card(key="evidence_sources_card"):
        section_header(s["evidence_sources_title"], icon=":material/menu_book:")
        st.markdown("\n".join(f"- {item}" for item in s["about_sources_items"]))
        st.markdown(
            "- **NDMA / `config/materials.yaml`:** 16 cool-roof cost, lifespan, safety, and qualitative effectiveness entries."
        )
        st.markdown(
            f"- **{s['evidence_layers_summary'].format(sourced=ev['sourced_count'], total=ev['total_layers'], null_count=ev['null_count'])}**"
        )
        if ev["sourced_sources"]:
            st.markdown("\n".join(f"  - {item}" for item in ev["sourced_sources"]))

    with card(key="evidence_coverage_card"):
        section_header(s["evidence_coverage_title"], icon=":material/layers:")
        st.info(s["evidence_coverage_note"], icon=":material/info:")
        if ev["material_coverage_rows"]:
            cov_cols = s["evidence_coverage_cols"]
            cov_df = pd.DataFrame(
                [
                    (r["option"], r["layers"], r["sourced"], r["missing"])
                    for r in ev["material_coverage_rows"]
                ],
                columns=list(cov_cols),
            )
            st.dataframe(cov_df, width="stretch", hide_index=True)

    with card(key="evidence_does_card"):
        section_header(s["evidence_does_title"], icon=":material/check_circle:")
        st.markdown("\n".join(f"- {item}" for item in s["evidence_does_items"]))

    warning_callout(
        s["evidence_does_not_title"],
        s["evidence_does_not_items"],
        key="evidence_does_not_box",
        icon=":material/rule:",
    )

    with card(key="evidence_pages_status_card"):
        section_header(s["evidence_pages_title"], icon=":material/table_chart:")
        cols = s["evidence_page_cols"]
        df = pd.DataFrame(s["evidence_page_rows"], columns=list(cols))
        st.dataframe(df, width="stretch", hide_index=True)

    st.caption(s["footer"])


render_evidence_page()
