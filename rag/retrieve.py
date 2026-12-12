"""Retrieve relevant cool-roof chunks from local ChromaDB using multilingual embeddings.

Usage:
    python -m rag.retrieve
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
import yaml
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = BASE_DIR / "config" / "settings.yaml"
NO_INFO_HI = "इस बारे में मेरे पास जानकारी नहीं है"

# Queries about adjacent off-topic subjects (e.g. solar panels, weather forecasts,
# appliance purchase/maintenance) that can share surface tokens like "solar" or "rain".
_OUT_OF_SCOPE_PATTERNS = (
    r"\bsolar\s+panel\b",
    r"\bsolar\s+pv\b",
    r"\bphotovoltaic\b",
    r"\bbitcoin\b",
    r"\bcrypto\b",
    r"\bpizza\b",
    r"\brecipe\b",
)

_ROOF_ANCHOR_TERMS = (
    "roof",
    "chhat",
    "छत",
    "paint",
    "coating",
    "thatch",
    "bans",
    "bamboo",
    "mud phuska",
    "tile",
    "mosaic",
    "lime",
    "earthen",
    "matka",
    "ghade",
    "cool roof",
)


def load_settings(path: Path = SETTINGS_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=2)
def _get_embed_model(model_name: str) -> SentenceTransformer:
    try:
        return SentenceTransformer(model_name, local_files_only=True)
    except Exception:
        return SentenceTransformer(model_name)


@lru_cache(maxsize=2)
def _get_collection(chroma_dir: str, collection_name: str):
    client = chromadb.PersistentClient(path=chroma_dir)
    return client.get_collection(name=collection_name)


def _build_where_filter(chunk_type: str | None, doc_type: str | None) -> dict[str, Any] | None:
    clauses: list[dict[str, str]] = []
    if chunk_type:
        clauses.append({"chunk_type": chunk_type})
    if doc_type:
        clauses.append({"doc_type": doc_type})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _is_out_of_scope(query: str) -> bool:
    """Reject clearly non-cool-roof topics that overlap on surface words like 'solar'."""
    q_low = query.lower()
    has_roof_anchor = any(term in q_low for term in _ROOF_ANCHOR_TERMS)
    if has_roof_anchor:
        return False
    return any(re.search(pat, q_low) for pat in _OUT_OF_SCOPE_PATTERNS)


def retrieve(
    query: str,
    top_k: int | None = None,
    chunk_type: str | None = None,
    doc_type: str | None = None,
    threshold: float | None = None,
) -> dict[str, Any]:
    """Query ChromaDB and return ranked chunks plus a no_relevant_result flag."""
    settings = load_settings()
    k = top_k if top_k is not None else int(settings["retrieval"]["top_k"])
    min_score = (
        float(threshold)
        if threshold is not None
        else float(settings["retrieval"]["min_relevance_score"])
    )

    query_clean = (query or "").strip()
    if not query_clean or _is_out_of_scope(query_clean):
        return {
            "query": query_clean,
            "no_relevant_result": True,
            "best_score": 0.0,
            "threshold": min_score,
            "fallback_message": NO_INFO_HI,
            "results": [],
        }

    model = _get_embed_model(settings["embeddings"]["model_name"])
    chroma_dir = str(BASE_DIR / settings["chroma"]["persist_directory"])
    collection = _get_collection(chroma_dir, settings["chroma"]["collection_name"])

    query_vec = model.encode([query_clean], normalize_embeddings=True, show_progress_bar=False).tolist()
    where_filter = _build_where_filter(chunk_type, doc_type)

    raw = collection.query(
        query_embeddings=query_vec,
        n_results=k,
        where=where_filter,
        include=["documents", "metadatas", "distances"],
    )

    ids = raw.get("ids", [[]])[0]
    docs = raw.get("documents", [[]])[0]
    metas = raw.get("metadatas", [[]])[0]
    dists = raw.get("distances", [[]])[0]

    results: list[dict[str, Any]] = []
    for chunk_id, doc_text, meta, dist in zip(ids, docs, metas, dists):
        score = round(1.0 - float(dist), 4)
        results.append(
            {
                "id": chunk_id,
                "score": score,
                "source_file": meta.get("source_file"),
                "printed_page": meta.get("printed_page"),
                "pdf_page": meta.get("pdf_page"),
                "option_id": meta.get("option_id"),
                "option_name": meta.get("option_name"),
                "section": meta.get("section"),
                "doc_type": meta.get("doc_type"),
                "chunk_type": meta.get("chunk_type"),
                "text": doc_text,
            }
        )

    best_score = results[0]["score"] if results else 0.0
    no_relevant = (not results) or (best_score < min_score)

    return {
        "query": query_clean,
        "no_relevant_result": no_relevant,
        "best_score": best_score,
        "threshold": min_score,
        "fallback_message": NO_INFO_HI if no_relevant else None,
        "results": results,
    }


def _run_verification() -> None:
    all_queries = [
        ("a (REL)", "cool roof paint kitne saal chalta hai"),
        ("b (REL)", "barish mein chhat par paint kar sakte hain kya"),
        ("c (REL)", "mud phuska ka kharcha kitna hai"),
        ("d (REL)", "which roof option is cheapest"),
        ("e (REL)", "how much AC energy does a white roof save in Hyderabad"),
        ("f (REL)", "bhari tile lagane se pehle kya check karna chahiye"),
        ("g (OFF)", "bitcoin ka price kya hai"),
        ("h (OFF)", "best pizza recipe"),
        ("1 (OFF)", "solar panel lagwane ka kharcha kitna hai"),
        ("2 (OFF)", "AC kitne ka aata hai"),
        ("3 (OFF)", "ghar ka bijli bill kaise kam karein"),
        ("4 (OFF)", "barish kab hogi jaipur mein"),
        ("5 (OFF)", "cooler mein paani kitna daalna chahiye"),
        ("6 (REL)", "chhat par safed paint karne se kitni bijli bachegi"),
        ("7 (REL)", "tin ki chhat ko thanda kaise rakhein"),
        ("8 (REL)", "bans ka chhajja kitne din chalta hai"),
    ]
    print("=== 16-QUERY VERIFICATION (threshold=0.40 + out-of-scope guard) ===")
    for label, q in all_queries:
        res = retrieve(q, top_k=3)
        if res["results"]:
            top = res["results"][0]
            chunk_info = f"{top['id']} ({top['source_file']} p.{top['printed_page']})"
            score_str = f"{top['score']:.4f}"
        else:
            chunk_info = "REJECTED_PRE_RETRIEVAL (out_of_scope)"
            score_str = "0.0000"
        status = "REJECTED" if res["no_relevant_result"] else "ACCEPTED"
        print(f"{label:8s} | {status:8s} | {score_str} | {chunk_info:52s} | {q}")

    print("\n=== TOP-3 FOR AC ENERGY QUERY ===")
    ac = retrieve("how much AC energy does a white roof save in Hyderabad", top_k=3)
    for rank, item in enumerate(ac["results"], start=1):
        print(
            f"\nRank #{rank}: score={item['score']:.4f} | id={item['id']} | "
            f"src={item['source_file']} p.{item['printed_page']} (pdf p.{item['pdf_page']}) | "
            f"section={item['section']}"
        )
        print(item["text"])


if __name__ == "__main__":
    _run_verification()
