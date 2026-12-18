"""Offline regression tests for retrieval v3 decision order, alias matching, and LLM scope gate."""

from __future__ import annotations

from pathlib import Path

import chromadb
import pytest
import yaml

import rag.retrieve as rag_retrieve
from rag.retrieve import (
    ALIAS_UNVERIFIED_NOTE_HI,
    LLM_UNAVAILABLE_HI,
    has_energy_saving_word,
    load_settings,
    retrieve,
)


CASES_PATH = Path(__file__).resolve().parent / "retrieval_cases.yaml"
BASE_DIR = Path(__file__).resolve().parent.parent

# Recorded YES/NO outputs from Gemini is_question_in_scope for non-alias anchored queries
# so pytest runs offline and fast without mocking away real LLM errors like OFF-21/OFF-30.
_RECORDED_LLM_SCOPE_DECISIONS: dict[str, bool] = {
    "barish mein chhat par paint kar sakte hain kya": True,
    "which roof option is cheapest": True,
    "how much AC energy does a white roof save in Hyderabad": True,
    "tin ki chhat ko thanda kaise rakhein": True,
    "chhat ki maintenance kaise karein": True,
    "छत को ठंडा रखने के सस्ते तरीके": True,
    "गर्मी में छत बहुत तपती है क्या करें": True,
    "tin roof ko garmi mein thanda karne ka sasta upay": True,
    "बांस और फूस की छत में क्या सावधानी रखनी चाहिए": True,
    "टिन की छत को गर्मी में ठंडा कैसे करें": True,
    "diwar par waterproof putty kaise lagayein": False,
    "chhat ka naksha kaise banwayein": False,
    "chhat par paani ki tanki ka rate": False,
    "chhat par kapde sukhane ka stand": False,
    "chhat par bagwani kaise karein": False,
    "roof terrace garden plants price": True,
    "tin shed wale godown ka kiraya kya hai": False,
    "cool drink peene ke nuksan": False,
    "paint ki dukan jaipur mein kahan hai": False,
    "tile flooring bathroom design": False,
    "छत पर पानी की टंकी का रेट": False,
    "छत पर सोलर हीटर": False,
    "छत पर डिश एंटीना कहां लगाएं": False,
    "छत का नक्शा कैसे बनवाएं": False,
    "पेंट की बाल्टी का दाम क्या है": True,
    "मटके में ठंडा पानी कैसे रखें": False,
    "बांस की सीढ़ी कितने रुपये की मिलती है": False,
}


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


def _load_cases():
    with CASES_PATH.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    params = []
    for case in data.get("cases", []):
        marks = []
        if case.get("xfail_reason"):
            marks.append(pytest.mark.xfail(reason=case["xfail_reason"], strict=True))
        params.append(pytest.param(case, id=case["id"], marks=marks))
    return params


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
@pytest.mark.parametrize("case", _load_cases())
def test_retrieval_regression_case(case: dict, monkeypatch):
    """Run all 65 retrieval cases offline with recorded YES/NO scope decisions (never hides real xfails)."""
    monkeypatch.setattr(
        rag_retrieve,
        "is_question_in_scope",
        lambda q: _RECORDED_LLM_SCOPE_DECISIONS.get(q, True),
    )

    res = retrieve(case["query"], top_k=3, use_llm_scope_check=True)
    expected = case["expected"]
    assert expected in {"accept", "reject"}

    if expected == "reject":
        assert res["no_relevant_result"] is True, (
            f"{case['id']} should be rejected: {case['query']!r}"
        )
    else:
        assert res["no_relevant_result"] is False, (
            f"{case['id']} should be accepted: {case['query']!r}"
        )
        assert len(res["results"]) > 0
        expected_opt = case.get("expected_option_id")
        if expected_opt:
            top1_opt = res["results"][0].get("option_id")
            assert top1_opt == expected_opt, (
                f"{case['id']} expected top-1 option_id={expected_opt!r}, got {top1_opt!r}"
            )


@pytest.mark.skipif(
    not _is_chroma_ingested(),
    reason="chroma_db has not been ingested; run 'python -m rag.ingest' first",
)
def test_retrieval_v3_decision_order_and_fail_closed(monkeypatch):
    def _fail_if_called(*args, **kwargs):
        raise AssertionError("Neither embedding search nor LLM scope check should run")

    # (a) Out-of-scope regex rejects before alias match
    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", _fail_if_called)
    out_regex = retrieve("chhat par solar panel aur white paint", top_k=3)
    assert out_regex["no_relevant_result"] is True
    assert out_regex["matched_by"] == "out_of_scope_regex"

    # (b) Alias match skips embedding search; runs LLM scope check when enabled
    monkeypatch.setattr(rag_retrieve, "_get_embed_model", _fail_if_called)
    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: True)
    out_alias = retrieve("  MUD PHUSKA!! ka kharcha? ", top_k=3)
    assert out_alias["no_relevant_result"] is False
    assert out_alias["matched_by"] == "alias"
    assert out_alias["alias_scope_unverified"] is False
    assert out_alias["alias_unverified_note"] is None
    assert out_alias["results"][0]["option_id"] == "mud_phuska"

    # (b2) Alias match rejected when LLM scope check returns False (e.g. non-roof context)
    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: False)
    out_alias_no = retrieve("मटके में ठंडा पानी कैसे रखें", top_k=3)
    assert out_alias_no["no_relevant_result"] is True
    assert out_alias_no["matched_by"] == "llm_out_of_scope"

    # (b3) Alias match kept accepted with notice when LLM scope check is unavailable (None)
    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: None)
    out_alias_unavail = retrieve("mud phuska ka kharcha", top_k=3)
    assert out_alias_unavail["no_relevant_result"] is False
    assert out_alias_unavail["matched_by"] == "alias"
    assert out_alias_unavail["alias_scope_unverified"] is True
    assert out_alias_unavail["alias_unverified_note"] == ALIAS_UNVERIFIED_NOTE_HI

    # (c) Missing anchor rejects without calling LLM scope check
    out_no_anchor = retrieve("cement ki bori ka rate", top_k=3)
    assert out_no_anchor["no_relevant_result"] is True
    assert out_no_anchor["matched_by"] == "no_anchor"

    # (e) LLM unavailable (None) -> fails closed without keyword fallback and sets retry-later msg
    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: None)
    out_unavail = retrieve("छत पर पानी की टंकी का रेट", top_k=3)
    assert out_unavail["no_relevant_result"] is True
    assert out_unavail["llm_unavailable"] is True
    assert out_unavail["matched_by"] == "llm_unavailable"
    assert out_unavail["fallback_message"] == LLM_UNAVAILABLE_HI

    # Energy words helper check
    assert has_energy_saving_word("चूना कंक्रीट कितने साल चलता है") is False
    assert has_energy_saving_word("सफेद पेंट से एसी की कितनी बिजली बचती है") is True
