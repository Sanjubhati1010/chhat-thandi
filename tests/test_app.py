"""Streamlit AppTest regression checks for the multi-page Chhat Thandi app & design system."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import chromadb
import pytest
from google.genai import errors
import streamlit as st
from streamlit.testing.v1 import AppTest

import llm.client as llm_client
from rag.retrieve import load_settings
from ui.state import PROFILE_SESSION_KEY, RoofProfile


BASE_DIR = Path(__file__).resolve().parent.parent
APP_PATH = str(BASE_DIR / "app.py")


def _is_chroma_ingested() -> bool:
    settings = load_settings()
    chroma_dir = BASE_DIR / settings["chroma"]["persist_directory"]
    if not chroma_dir.exists():
        return False
    try:
        client = chromadb.PersistentClient(path=str(chroma_dir))
        col = client.get_collection(name=settings["chroma"]["collection_name"])
        return col.count() > 0
    except Exception:
        return False


def _open_advisor(at: AppTest) -> AppTest:
    at.run()
    at.switch_page("app_pages/advisor.py").run()
    return at


def _fill_required_fields(
    at: AppTest,
    *,
    area: float = 300.0,
    budget: float = 15000.0,
    bill: float = 1500.0,
    tariff: float = 7.0,
) -> AppTest:
    at.number_input(key="area_input").set_value(area)
    at.number_input(key="budget_input").set_value(budget)
    at.number_input(key="bill_input").set_value(bill)
    at.number_input(key="tariff_input").set_value(tariff)
    return at.run()


def test_navigation_feature_flags_hidden_and_visible(monkeypatch):
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()

    assert len(at.exception) == 0
    nav_titles = [p.title for p in at._page_links] if hasattr(at, "_page_links") else []
    rendered_text = " ".join(
        [m.value for m in at.markdown] + [s.value for s in at.subheader]
    ).lower()
    assert "coming soon" not in rendered_text

    # Always-on pages exist cleanly
    at.switch_page("app_pages/home.py").run()
    assert any("यह टूल कैसे काम करता है" in s.value for s in at.subheader)
    at.switch_page("app_pages/about.py").run()
    assert any("इस प्रोजेक्ट के बारे में" in s.value for s in at.subheader)

    # Live settings.yaml: Evidence is enabled & shown in menu; Lab, Risk, Ask remain hidden
    at.switch_page("app_pages/evidence.py").run()
    assert any("प्रमाण" in s.value for s in at.subheader)

    for disabled_page in (
        "app_pages/lab.py",
        "app_pages/risk.py",
        "app_pages/ask.py",
    ):
        with pytest.raises(Exception):
            at.switch_page(disabled_page)

    # When flags are turned on via load_feature_flags, only enabled pages become navigable
    import ui.state as ui_state

    monkeypatch.setattr(
        ui_state,
        "load_feature_flags",
        lambda *a, **k: {"lab": True, "risk": False, "ask": True, "evidence": False},
    )
    at_flagged = AppTest.from_file(APP_PATH, default_timeout=120)
    at_flagged.run()
    at_flagged.switch_page("app_pages/lab.py").run()
    assert any("लैब" in s.value for s in at_flagged.subheader)
    at_flagged.switch_page("app_pages/ask.py").run()
    assert any("सवाल पूछें" in s.value for s in at_flagged.subheader)
    with pytest.raises(Exception):
        at_flagged.switch_page("app_pages/risk.py")
    assert nav_titles is not None


def test_home_page_and_roof_profile_shared_across_pages(monkeypatch):
    st.cache_data.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च अधिकतम ₹50,000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()

    # Home shows purpose, 3 steps, verified vs estimate panel, and CTA button to Advisor
    assert any("यह टूल कैसे काम करता है" in s.value for s in at.subheader)
    assert any("क्या जांचा हुआ है और क्या अनुमान है" in s.value for s in at.subheader)
    at.button(key="home_start_advisor_btn").click().run()
    assert any("1. आपकी छत" in s.value for s in at.subheader)

    # Submit advisor inputs and verify RoofProfile saved in session_state (zero disk writes)
    at.segmented_control(key="roof_type_input").set_value("tin")
    at.segmented_control(key="dark_input").set_value("yes")
    at.segmented_control(key="cooling_input").set_value("ac")
    _fill_required_fields(at, area=450.0, budget=25000.0, bill=2200.0, tariff=8.0)
    at.button(key="submit_advice_btn").click().run()

    profile = at.session_state[PROFILE_SESSION_KEY]
    assert isinstance(profile, RoofProfile)
    assert profile.roof_type == "tin"
    assert profile.area_sqft == 450.0
    assert profile.budget_rs == 25000.0
    assert profile.monthly_bill_rs == 2200.0
    assert profile.tariff == 8.0
    assert profile.dark is True
    assert profile.cooling == "ac"

    # Read shared RoofProfile from About & Home pages
    at.switch_page("app_pages/about.py").run()
    assert any("450.0 sqft" in m.value for m in at.markdown)
    assert any("NDMA" in m.value and "TARU" in m.value and "LBNL" in m.value for m in at.markdown)
    assert any("Gemini" in m.value for m in at.markdown)

    at.switch_page("app_pages/home.py").run()
    assert any("450" in box.value and "25000" in box.value for box in at.info)


def test_language_toggle_persists_across_page_navigation():
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()

    at.segmented_control(key="lang_toggle").set_value("en").run()
    assert at.title[0].value == "Chhat Thandi"
    assert any("How it works" in s.value for s in at.subheader)

    at.switch_page("app_pages/advisor.py").run()
    assert at.title[0].value == "Chhat Thandi"
    assert any("1. Your roof" in s.value for s in at.subheader)
    assert at.button(key="submit_advice_btn").label == "Get advice"

    at.switch_page("app_pages/about.py").run()
    assert at.title[0].value == "Chhat Thandi"
    assert any("About this project" in s.value for s in at.subheader)
    assert any("Sources and credits" in s.value for s in at.subheader)


def test_app_button_disabled_until_all_required_fields_filled():
    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))

    assert len(at.exception) == 0
    assert at.number_input(key="area_input").value is None
    assert at.number_input(key="budget_input").value is None
    assert at.number_input(key="bill_input").value is None
    assert at.number_input(key="tariff_input").value is None
    assert at.button(key="submit_advice_btn").disabled is True
    assert any("जरूरी जानकारी भरें" in box.value for box in at.info)

    at.number_input(key="area_input").set_value(400.0)
    at.number_input(key="tariff_input").set_value(8.0).run()
    assert at.button(key="submit_advice_btn").disabled is True

    at.number_input(key="budget_input").set_value(20000.0)
    at.number_input(key="bill_input").set_value(2000.0).run()
    assert at.button(key="submit_advice_btn").disabled is False


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_off_topic_shows_no_info_skips_llm_and_renders_safety(monkeypatch):
    called = False

    def _fail_if_llm_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("LLM must not be called for off-topic query")

    monkeypatch.setattr(llm_client.genai, "Client", _fail_if_llm_called)

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    _fill_required_fields(at, area=300.0, budget=15000.0, bill=1500.0, tariff=7.0)
    at.text_input(key="question_input").set_value("bitcoin ka price kya hai").run()
    at.button(key="submit_advice_btn").click().run()

    assert len(at.exception) == 0
    assert called is False
    assert any("इस बारे में मेरे पास जानकारी नहीं है" in box.value for box in at.info)
    assert any("छत का काम किसी अनुभवी कारीगर" in m.value for m in at.markdown)


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_hindi_ac_cards_summary_safety_and_bill_sanity(monkeypatch):
    st.cache_data.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च अधिकतम ₹50,000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    at.segmented_control(key="roof_type_input").set_value("RCC flat")
    at.segmented_control(key="dark_input").set_value("yes")
    at.segmented_control(key="cooling_input").set_value("ac")
    _fill_required_fields(at, area=500.0, budget=30000.0, bill=100.0, tariff=8.0)
    at.button(key="submit_advice_btn").click().run()

    assert len(at.exception) == 0
    assert len(at.dataframe) == 0
    assert any("आपके दिए आंकड़े मेल नहीं खा रहे" in w.value for w in at.warning)
    assert any("कुल 16 विकल्पों में से:" in m.value for m in at.markdown)
    assert any("बजट में आ सकते हैं" in s.value for s in at.subheader)
    assert any("AI की व्याख्या" in s.value for s in at.subheader)
    assert any("बजट से बाहर" in e.label for e in at.expander)
    assert any("स्रोत और सीमाएं" in e.label for e in at.expander)
    assert any("छत का काम किसी अनुभवी कारीगर" in m.value for m in at.markdown)


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_english_mode_tin_heavy_cards(monkeypatch):
    st.cache_data.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च अधिकतम ₹30,000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    at.segmented_control(key="lang_toggle").set_value("en").run()

    assert any("1. Your roof" in s.value for s in at.subheader)
    assert any("2. Electricity and budget" in s.value for s in at.subheader)
    assert at.button(key="submit_advice_btn").label == "Get advice"

    at.segmented_control(key="roof_type_input").set_value("tin")
    at.segmented_control(key="cooling_input").set_value("ac")
    _fill_required_fields(at, area=300.0, budget=100000.0, bill=2000.0, tariff=8.0)
    at.button(key="submit_advice_btn").click().run()

    assert len(at.exception) == 0
    assert any("Important safety warnings" in s.value for s in at.subheader)
    assert any("Heavy options - structural check required (8)" in e.label for e in at.expander)
    assert any("Sources and limitations" in e.label for e in at.expander)


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_retry_button_with_cooldown_and_recovery(monkeypatch):
    st.cache_data.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    clock = {"now": 100.0}
    monkeypatch.setattr("time.monotonic", lambda: clock["now"])

    fail_mode = {"fail": True}
    call_count = {"n": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            call_count["n"] += 1
            if fail_mode["fail"]:
                raise errors.APIError(503, {"error": {"message": "Unavailable"}})
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च अधिकतम ₹42,000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    _fill_required_fields(at, area=420.0, budget=15000.0, bill=1500.0, tariff=7.0)
    at.button(key="submit_advice_btn").click().run()

    assert any("AI की व्याख्या अभी उपलब्ध नहीं है" in w.value for w in at.warning)
    retry_btn = [b for b in at.button if b.key == "retry_explain_btn"]
    assert len(retry_btn) == 1
    calls_before_cooldown = call_count["n"]

    clock["now"] = 104.0
    retry_btn[0].click().run()
    assert call_count["n"] == calls_before_cooldown
    assert any("सेकंड बाद फिर कोशिश करें" in i.value for i in at.info)

    clock["now"] = 112.0
    fail_mode["fail"] = False
    retry_btn = [b for b in at.button if b.key == "retry_explain_btn"]
    retry_btn[0].click().run()
    assert call_count["n"] == calls_before_cooldown + 1
    assert any("कूल रूफ पेंट: खर्च अधिकतम ₹42,000" in m.value for m in at.markdown)


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_anchored_question_llm_429_shows_unavailable_msg_and_keeps_cards_safety(monkeypatch):
    st.cache_data.clear()
    llm_client._SCOPE_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    def _fail_429(*args, **kwargs):
        raise errors.APIError(429, {"error": {"message": "Rate limited"}})

    monkeypatch.setattr(
        llm_client.genai,
        "Client",
        lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=_fail_429)),
    )

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    _fill_required_fields(at, area=300.0, budget=15000.0, bill=1500.0, tariff=7.0)
    at.text_input(key="question_input").set_value("छत पर पानी की टंकी का रेट").run()
    at.button(key="submit_advice_btn").click().run()

    assert len(at.exception) == 0
    assert any(
        "अभी इस सवाल की जांच नहीं हो पा रही, कृपया थोड़ी देर बाद कोशिश करें" in w.value
        for w in at.warning
    )
    assert not any("इस बारे में मेरे पास जानकारी नहीं है" in box.value for box in at.info)
    assert any("कुल 16 विकल्पों में से:" in m.value for m in at.markdown)
    assert any("स्रोत और सीमाएं" in e.label for e in at.expander)
    assert any("छत का काम किसी अनुभवी कारीगर" in m.value for m in at.markdown)
    assert "छत पर पानी की टंकी का रेट" not in llm_client._SCOPE_CACHE


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_alias_match_on_llm_429_stays_accepted_with_notice(monkeypatch):
    st.cache_data.clear()
    llm_client._SCOPE_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    def _fail_429(*args, **kwargs):
        raise errors.APIError(429, {"error": {"message": "Rate limited"}})

    monkeypatch.setattr(
        llm_client.genai,
        "Client",
        lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=_fail_429)),
    )

    at = _open_advisor(AppTest.from_file(APP_PATH, default_timeout=120))
    _fill_required_fields(at, area=310.0, budget=15000.0, bill=1500.0, tariff=7.0)
    at.text_input(key="question_input").set_value("mud phuska ka kharcha").run()
    at.button(key="submit_advice_btn").click().run()

    assert len(at.exception) == 0
    assert any("यह जवाब सिर्फ नाम के मिलान पर आधारित है" in box.value for box in at.info)
    assert any("स्रोत: Cool-Roof-Handbook.pdf" in m.value for m in at.markdown)
