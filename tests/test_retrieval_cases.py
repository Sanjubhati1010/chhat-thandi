"""Regression tests for retrieval accept/reject gate and option grounding."""

from __future__ import annotations

from pathlib import Path

import chromadb
import pytest
import yaml

from rag.retrieve import has_energy_saving_word, load_settings, retrieve


CASES_PATH = Path(__file__).resolve().parent / "retrieval_cases.yaml"
BASE_DIR = Path(__file__).resolve().parent.parent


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
def test_retrieval_regression_case(case: dict):
    """Test deterministic retrieval + ranking + keyword fallback without live Gemini quota."""
    res = retrieve(case["query"], top_k=3, use_llm_scope_check=False)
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
def test_retrieve_ndma_scope_default_and_llm_gate_integration(monkeypatch):
    import rag.retrieve as rag_retrieve

    # Default (no energy keyword) -> NDMA handbook only
    assert has_energy_saving_word("चूना कंक्रीट कितने साल चलता है") is False
    assert has_energy_saving_word("सफेद पेंट से एसी की कितनी बिजली बचती है") is True

    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: False)
    rejected = retrieve("छत पर पानी की टंकी का रेट", top_k=3, use_llm_scope_check=True)
    assert rejected["no_relevant_result"] is True
    assert rejected["results"] == []

    monkeypatch.setattr(rag_retrieve, "is_question_in_scope", lambda q: True)
    res_ndma = retrieve("छत पर सफेद पेंट कितने साल चलता है", top_k=3, use_llm_scope_check=True)
    assert res_ndma["no_relevant_result"] is False
    assert all(ch["doc_type"] == "ndma_handbook" for ch in res_ndma["results"])
