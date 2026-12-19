"""Feature-gated Evidence, Validation, Data Sources & Limits page (app_pages/evidence.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from sim.layers import DEFAULT_LAYERS_PATH, REQUIRED_OUTER_SURFACE_PROPERTIES, REQUIRED_THERMAL_PROPERTIES, load_layers
from ui.components import badge, card, empty_state, section_header, warning_callout
from ui.lab_logic import DEFAULT_VALIDATION_REPORT_PATH, parse_validation_verdict
import ui.state as ui_state
from ui.state import LANG_SESSION_KEY
from ui.strings import get_strings

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_VALIDATION_PLOT_PATH = BASE_DIR / "reports" / "validation_plot.png"


def summarize_evidence_state(
    *,
    report_path: Path = DEFAULT_VALIDATION_REPORT_PATH,
    plot_path: Path = DEFAULT_VALIDATION_PLOT_PATH,
    layers_path: Path = DEFAULT_LAYERS_PATH,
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

    layers_map = load_layers(layers_path)
    sourced_sources: list[str] = []
    null_layers: list[str] = []

    for lid, layer in layers_map.items():
        if layer.optical_only:
            has_null = any(getattr(layer, p) is None for p in REQUIRED_OUTER_SURFACE_PROPERTIES)
        elif layer.thermal_resistance_m2K_W is not None:
            has_null = False
        else:
            has_null = any(getattr(layer, p) is None for p in REQUIRED_THERMAL_PROPERTIES)
        src_ok = bool(layer.source and layer.source.strip())
        conf = (layer.confidence or "").strip().lower()
        if not has_null and src_ok and conf not in ("", "unverified", "demo"):
            sourced_sources.append(f"`{lid}` ({layer.source})")
        else:
            null_layers.append(lid)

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

        if ev["report_md"]:
            st.markdown(ev["report_md"])
        else:
            empty_state(ev["verdict_text"])

        if ev["plot_exists"]:
            st.image(str(ev["plot_path"]), caption=s["evidence_plot_caption"])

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
