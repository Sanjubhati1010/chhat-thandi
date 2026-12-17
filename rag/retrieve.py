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

from llm.client import is_question_in_scope


BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = BASE_DIR / "config" / "settings.yaml"
MATERIALS_PATH = BASE_DIR / "config" / "materials.yaml"
NO_INFO_HI = "इस बारे में मेरे पास जानकारी नहीं है"

# Existing off-topic regexes (applied regardless of anchor presence)
_OUT_OF_SCOPE_PATTERNS = (
    r"\bsolar\s+panel\b",
    r"\bsolar\s+pv\b",
    r"\bphotovoltaic\b",
    r"\bbitcoin\b",
    r"\bcrypto\b",
    r"\bpizza\b",
    r"\brecipe\b",
)

# Domain words in English, Hinglish, and Devanagari (non-numeric, non-cost)
_DOMAIN_ANCHOR_WORDS = {
    "chhat",
    "छत",
    "roof",
    "roofs",
    "roofing",
    "terrace",
    "paint",
    "paints",
    "पेंट",
    "safed",
    "सफेद",
    "सफ़ेद",
    "white",
    "coating",
    "coatings",
    "thanda",
    "thandi",
    "ठंडा",
    "ठंडी",
    "ठंडक",
    "garmi",
    "गर्मी",
    "cool",
    "cooling",
    "कूल",
    "कूलिंग",
    "heat",
    "heatwave",
    "tile",
    "tiles",
    "टाइल",
    "टाइल्स",
    "matka",
    "matke",
    "मटका",
    "मटके",
    "ghade",
    "घड़े",
    "ghada",
    "घड़ा",
    "mud",
    "mitti",
    "मिट्टी",
    "phuska",
    "फुस्का",
    "chuna",
    "चूना",
    "lime",
    "bans",
    "बांस",
    "bamboo",
    "thatch",
    "foos",
    "phoos",
    "फूस",
    "chhajja",
    "छज्जा",
    "net",
    "नेट",
    "jaali",
    "जाली",
    "mosaic",
    "मोज़ेक",
    "insulation",
    "इंसुलेशन",
    "insulated",
    "waterproof",
    "waterproofing",
    "वाटरप्रूफ",
    "gravel",
    "बजरी",
    "bitumen",
    "बिटुमेन",
    "membrane",
    "मेम्ब्रेन",
    "thermoplastic",
    "थर्मोप्लास्टिक",
    "xps",
    "polystyrene",
    "पॉलिस्टीरीन",
    "thermocrete",
    "थर्मोक्रीट",
    "cellulose",
    "सेल्युलोज़",
    "mist",
    "फुहार",
    "terracotta",
    "टेराकोटा",
    "palm",
    "ताड़",
    "tin",
    "टिन",
    "rcc",
    "concrete",
    "कंक्रीट",
    "sheet",
    "शीट",
    "shading",
    "शेडिंग",
    "shade",
    "chhaya",
    "छाया",
    "tapti",
    "तपती",
    "tapati",
}

_ENERGY_SAVING_WORDS = (
    "bijli",
    "बिजली",
    "bachat",
    "बचत",
    "saving",
    "savings",
    "kwh",
    "energy",
    "ac",
    "study",
    "hyderabad",
    "report",
)

_NON_ANCHOR_STOPWORDS = {
    "and",
    "or",
    "of",
    "the",
    "in",
    "on",
    "to",
    "for",
    "with",
    "from",
    "up",
    "per",
    "rs",
    "sqft",
    "water",
    "spray",
    "ki",
    "ka",
    "ke",
    "paani",
    "की",
    "का",
    "के",
    "में",
    "पर",
    "से",
    "और",
    "या",
    "हो",
    "है",
    "पानी",
    "वाली",
    "वाले",
}


