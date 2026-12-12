"""Ingest NDMA Cool Roof Handbook and LBNL/IIIT Hyderabad report into ChromaDB.

Usage:
    python -m rag.ingest
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import chromadb
import pymupdf
import yaml
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = BASE_DIR / "config" / "settings.yaml"

# Common ligatures / PDF extraction artifacts found in Cool-Roof-Handbook.pdf
_CHAR_REPLACEMENTS = {
    "\u019f": "ti",  # Ɵ -> ti (e.g. soluƟons -> solutions)
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u00a0": " ",
    "\u00ba": "°",
    "\uf0b7": "-",  # PDF bullet glyph
}

# Repeated handbook boilerplate / layout labels that add noise without meaning
_HANDBOOK_NOISE_EXACT = {
    "heatwave action: house owners' guide to alternate roof cooling solutions",
    "climatic zone",
    "building typology",
    "skill set",
    "cool roof",
    "existing roof",
    "hd",
    "wh",
    "cm",
}

# Handbook p.16 (Inverted Earthen Pots) contains copy-pasted Cool Roof Paint bullets in the PDF
_PAGE16_COPYPASTE_NOISE = {
    "not damaged by freezing temperatures",
    "less costly as compared to other cool roof options",
    "coating is easily applicable",
    "can be damaged through human movement & objects",
    "coating acts as waterproof memberane",
    "coating acts as waterproof membrane",
}

# Helpful Hinglish/Hindi search aliases per option so Romanized queries retrieve accurately
_OPTION_ALIASES: dict[str, str] = {
    "bamboo_thatch_screen": "bans ka chhajja, phoos, chhat par chhaya, tin ki chhat thanda karna, sasta roof screen, kitne din saal chalta hai",
    "green_net_shading": "hari jaali, green net, chhat par shade, tin ki chhat thandi karna",
    "roof_mist_cooling": "paani ki fuhar, sprinkler, chhat thandi karna",
    "cool_roof_paint": "chhat par safed paint, white paint, chuna, cool roof coating, bijli bachat, tin ki chhat par paint, barish mein paint",
    "gravel_roof": "bajri ki chhat, tar gravel",
    "modified_bitumen_membrane": "bitumen sheet, waterproofing membrane",
    "thermoplastic_membrane": "plastic sheet, white membrane, tin roof coating",
    "heat_insulation_tiles": "garmi rokne wali tile, bhari tile, structural check",
    "hollow_tiles": "khokhli tile, terracotta tile, mitti ki tile, bhari tile",
    "inverted_earthen_pots": "ulte matke, mitti ke ghade, purana desi tarika, bhari chhat",
    "mud_phuska": "mitti bhusa gobar, mud phuska kharcha, desi chhat thandi karna",
    "xps_sheets": "foam sheet, thermal insulation board, halki sheet",
    "lime_concrete": "chuna concrete, surkhi, bhari chhat structural check",
    "broken_china_mosaic": "tuti tile mosaic, safed tile tukde, bhari chhat",
    "thermocrete": "thermocrete mortar, bhari chhat insulation",
    "cellulose_fibre": "paper fibre insulation, bhari chhat",
}

# LBNL report main body section headings (printed pages 1..16 = PDF pages 8..23).
# Stopping at "9 References" excludes appendix tables (weather stations & sensor logs)
# that act as false-positive magnets for off-topic queries.
_LBNL_HEADINGS: list[tuple[str, str]] = [
    ("EXECUTIVE SUMMARY", "EXECUTIVE SUMMARY"),
    ("1 Introduction", "1\nIntroduction"),
    ("2 Project Goals and Tasks", "2\nProject Goals and Tasks"),
    ("3 Methodologies", "3\nMethodologies"),
    ("4 Field Study of Cool-Roof Effects in India", "4\nField Study of Cool-Roof Effects in India"),
    ("4.1 Demonstration site selection", "4.1 Demonstration site selection"),
    ("4.2 Monitoring plan and instrumentation", "4.2 Monitoring plan and instrumentation"),
    ("4.3 Pre- and post-coating monitoring", "4.3 Pre- and post-coating monitoring"),
    ("4.4 Pre- and post-coating comparisons", "4.4 Pre- and post-coating comparisons"),
    (
        "4.5 Comparative analysis to quantify energy savings from cool roofs",
        "4.5 Comparative analysis to quantify energy savings from cool roofs",
    ),
    (
        "5 Discussion and Estimate of Energy Savings and GHG Reduction",
        "5\nDiscussion and Estimate of Energy Savings and GHG Reduction",
    ),
    ("6 Meteorological Simulations", "6\nMeteorological Simulations"),
    ("7 Outreach and Training", "7\nOutreach and Training"),
    ("8 Conclusions", "8\nConclusions"),
    ("__STOP_REFERENCES__", "9\nReferences"),
]


def load_settings(path: Path = SETTINGS_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def clean_text(text: str) -> str:
    """Normalize ligatures, whitespace, and punctuation artifacts from PDF extraction."""
    for bad, good in _CHAR_REPLACEMENTS.items():
        text = text.replace(bad, good)
    text = unicodedata.normalize("NFKC", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def deduplicate_lines(lines: list[str], extra_noise: set[str] | None = None) -> list[str]:
    """Remove empty lines, exact duplicates, and repeated layout boilerplate."""
    seen: set[str] = set()
    cleaned: list[str] = []
    noise = _HANDBOOK_NOISE_EXACT | (extra_noise or set())

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        norm = re.sub(r"\s+", " ", line).lower().strip(" .:-")
        if not norm or norm in noise:
            continue
        if re.fullmatch(r"\d{1,3}", norm):
            continue
        if norm in seen:
            continue
        seen.add(norm)
        cleaned.append(line)
    return cleaned


def _format_lifespan(life_min: int | None, life_max: int | None) -> str:
    if life_min is None or life_max is None:
        return ""
    if life_max < 12:
        return f"{life_min}-{life_max} months"
    min_y = life_min // 12 if life_min % 12 == 0 else round(life_min / 12, 1)
    max_y = life_max // 12 if life_max % 12 == 0 else round(life_max / 12, 1)
    return f"{min_y}-{max_y} years"


def _load_materials_by_printed_page(materials_path: Path) -> dict[int, dict[str, Any]]:
    with materials_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    by_page: dict[int, dict[str, Any]] = {}
    for opt in data.get("options", []):
        src = opt.get("source", {})
        printed_page = src.get("printed_page")
        if printed_page is not None:
            by_page[int(printed_page)] = opt
    return by_page


def extract_handbook_chunks(handbook_path: Path, materials_path: Path) -> list[dict[str, Any]]:
    """Extract and clean NDMA handbook: 1 chunk per cool-roof option + general guidance chunks."""
    doc = pymupdf.open(handbook_path)
    materials_by_page = _load_materials_by_printed_page(materials_path)
    chunks: list[dict[str, Any]] = []

    # 1. Option pages: printed pages 7..22 (PDF pages 12..27) -> 16 cool-roof options
    for pdf_page in range(12, 28):
        printed_page = pdf_page - 5
        raw = doc[pdf_page - 1].get_text("text")
        normalized = clean_text(raw)
        lines = normalized.splitlines()

        extra_noise = _PAGE16_COPYPASTE_NOISE if printed_page == 16 else set()
        cleaned_lines = deduplicate_lines(lines, extra_noise=extra_noise)

        joined_body = " ".join(cleaned_lines)
        if printed_page == 16:
            for phrase in [
                "Not damaged by freezing temperatures",
                "Less costly as compared to other cool roof options",
                "Coating is easily applicable",
                "Can be damaged through human movement & objects",
                "Coating acts as waterproof memberane",
            ]:
                joined_body = joined_body.replace(phrase, "")
            joined_body = re.sub(r"\s+", " ", joined_body).strip()

        opt = materials_by_page.get(printed_page, {})
        opt_id = opt.get("id", f"option_p{printed_page}")
        name_en = opt.get("name_en", f"Cool Roof Option (Page {printed_page})")
        name_hi = opt.get("name_hi", "")
        cost_raw = opt.get("cost_raw", "")
        lifespan_str = _format_lifespan(opt.get("life_months_min"), opt.get("life_months_max"))
        zones = ", ".join(opt.get("zones", []))
        pros = "; ".join(opt.get("pros", []))
        cons = "; ".join(opt.get("cons", []))
        aliases = _OPTION_ALIASES.get(opt_id, "")

        header_parts = [f"Cool Roof Option: {name_en}"]
        if name_hi:
            header_parts.append(f"Hindi Name: {name_hi}")
        if aliases:
            header_parts.append(f"Common Terms: {aliases}")
        if cost_raw:
            header_parts.append(f"Cost: {cost_raw}")
        if lifespan_str:
            header_parts.append(f"Lifespan: {lifespan_str}")
        if zones:
            header_parts.append(f"Zones: {zones}")
        if pros:
            header_parts.append(f"Pros: {pros}")
        if cons:
            header_parts.append(f"Cons: {cons}")

        chunk_text = "\n".join(header_parts) + f"\nHandbook Text (p.{printed_page}): {joined_body}"

        chunks.append(
            {
                "id": f"handbook_opt_{opt_id}",
                "text": chunk_text,
                "metadata": {
                    "source_file": handbook_path.name,
                    "doc_type": "ndma_handbook",
                    "chunk_type": "cool_roof_option",
                    "option_id": opt_id,
                    "option_name": name_en,
                    "printed_page": str(printed_page),
                    "pdf_page": int(pdf_page),
                },
            }
        )

    # 2. General handbook guidance pages (intro/supervision, heatwave impacts, maintenance)
    general_pages = [
        (3, "front_3", "Introduction & Professional Supervision"),
        (6, "1", "Impact of Heatwaves"),
        (7, "2", "Health & Electricity Bill Impact"),
        (10, "5", "Roof Heat Gain (up to 70%)"),
        (34, "29", "Landscaping & Shading with Trees"),
        (35, "30", "Roof Cooling Maintenance & Safety"),
    ]
    for pdf_page, printed_page, section_title in general_pages:
        raw = doc[pdf_page - 1].get_text("text")
        cleaned_lines = deduplicate_lines(clean_text(raw).splitlines())
        body = " ".join(cleaned_lines).strip()
        if not body:
            continue
        chunks.append(
            {
                "id": f"handbook_general_pdf{pdf_page}",
                "text": f"NDMA Handbook - {section_title} (p.{printed_page}):\n{body}",
                "metadata": {
                    "source_file": handbook_path.name,
                    "doc_type": "ndma_handbook",
                    "chunk_type": "handbook_general",
                    "section": section_title,
                    "printed_page": str(printed_page),
                    "pdf_page": int(pdf_page),
                },
            }
        )

    doc.close()
    return chunks


def _split_sentences_into_chunks(
    text: str,
    max_chars: int = 650,
    overlap_sentences: int = 1,
) -> list[str]:
    """Split text cleanly at sentence boundaries without cutting mid-word."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    chunks: list[str] = []
    idx = 0

    while idx < len(sentences):
        cur: list[str] = []
        cur_len = 0
        j = idx
        while j < len(sentences):
            sent = sentences[j]
            added = len(sent) + (1 if cur else 0)
            if cur and cur_len + added > max_chars:
                break
            cur.append(sent)
            cur_len += added
            j += 1
        chunks.append(" ".join(cur))
        if j >= len(sentences):
            break
        idx = max(idx + 1, j - overlap_sentences)

    return chunks


