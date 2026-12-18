"""Streamlit AppTest regression checks for app.py."""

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


def test_app_button_disabled_until_tariff_filled():
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()

    assert len(at.exception) == 0
    assert at.button[0].disabled is True

    at.number_input[3].set_value(7.0).run()
    assert at.button[0].disabled is False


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

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.number_input[3].set_value(7.0).run()
    at.text_input[0].set_value("bitcoin ka price kya hai").run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert called is False
    assert any("इस बारे में मेरे पास जानकारी नहीं है" in box.value for box in at.info)
    assert any(
        "छत का काम किसी अनुभवी कारीगर की देखरेख में कराएं" in box.value
        for box in at.warning
    )


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_app_valid_query_renders_scope_sources_and_bill_sanity(monkeypatch):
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
    at.selectbox[0].set_value(("tin", "टिन की छत (tin)")).run()
    at.number_input[0].set_value(500.0).run()  # area
    at.number_input[2].set_value(100.0).run()  # tiny monthly bill -> triggers sanity warning
    at.number_input[3].set_value(8.0).run()    # tariff
    at.radio[2].set_value(("ac", "एसी (AC)")).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert len(at.dataframe) >= 2
    assert any(
        "यह टूल जलवायु क्षेत्र और छत के प्रकार के अनुसार विकल्प छांटता नहीं है" in c.value
        for c in at.caption
    )
    assert any(
        "आपके दिए आंकड़े मेल नहीं खा रहे, कृपया बिल और रेट दोबारा जांचें" in w.value
        for w in at.warning
    )
    assert any("📚 डेटा स्रोत" in e.label for e in at.expander)
    assert any(
        "छत का काम किसी अनुभवी कारीगर की देखरेख में कराएं" in w.value
        for w in at.warning
    )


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

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.number_input[0].set_value(420.0).run()  # unique area so cache misses
    at.number_input[3].set_value(7.0).run()
    at.button[0].click().run()

    # Failed initially -> shows AI unavailable + retry button
    assert any("AI की व्याख्या अभी उपलब्ध नहीं है" in w.value for w in at.warning)
    retry_btn = [b for b in at.button if b.key == "retry_explain_btn"]
    assert len(retry_btn) == 1
    calls_before_cooldown = call_count["n"]

    # Click within 10s cooldown -> blocked, zero new API calls
    clock["now"] = 104.0
    retry_btn[0].click().run()
    assert call_count["n"] == calls_before_cooldown
    assert any("सेकंड बाद फिर कोशिश करें" in i.value for i in at.info)

    # Advance past 10s and let API recover -> retries only explanation and succeeds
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
def test_app_anchored_question_llm_429_shows_unavailable_msg_and_keeps_table_safety(monkeypatch):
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

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.number_input[3].set_value(7.0).run()
    at.text_input[0].set_value("छत पर पानी की टंकी का रेट").run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert any(
        "अभी इस सवाल की जांच नहीं हो पा रही, कृपया थोड़ी देर बाद कोशिश करें" in w.value
        for w in at.warning
    )
    assert not any("इस बारे में मेरे पास जानकारी नहीं है" in box.value for box in at.info)
    assert len(at.dataframe) >= 1
    assert any("📚 डेटा स्रोत" in e.label for e in at.expander)
    assert any(
        "छत का काम किसी अनुभवी कारीगर की देखरेख में कराएं" in w.value
        for w in at.warning
    )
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

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.number_input[0].set_value(310.0).run()
    at.number_input[3].set_value(7.0).run()
    at.text_input[0].set_value("mud phuska ka kharcha").run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert any(
        "यह जवाब सिर्फ नाम के मिलान पर आधारित है" in box.value
        for box in at.info
    )
    assert any(
        "स्रोत: Cool-Roof-Handbook.pdf" in m.value
        for m in at.markdown
    )