def load_settings(path: Path = SETTINGS_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def _get_anchor_words() -> tuple[str, ...]:
    """Build anchor-word set from materials.yaml option names/aliases plus domain terms."""
    words = set(_DOMAIN_ANCHOR_WORDS)
    if MATERIALS_PATH.exists():
        with MATERIALS_PATH.open("r", encoding="utf-8") as f:
            mats = yaml.safe_load(f) or {}
        for opt in mats.get("options", []):
            sources = [opt.get("name_en"), opt.get("name_hi"), *(opt.get("aliases") or [])]
            for raw_val in sources:
                val = str(raw_val or "")
                for tok in re.findall(r"[A-Za-z\u0900-\u097f]+", val.lower()):
                    if len(tok) >= 2 and tok not in _NON_ANCHOR_STOPWORDS:
                        words.add(tok)
    return tuple(sorted(words))


def has_energy_saving_word(query: str) -> bool:
    """Return True when query contains energy/electricity/saving words (word-boundary)."""
    q_low = (query or "").lower()
    for word in _ENERGY_SAVING_WORDS:
        pattern = rf"(?<![A-Za-z0-9\u0900-\u097f]){re.escape(word)}(?![A-Za-z0-9\u0900-\u097f])"
        if re.search(pattern, q_low):
            return True
    return False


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


def _has_anchor_word(query: str) -> bool:
    """Match anchor words with Latin/Devanagari word boundaries, case-insensitive."""
    q_low = query.lower()
    for word in _get_anchor_words():
        pattern = rf"(?<![A-Za-z0-9\u0900-\u097f]){re.escape(word)}(?![A-Za-z0-9\u0900-\u097f])"
        if re.search(pattern, q_low):
            return True
    return False


def _matches_off_topic_regex(query: str) -> bool:
    q_low = query.lower()
    return any(re.search(pat, q_low) for pat in _OUT_OF_SCOPE_PATTERNS)


def retrieve(
    query: str,
    top_k: int | None = None,
    chunk_type: str | None = None,
    doc_type: str | None = None,
    threshold: float | None = None,
    use_llm_scope_check: bool = True,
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
    if not query_clean or _matches_off_topic_regex(query_clean) or not _has_anchor_word(query_clean):
        return {
            "query": query_clean,
            "no_relevant_result": True,
            "best_score": 0.0,
            "threshold": min_score,
            "fallback_message": NO_INFO_HI,
            "results": [],
        }

    if use_llm_scope_check and not is_question_in_scope(query_clean):
        return {
            "query": query_clean,
            "no_relevant_result": True,
            "best_score": 0.0,
            "threshold": min_score,
            "fallback_message": NO_INFO_HI,
            "results": [],
        }

    effective_doc_type = (
        doc_type
        if doc_type is not None
        else (None if has_energy_saving_word(query_clean) else "ndma_handbook")
    )

    model = _get_embed_model(settings["embeddings"]["model_name"])
    chroma_dir = str(BASE_DIR / settings["chroma"]["persist_directory"])
    collection = _get_collection(chroma_dir, settings["chroma"]["collection_name"])

    query_vec = model.encode([query_clean], normalize_embeddings=True, show_progress_bar=False).tolist()
    where_filter = _build_where_filter(chunk_type, effective_doc_type)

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


def fetch_options_by_ids(option_ids: list[str]) -> list[dict[str, Any]]:
    """Fetch NDMA handbook chunks deterministically by option_id metadata filter."""
    clean_ids = [oid for oid in option_ids if oid]
    if not clean_ids:
        return []

    settings = load_settings()
    chroma_dir = str(BASE_DIR / settings["chroma"]["persist_directory"])
    collection = _get_collection(chroma_dir, settings["chroma"]["collection_name"])

    raw = collection.get(
        where={"$and": [{"chunk_type": "cool_roof_option"}, {"option_id": {"$in": clean_ids}}]},
        include=["documents", "metadatas"],
    )
    by_opt_id: dict[str, dict[str, Any]] = {}
    for chunk_id, doc_text, meta in zip(
        raw.get("ids", []), raw.get("documents", []), raw.get("metadatas", [])
    ):
        oid = meta.get("option_id")
        if not oid:
            continue
        by_opt_id[oid] = {
            "id": chunk_id,
            "score": 1.0,
            "source_file": meta.get("source_file"),
            "printed_page": meta.get("printed_page"),
            "pdf_page": meta.get("pdf_page"),
            "option_id": oid,
            "option_name": meta.get("option_name"),
            "section": meta.get("section"),
            "doc_type": meta.get("doc_type"),
            "chunk_type": meta.get("chunk_type"),
            "text": doc_text,
        }

    return [by_opt_id[oid] for oid in clean_ids if oid in by_opt_id]