def extract_lbnl_chunks(lbnl_path: Path) -> list[dict[str, Any]]:
    """Extract LBNL/IIIT report by exact in-page section boundaries, sentence-aligned."""
    doc = pymupdf.open(lbnl_path)
    chunks: list[dict[str, Any]] = []

    # Abstract on PDF p.3 (printed page 'i')
    abstract_text = clean_text(doc[2].get_text("text"))
    abstract_lines = deduplicate_lines(
        [l for l in abstract_text.splitlines() if l.strip().lower() not in {"i", "abstract"}]
    )
    for sub_idx, sub_text in enumerate(_split_sentences_into_chunks(" ".join(abstract_lines))):
        chunks.append(
            {
                "id": f"lbnl_sec_abstract_{sub_idx}",
                "text": f"LBNL/IIIT Hyderabad Report - ABSTRACT (p.i):\n{sub_text}",
                "metadata": {
                    "source_file": lbnl_path.name,
                    "doc_type": "lbnl_report",
                    "chunk_type": "lbnl_section",
                    "section": "ABSTRACT",
                    "printed_page": "i",
                    "pdf_page": 3,
                },
            }
        )

    # Concatenate main body printed pages 1..16 (PDF pages 8..23) with page markers
    page_blocks: list[str] = []
    for printed_p in range(1, 17):
        pdf_p = printed_p + 7
        cleaned = clean_text(doc[pdf_p - 1].get_text("text"))
        lines = deduplicate_lines(cleaned.splitlines())
        if lines:
            page_blocks.append(f"<<PAGE:{printed_p}>>\n" + "\n".join(lines))

    full_body = "\n".join(page_blocks)

    # Locate exact in-page start index of each heading
    heading_positions: list[tuple[int, str, int]] = []
    search_from = 0
    for title, marker in _LBNL_HEADINGS:
        # Allow whitespace/newlines flexibly between marker tokens
        pattern = r"\s+".join(re.escape(tok) for tok in marker.split())
        m = re.search(pattern, full_body[search_from:])
        if m:
            pos = search_from + m.start()
            end_pos = search_from + m.end()
            heading_positions.append((pos, title, end_pos))
            search_from = end_pos

    # Slice text strictly between consecutive headings
    for i, (start_pos, title, header_end) in enumerate(heading_positions):
        if title == "__STOP_REFERENCES__":
            break
        end_pos = heading_positions[i + 1][0] if i + 1 < len(heading_positions) else len(full_body)
        raw_slice = full_body[header_end:end_pos]

        # Track printed page markers across this section slice
        last_marker_before = re.findall(r"<<PAGE:(\d+)>>", full_body[:start_pos])
        cur_printed = int(last_marker_before[-1]) if last_marker_before else 1

        # Split slice by <<PAGE:N>> markers so every sub-chunk keeps its exact page metadata
        parts = re.split(r"(<<PAGE:\d+>>)", raw_slice)
        page_segments: list[tuple[int, str]] = []
        active_page = cur_printed
        for part in parts:
            m_page = re.fullmatch(r"<<PAGE:(\d+)>>", part)
            if m_page:
                active_page = int(m_page.group(1))
            else:
                txt = re.sub(r"\s+", " ", part).strip()
                if txt:
                    page_segments.append((active_page, txt))

        for seg_idx, (printed_p, seg_txt) in enumerate(page_segments):
            pdf_p = printed_p + 7
            sub_chunks = _split_sentences_into_chunks(seg_txt, max_chars=650, overlap_sentences=1)
            for sub_idx, sub_text in enumerate(sub_chunks):
                chunks.append(
                    {
                        "id": f"lbnl_sec_{i}_{seg_idx}_{sub_idx}",
                        "text": f"LBNL/IIIT Hyderabad Report - {title} (p.{printed_p}):\n{sub_text}",
                        "metadata": {
                            "source_file": lbnl_path.name,
                            "doc_type": "lbnl_report",
                            "chunk_type": "lbnl_section",
                            "section": title,
                            "printed_page": str(printed_p),
                            "pdf_page": int(pdf_p),
                        },
                    }
                )

    doc.close()
    return chunks


