"""Feature-gated grounded Gemini function-calling Q&A page (app_pages/ask.py)."""

from __future__ import annotations

import json
import time
from typing import Any

import streamlit as st

import llm.agent as agent_mod
from ui.components import card, empty_state, section_header
import ui.state as ui_state
from ui.state import LANG_SESSION_KEY, RoofProfile, get_roof_profile
from ui.strings import get_strings

_ASK_COOLDOWN_SECONDS = 5.0
_LAST_ASK_TS_KEY = "_ask_last_call_ts"
_LAST_ASK_RESPONSE_KEY = "_ask_last_response"


def _profile_to_dict(profile: RoofProfile | None) -> dict[str, Any]:
    if profile is None:
        return {}
    return {
        "roof_type": profile.roof_type,
        "area_sqft": profile.area_sqft,
        "budget_rs": profile.budget_rs,
        "monthly_bill_rs": profile.monthly_bill_rs,
        "tariff": profile.tariff,
        "dark": profile.dark,
        "insulated": profile.insulated,
        "cooling": profile.cooling,
        "city": profile.city,
    }


def _cached_ask_success(question: str, profile_json: str) -> dict[str, Any]:
    """Cache strictly successful grounded answers in st.cache_data; raise on failure."""
    res = agent_mod.run_agent(question, profile=json.loads(profile_json), use_cache=True)
    if res.status in {"unavailable", "numeric_guard_fallback"}:
        raise RuntimeError(f"UNCACHED_STATUS:{res.status}")
    return {
        "status": res.status,
        "answer": res.answer,
        "trace": [
            {
                "tool": t.tool,
                "args": t.args,
                "summary": t.summary,
                "sources": t.sources,
                "ok": t.ok,
            }
            for t in res.trace
        ],
        "sources": res.sources,
        "tool_calls_count": res.tool_calls_count,
        "numeric_guard_triggered": res.numeric_guard_triggered,
    }


@st.cache_data(show_spinner=False)
def _st_cached_ask(question: str, profile_json: str) -> dict[str, Any]:
    return _cached_ask_success(question, profile_json)


def _execute_ask(question: str, profile_dict: dict[str, Any]) -> agent_mod.AgentResponse:
    p_json = json.dumps(profile_dict, sort_keys=True, ensure_ascii=False)
    try:
        cached_dict = _st_cached_ask(question.strip(), p_json)
        return agent_mod.AgentResponse(
            status=cached_dict["status"],
            answer=cached_dict["answer"],
            trace=[agent_mod.ToolTraceItem(**t) for t in cached_dict["trace"]],
            sources=cached_dict["sources"],
            tool_calls_count=cached_dict["tool_calls_count"],
            numeric_guard_triggered=cached_dict["numeric_guard_triggered"],
            cached=True,
        )
    except RuntimeError:
        # Never cache transient failures / fallback answers
        return agent_mod.run_agent(question, profile=profile_dict, use_cache=False)


def render_ask_page() -> None:
    if not ui_state.is_feature_enabled("ask"):
        st.stop()

    lang = st.session_state.get(LANG_SESSION_KEY, "hi")
    s = get_strings(lang)

    section_header(s["ask_title"], icon=":material/forum:", caption=s["ask_subtitle"])

    profile = get_roof_profile()
    profile_dict = _profile_to_dict(profile)
    if profile is not None and profile.area_sqft is not None and profile.budget_rs is not None:
        roof_label = s["roof_types"].get(profile.roof_type or "", str(profile.roof_type or ""))
        st.info(
            s["ask_profile_note"].format(
                roof_type=roof_label,
                area=profile.area_sqft,
                budget=profile.budget_rs,
            ),
            icon=":material/home:",
        )
    else:
        empty_state(s["ask_no_profile_note"], icon=":material/info:")

    with card(key="ask_form_card"):
        question = st.text_input(
            s["ask_input_label"],
            placeholder=s["ask_input_placeholder"],
            key="ask_question_input",
        )
        asked = st.button(
            s["ask_submit_btn"],
            type="primary",
            icon=":material/send:",
            width="stretch",
            key="ask_submit_btn",
        )

    if asked:
        q_clean = question.strip()
        if not q_clean:
            empty_state(s["ask_empty_question"], icon=":material/edit:")
        else:
            now = time.monotonic()
            last_ts = float(st.session_state.get(_LAST_ASK_TS_KEY, -9999.0))
            if (now - last_ts) < _ASK_COOLDOWN_SECONDS:
                wait_s = int(_ASK_COOLDOWN_SECONDS - (now - last_ts)) + 1
                empty_state(s["ask_cooldown_msg"].format(sec=wait_s), icon=":material/schedule:")
            else:
                st.session_state[_LAST_ASK_TS_KEY] = now
                resp = _execute_ask(q_clean, profile_dict)
                st.session_state[_LAST_ASK_RESPONSE_KEY] = resp

    saved_resp: agent_mod.AgentResponse | None = st.session_state.get(_LAST_ASK_RESPONSE_KEY)
    if saved_resp is None:
        st.caption(s["footer"])
        return

    with card(key="ask_answer_card"):
        if saved_resp.status == "unavailable":
            st.warning(s["ask_unavailable_banner"], icon=":material/cloud_off:")
        elif saved_resp.status == "out_of_scope":
            empty_state(saved_resp.answer, icon=":material/info:")
        elif saved_resp.status == "numeric_guard_fallback":
            st.warning(s["ask_guard_fallback_note"], icon=":material/shield:")
            st.markdown(saved_resp.answer)
        else:
            st.markdown(saved_resp.answer)

        with st.expander(s["ask_trace_expander"], icon=":material/account_tree:", expanded=False):
            if not saved_resp.trace:
                st.caption(s["ask_trace_empty"])
            else:
                for idx, item in enumerate(saved_resp.trace, start=1):
                    src_txt = f" ({', '.join(item.sources)})" if item.sources else ""
                    st.markdown(
                        f"{idx}. `{item.tool}` — {item.args} -> {item.summary}{src_txt}"
                    )
            if saved_resp.sources:
                st.markdown(f"**{s['ask_trace_sources']}** " + ", ".join(saved_resp.sources))

    st.caption(s["footer"])


render_ask_page()
