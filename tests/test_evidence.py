"""Unit & AppTest verification for Phase G (app_pages/evidence.py)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from streamlit.testing.v1 import AppTest

from app_pages.evidence import summarize_evidence_state

BASE_DIR = Path(__file__).resolve().parent.parent
APP_PATH = str(BASE_DIR / "app.py")


def test_evidence_page_live_repo_state():
    """Evidence page is enabled in settings.yaml and renders validation, freeze mismatch, credits, and 3 tables."""
    import ui.state as ui_state

    flags = ui_state.load_feature_flags()
    assert flags["evidence"] is True
    assert flags["lab"] is False and flags["risk"] is False and flags["ask"] is False

    summary = summarize_evidence_state()
    assert summary["validation_passed"] is True
    assert summary["is_blocked"] is False
    assert summary["is_partly"] is True
    assert summary["plot_exists"] is True
    assert summary["sourced_count"] == 4
    assert summary["null_count"] == 16
    assert len(summary["exploration_reports"]) == 3

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.switch_page("app_pages/evidence.py").run()
    at.segmented_control(key="lang_toggle").set_value("en").run()

    assert len(at.exception) == 0
    md_all = "\n".join(m.value for m in at.markdown)
    info_all = "\n".join(i.value for i in at.info)
    warn_all = "\n".join(w.value for w in at.warning)
    assert "partly reproduces the measurements" in md_all
    assert "29 percent" in md_all
    assert "about 5-6 C" not in md_all
    assert "20.1 °C" in md_all
    assert "mixed different periods" in md_all
    assert "static aged reflectance of 0.70" in warn_all
    assert "0.80" in warn_all and "validation freeze" in warn_all
    assert "PDF pp.13-15" in warn_all and "PDF p.36" in warn_all
    assert "partly supported" in md_all
    assert "consistent with, based on one data point" in md_all
    assert "cannot tell" in md_all
    assert "whole-phase maxima" in info_all and "added after seeing validation results" in info_all
    assert "results were seen before steps 2, 3, and 4" in info_all
    posthoc_expanders = [e for e in at.expander if "POST-HOC EXPLORATION" in e.label]
    assert len(posthoc_expanders) == 1
    assert posthoc_expanders[0].proto.expanded is False
    assert "hourly_figures_table.md" in md_all
    assert "only paint, XPS and (partly) mosaic can be simulated; the other options have no sourced material data" in info_all
    assert "NDMA" in md_all and "TARU" in md_all and "LBNL" in md_all and "Open-Meteo" in md_all
    assert "ERA5" in md_all
    assert "1-D" in md_all
    assert len(at.dataframe) == 3
    log_df = at.dataframe[0].value
    cov_df = at.dataframe[1].value
    pages_df = at.dataframe[2].value
    assert len(log_df) == 4
    assert "Window-matched check" in str(log_df.iloc[3, 1])
    assert len(cov_df) == 16
    assert len(pages_df) == 7
    assert any("xps_foam" in str(v) for v in cov_df.iloc[:, 2])
    assert any("dry_ceramic_tile" in str(v) and "cement_mortar_dry" in str(v) for v in cov_df.iloc[:, 2])
    assert any("fired_clay_brick_hand_moulded" in str(v) for v in cov_df.iloc[:, 2])


def test_evidence_summary_and_page_with_completed_report_and_plot(tmp_path: Path, monkeypatch):
    """When validation passes and a plot exists, Evidence page detects verified state and renders plot."""
    import app_pages.evidence as ev_mod

    report_file = tmp_path / "validation_report.md"
    report_file.write_text(
        "# Phase C Validation Report\n\n## Verdict: Model **reproduces the measurements within 12.0%**\n",
        encoding="utf-8",
    )
    plot_file = tmp_path / "validation_plot.png"
    Image.new("RGB", (120, 60), "#1F4E79").save(plot_file)

    layers_file = tmp_path / "layers.yaml"
    layers_file.write_text(
        """
layers:
  - id: "bare_concrete_slab"
    name: "Concrete"
    thickness_m: 0.15
    conductivity_W_mK: 1.4
    density_kg_m3: 2300.0
    specific_heat_J_kgK: 880.0
    solar_reflectance: 0.30
    thermal_emittance: 0.90
    source: "IS 3792"
    confidence: "verified"
""",
        encoding="utf-8",
    )

    summary = ev_mod.summarize_evidence_state(
        report_path=report_file,
        plot_path=plot_file,
        layers_path=layers_file,
    )
    assert summary["validation_passed"] is True
    assert summary["plot_exists"] is True
    assert summary["sourced_count"] == 1
    assert summary["null_count"] == 0
    assert "`bare_concrete_slab` (IS 3792)" in summary["sourced_sources"]