def ingest_all() -> dict[str, Any]:
    """Run full ingestion pipeline and persist embeddings into ChromaDB."""
    settings = load_settings()
    handbook_path = BASE_DIR / settings["sources"]["handbook_pdf"]
    lbnl_path = BASE_DIR / settings["sources"]["lbnl_pdf"]
    materials_path = BASE_DIR / settings["sources"]["materials_yaml"]
    chroma_dir = BASE_DIR / settings["chroma"]["persist_directory"]
    collection_name = settings["chroma"]["collection_name"]
    embed_model_name = settings["embeddings"]["model_name"]

    handbook_chunks = extract_handbook_chunks(handbook_path, materials_path)
    lbnl_chunks = extract_lbnl_chunks(lbnl_path)
    all_chunks = handbook_chunks + lbnl_chunks

    print(f"Loading local embedding model: {embed_model_name}")
    try:
        model = SentenceTransformer(embed_model_name, local_files_only=True)
    except Exception:
        model = SentenceTransformer(embed_model_name)

    texts = [c["text"] for c in all_chunks]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))

    try:
        client.delete_collection(name=collection_name)
    except Exception:
        pass

    collection = client.create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    batch_size = 100
    for i in range(0, len(all_chunks), batch_size):
        batch = all_chunks[i : i + batch_size]
        collection.add(
            ids=[c["id"] for c in batch],
            documents=[c["text"] for c in batch],
            metadatas=[c["metadata"] for c in batch],
            embeddings=embeddings[i : i + batch_size],
        )

    return {
        "total": collection.count(),
        "handbook_total": len(handbook_chunks),
        "handbook_options": sum(1 for c in handbook_chunks if c["metadata"]["chunk_type"] == "cool_roof_option"),
        "handbook_general": sum(1 for c in handbook_chunks if c["metadata"]["chunk_type"] == "handbook_general"),
        "lbnl_total": len(lbnl_chunks),
        "chunks": all_chunks,
    }


def main() -> None:
    stats = ingest_all()
    print("\n=== INGESTION COMPLETE ===")
    print(f"Total chunks stored in ChromaDB: {stats['total']}")
    print(
        f"Cool-Roof-Handbook.pdf chunks: {stats['handbook_total']} "
        f"({stats['handbook_options']} cool-roof option chunks + {stats['handbook_general']} general guidance chunks)"
    )
    print(f"1026804.pdf (LBNL/IIIT report) chunks: {stats['lbnl_total']}")


if __name__ == "__main__":
    main()
