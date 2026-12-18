"""Unit & AppTest verification for Phase F Gemini function-calling agent (llm/agent.py + app_pages/ask.py)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import streamlit as st
from google.genai import errors
from streamlit.testing.v1 import AppTest

import llm.agent as agent_mod
from ui.state import PROFILE_SESSION_KEY, RoofProfile

BASE_DIR = Path(__file__).resolve().parent.parent
APP_PATH = str(BASE_DIR / "app.py")


def _fake_fc(name: str, args: dict | None = None):
    return SimpleNamespace(name=name, args=args or {})


def _fake_response(*, text: str = "", function_calls: list | None = None):
    fcs = function_calls or []
    parts = [SimpleNamespace(function_call=fc) for fc in fcs]
    cand = SimpleNamespace(content=SimpleNamespace(role="model", parts=parts))
    return SimpleNamespace(text=text, function_calls=fcs, candidates=[cand])


def test_agent_off_topic_refusal_never_calls_gemini(monkeypatch):
    """Off-topic questions fail the retrieval gate cleanly without invoking the Gemini agent."""
    agent_mod._AGENT_CACHE.clear()
    called = {"n": 0}

    def _fail_client(*args, **kwargs):
        called["n"] += 1
        raise AssertionError("Gemini agent client must not be called for off-topic questions")

    monkeypatch.setattr(agent_mod, "rag_retrieve", lambda q, doc_type=None: {"no_relevant_result": True, "results": []})
    monkeypatch.setattr(agent_mod.genai, "Client", _fail_client)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-xyz")

    res = agent_mod.run_agent("bitcoin ka price kya hai", use_cache=False)
    assert res.status == "out_of_scope"
    assert res.answer == "इस बारे में मेरे पास जानकारी नहीं है"
    assert called["n"] == 0


def test_agent_rejects_hallucinated_number_and_uses_deterministic_fallback(monkeypatch):
    """A final answer containing any number absent from tool outputs triggers retry + deterministic fallback."""
    agent_mod._AGENT_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-xyz")
    monkeypatch.setattr(
        agent_mod,
        "rag_retrieve",
        lambda q, doc_type=None: {
            "no_relevant_result": False,
            "results": [
                {
                    "id": "handbook_cool_roof_paint",
                    "option_id": "cool_roof_paint",
                    "source_file": "Cool-Roof-Handbook.pdf",
                    "printed_page": 10,
                    "score": 0.85,
                    "text": "Cool roof paint lasts 3-5 years and costs under Rs 100/sqft.",
                }
            ],
        },
    )

    turn = {"i": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            turn["i"] += 1
            if turn["i"] == 1:
                return _fake_response(function_calls=[_fake_fc("validation_status", {})])
            # Turns 2 and 3 keep hallucinating ungrounded numbers (e.g. 9876 / 45%)
            return _fake_response(
                text="इस पर खर्च ₹9876 आएगा और 45% बचत होगी (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(agent_mod.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = agent_mod.run_agent("क्या सिमुलेशन सत्यापित है?", profile={"area_sqft": 500}, use_cache=False)
    assert res.status == "numeric_guard_fallback"
    assert res.numeric_guard_triggered is True
    assert "9876" not in res.answer
    assert "45" not in res.answer
    assert "भौतिकी सत्यापन स्थिति" in res.answer
    assert res.tool_calls_count == 1
    assert "क्या सिमुलेशन सत्यापित है?" not in agent_mod._AGENT_CACHE


def test_agent_enforces_max_5_tool_calls_cap(monkeypatch):
    """Agent stops executing tools once MAX_TOOL_CALLS (5) is reached."""
    agent_mod._AGENT_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-xyz")
    monkeypatch.setattr(
        agent_mod,
        "rag_retrieve",
        lambda q, doc_type=None: {
            "no_relevant_result": False,
            "results": [
                {
                    "id": "handbook_cool_roof_paint",
                    "option_id": "cool_roof_paint",
                    "source_file": "Cool-Roof-Handbook.pdf",
                    "printed_page": 10,
                    "score": 0.9,
                    "text": "Cool roof paint lasts 3-5 years.",
                }
            ],
        },
    )

    step = {"n": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            step["n"] += 1
            if getattr(config, "tools", None):
                # Keep requesting 2 tool calls per turn whenever tools are offered (tests cap=5)
                return _fake_response(
                    function_calls=[
                        _fake_fc("validation_status", {}),
                        _fake_fc("search_documents", {"query": "cool roof paint"}),
                    ]
                )
            return _fake_response(
                text="कूल रूफ पेंट (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10) उपलब्ध है।"
            )

    monkeypatch.setattr(agent_mod.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = agent_mod.run_agent("cool roof paint details", use_cache=False)
    assert res.tool_calls_count == 5
    assert len(res.trace) == 5
    assert res.status == "ok"


def test_agent_fails_closed_on_429_and_never_caches_failures(monkeypatch):
    """Repeated 429 errors fail closed with friendly Hindi message and leave cache empty."""
    agent_mod._AGENT_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-xyz")
    monkeypatch.setattr(agent_mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        agent_mod,
        "rag_retrieve",
        lambda q, doc_type=None: {"no_relevant_result": False, "results": [{"id": "c1", "source_file": "Cool-Roof-Handbook.pdf", "printed_page": 10, "score": 0.8, "text": "paint"}]},
    )

    def _raise_429(*args, **kwargs):
        raise errors.APIError(429, {"error": {"message": "Quota exceeded"}})

    monkeypatch.setattr(
        agent_mod.genai,
        "Client",
        lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=_raise_429)),
    )

    res = agent_mod.run_agent("cool roof paint", use_cache=True)
    assert res.status == "unavailable"
    assert "अभी सर्वर व्यस्त है" in res.answer
    assert len(agent_mod._AGENT_CACHE) == 0


def test_ask_page_apptest_trace_expander_and_caching(monkeypatch):
    """AppTest shows grounded answer, collapsed 'यह जवाब कैसे बना' trace, and caches successes only."""
    import ui.state as ui_state

    st.cache_data.clear()
    agent_mod._AGENT_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-xyz")
    monkeypatch.setattr(
        ui_state,
        "load_feature_flags",
        lambda *a, **k: {"lab": False, "risk": False, "ask": True, "evidence": False},
    )
    monkeypatch.setattr(ui_state, "is_feature_enabled", lambda flag, *a, **k: flag == "ask")
    monkeypatch.setattr(
        agent_mod,
        "rag_retrieve",
        lambda q, doc_type=None: {
            "no_relevant_result": False,
            "results": [
                {
                    "id": "handbook_cool_roof_paint",
                    "option_id": "cool_roof_paint",
                    "source_file": "Cool-Roof-Handbook.pdf",
                    "printed_page": 10,
                    "score": 0.88,
                    "text": "Cool roof paint lasts 3-5 years.",
                }
            ],
        },
    )

    turn = {"i": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            turn["i"] += 1
            if turn["i"] == 1:
                return _fake_response(function_calls=[_fake_fc("calculate_options", {})])
            return _fake_response(
                text="500 वर्ग फुट छत के लिए कूल रूफ पेंट (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10) बजट में आ सकता है।"
            )

    monkeypatch.setattr(agent_mod.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.session_state[PROFILE_SESSION_KEY] = RoofProfile(
        roof_type="RCC flat",
        area_sqft=500.0,
        budget_rs=30000.0,
        monthly_bill_rs=3000.0,
        tariff=8.0,
        dark=True,
        insulated="no",
        cooling="ac",
    )
    at.run()
    at.switch_page("app_pages/ask.py").run()
    at.text_input(key="ask_question_input").set_value("क्या कूल रूफ पेंट बजट में आएगा?").run()
    at.button(key="ask_submit_btn").click().run()

    assert len(at.exception) == 0
    assert any("बजट में आ सकता है" in m.value for m in at.markdown)
    trace_expanders = [e for e in at.expander if "यह जवाब कैसे बना" in e.label]
    assert len(trace_expanders) == 1
    assert trace_expanders[0].proto.expanded is False
    assert any("calculate_options" in m.value for m in at.markdown)

    # Second identical click reuses cached grounded response without calling Gemini again
    calls_after_first = turn["i"]
    at.session_state["_ask_last_call_ts"] = -9999.0
    at.button(key="ask_submit_btn").click().run()
    assert turn["i"] == calls_after_first
