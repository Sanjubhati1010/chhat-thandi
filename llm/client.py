"""Gemini LLM client for Chhat Thandi.

This is the ONLY module in the project that communicates with an LLM provider.
Exposes exactly two public functions:
- describe_roof_photo(image_bytes, mime_type) -> dict
- explain_recommendations(user_inputs, calc_results, retrieved_chunks, no_relevant_result) -> str
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from PIL import Image


_BASE_DIR = Path(__file__).resolve().parent.parent
_SETTINGS_PATH = _BASE_DIR / "config" / "settings.yaml"
_ENV_PATH = _BASE_DIR / ".env"

_NO_INFO_HI = "इस बारे में मेरे पास जानकारी नहीं है"
_BUSY_MSG_HI = "अभी सर्वर व्यस्त है, कृपया थोड़ी देर बाद कोशिश करें"
_DEVANAGARI_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")

_logger = logging.getLogger(__name__)


def _load_settings() -> dict[str, Any]:
    with _SETTINGS_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _get_api_key() -> str | None:
    load_dotenv(_ENV_PATH, override=False)
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key or None


def _sanitize_error(exc: Exception, api_key: str | None) -> str:
    msg = str(exc)
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    # Also mask common Google API key prefix patterns if ever echoed
    msg = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", msg)
    return msg


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, errors.APIError):
        code = getattr(exc, "code", None)
        return code == 429 or (isinstance(code, int) and 500 <= code < 600)
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(status, int) and (status == 429 or 500 <= status < 600):
        return True
    msg = str(exc).lower()
    return "429" in msg or "resource_exhausted" in msg or "503" in msg or "500" in msg


def _call_gemini_with_retry(
    *,
    contents: Any,
    system_instruction: str | None = None,
    response_mime_type: str | None = None,
) -> str | None:
    """Call primary model with exponential backoff (max_retries), then fallback_model once."""
    settings = _load_settings()
    llm_cfg = settings.get("llm", {})
    primary_model = llm_cfg["model"]
    fallback_model = llm_cfg.get("fallback_model")
    max_retries = int(llm_cfg.get("max_retries", 3))
    base_delay = float(llm_cfg.get("retry_delay_seconds", 1.5))

    api_key = _get_api_key()
    if not api_key:
        _logger.warning("GEMINI_API_KEY is missing in environment.")
        return None

    client = genai.Client(api_key=api_key)
    config_kwargs: dict[str, Any] = {}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if response_mime_type:
        config_kwargs["response_mime_type"] = response_mime_type
    gen_config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

    for attempt in range(max_retries):
        try:
            resp = client.models.generate_content(
                model=primary_model,
                contents=contents,
                config=gen_config,
            )
            return (resp.text or "").strip()
        except Exception as exc:
            _logger.warning(
                "Gemini primary call failed (attempt %d/%d): %s",
                attempt + 1,
                max_retries,
                _sanitize_error(exc, api_key),
            )
            if not _is_retryable_error(exc):
                break
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2**attempt))

    if fallback_model:
        try:
            resp = client.models.generate_content(
                model=fallback_model,
                contents=contents,
                config=gen_config,
            )
            return (resp.text or "").strip()
        except Exception as exc:
            _logger.warning(
                "Gemini fallback call failed (%s): %s",
                fallback_model,
                _sanitize_error(exc, api_key),
            )

    return None


def _resize_image_bytes(image_bytes: bytes, mime_type: str, max_dim: int = 1024) -> tuple[bytes, str]:
    """Resize large images before sending to Gemini, preserving format where possible."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        width, height = img.size
        if max(width, height) <= max_dim:
            return image_bytes, mime_type

        resampling = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
        img_copy = img.copy()
        img_copy.thumbnail((max_dim, max_dim), resampling)

        out = io.BytesIO()
        fmt = "PNG" if "png" in mime_type.lower() else "JPEG"
        if fmt == "JPEG" and img_copy.mode not in ("RGB", "L"):
            img_copy = img_copy.convert("RGB")
        img_copy.save(out, format=fmt)
        out_mime = "image/png" if fmt == "PNG" else "image/jpeg"
        return out.getvalue(), out_mime


def describe_roof_photo(image_bytes: bytes, mime_type: str) -> dict[str, Any]:
    """Inspect a roof photo for type, visible colour, condition, and uncertainties only."""
    if not image_bytes:
        return {"is_roof": False, "error": "Empty image"}

    try:
        resized_bytes, out_mime = _resize_image_bytes(image_bytes, mime_type or "image/jpeg")
    except Exception as exc:
        _logger.warning("Failed to decode/resize roof photo: %s", exc)
        return {"error": "फोटो पढ़ा नहीं जा सका, कृपया दूसरी तस्वीर चुनें।"}

    prompt = (
        "Inspect this image and return strictly a JSON object with these keys ONLY:\n"
        '- "is_roof": boolean (true if the photo clearly shows a building roof/terrace, false otherwise)\n'
        '- "roof_type": string guess (e.g. "RCC flat", "sloping", "tin", "thatch", or "unknown")\n'
        '- "visible_colour": string describing only the visible surface colour\n'
        '- "visible_condition": list of short strings describing ONLY visible condition '
        "(cracks, dirt, damp patches, existing coating, objects on roof)\n"
        '- "uncertain": list of things you cannot tell from the photo\n'
        "Rules: Do NOT estimate roof area, temperature, savings, or cost. "
        'If this is not a roof photo, return {"is_roof": false}.'
    )

    parts = [
        types.Part.from_bytes(data=resized_bytes, mime_type=out_mime),
        prompt,
    ]
    raw_text = _call_gemini_with_retry(
        contents=parts,
        response_mime_type="application/json",
    )
    if raw_text is None:
        return {"error": _BUSY_MSG_HI}

    try:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.IGNORECASE)
        parsed = json.loads(cleaned)
    except Exception:
        return {"error": "फोटो का विवरण समझ नहीं आया, कृपया दोबारा कोशिश करें।"}

    if not isinstance(parsed, dict):
        return {"error": "फोटो का विवरण समझ नहीं आया, कृपया दोबारा कोशिश करें।"}

    if parsed.get("is_roof") is False:
        return {"is_roof": False}

    return {
        "is_roof": True,
        "roof_type": str(parsed.get("roof_type", "unknown")),
        "visible_colour": str(parsed.get("visible_colour", "unknown")),
        "visible_condition": parsed.get("visible_condition", []),
        "uncertain": parsed.get("uncertain", []),
    }


def _collect_allowed_numbers(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
) -> set[float]:
    """Collect every numeric literal present in calc_results, user_inputs, and chunk page citations."""
    allowed: set[float] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            allowed.add(float(obj))
            return
        if isinstance(obj, str):
            norm = obj.translate(_DEVANAGARI_TO_ASCII)
            # Strip known non-quantity document filenames like 1026804.pdf
            norm = norm.replace("1026804.pdf", " ")
            for m in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", norm):
                allowed.add(float(m.replace(",", "")))
            return
        if isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _walk(item)

    _walk(user_inputs)
    _walk(calc_results)
    for chunk in retrieved_chunks:
        for key in ("printed_page", "pdf_page"):
            _walk(chunk.get(key))
    return allowed


def _find_unallowed_numbers(text: str, allowed_numbers: set[float]) -> list[str]:
    """Extract numeric tokens (including Devanagari digits) and report any outside allowed_numbers."""
    norm = text.translate(_DEVANAGARI_TO_ASCII)
    # Ignore citation filenames like 1026804.pdf and line-leading list markers like "1. "
    norm = norm.replace("1026804.pdf", " ")
    norm = re.sub(r"(?m)^\s*\d+[.)]\s+", "", norm)

    bad: list[str] = []
    for token in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", norm):
        val = float(token.replace(",", ""))
        if not any(abs(val - ok) < 1e-6 for ok in allowed_numbers):
            bad.append(token)
    return bad


def _build_template_summary(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
) -> str:
    """Deterministic Hindi fallback summary built purely from calc_results (zero LLM text)."""
    options = calc_results.get("options", [])
    preferred = [o for o in options if o.get("budget_status") in {"fits", "may fit"}][:5]
    if not preferred:
        preferred = options[:3]

    lines = [
        f"आपकी {user_inputs.get('roof_area_sqft', '')} वर्ग फुट छत और Rs {user_inputs.get('budget_rs', '')} बजट के आधार पर मुख्य विकल्प:"
    ]
    for opt in preferred:
        src = opt.get("source") or {}
        src_file = src.get("doc", "Cool-Roof-Handbook.pdf")
        if src_file == "ndma_handbook":
            src_file = "Cool-Roof-Handbook.pdf"
        printed_page = src.get("printed_page", "")
        saving = opt.get("annual_saving_rs")
        if isinstance(saving, dict):
            saving_text = f"सालाना बचत (अनुमान): Rs {saving.get('min')} - Rs {saving.get('max')}"
        else:
            saving_text = "बचत का डेटा उपलब्ध नहीं है (saving data not available)"
        lines.append(
            f"- {opt.get('name_hi') or opt.get('name_en')}: "
            f"खर्च {opt.get('cost_display')}, अवधि {opt.get('lifespan')}, {saving_text} "
            f"(स्रोत: {src_file}, पृष्ठ {printed_page})"
        )
    lines.append("नोट: छत के प्रकार और शहर की जलवायु की जांच अभी सत्यापित नहीं है।")
    return "\n".join(lines)


def _format_prompt_payload(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
) -> str:
    compact_options = []
    for opt in calc_results.get("options", []):
        src = opt.get("source") or {}
        compact_options.append(
            {
                "id": opt.get("id"),
                "name_hi": opt.get("name_hi"),
                "name_en": opt.get("name_en"),
                "cost_display": opt.get("cost_display"),
                "budget_status": opt.get("budget_status"),
                "lifespan": opt.get("lifespan"),
                "needs_structural_check": opt.get("needs_structural_check"),
                "season_limit": opt.get("season_limit"),
                "annual_saving_rs": opt.get("annual_saving_rs"),
                "payback_years": opt.get("payback_years"),
                "saving_caveats": opt.get("saving_caveats"),
                "saving_source": opt.get("saving_source"),
                "source_file": "Cool-Roof-Handbook.pdf",
                "printed_page": src.get("printed_page"),
            }
        )

    qualitative_chunks = []
    for ch in retrieved_chunks:
        qualitative_chunks.append(
            {
                "source_file": ch.get("source_file"),
                "printed_page": ch.get("printed_page"),
                "option_id": ch.get("option_id"),
                "section": ch.get("section"),
                "text": ch.get("text"),
            }
        )

    payload = {
        "user_inputs": user_inputs,
        "compatibility_note": calc_results.get("compatibility_note"),
        "options_from_calculator": compact_options,
        "retrieved_chunks_for_qualitative_context_only": qualitative_chunks,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def explain_recommendations(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
    no_relevant_result: bool,
) -> str:
    """Explain retrieved qualitative guidance and calculator results in simple Hindi."""
    if no_relevant_result or not retrieved_chunks:
        return _NO_INFO_HI

    system_prompt = (
        "आप 'छत ठंडी' सलाहकार हैं जो राजस्थान के मकान मालिकों को सरल हिंदी (देवनागरी) में सलाह देते हैं।\n"
        "कड़े नियम:\n"
        "1. सरल और छोटे वाक्यों में लिखें। बुलेट पॉइंट्स के लिए '-' का उपयोग करें (1., 2. जैसे नंबर न लिखें)।\n"
        "2. केवल वही संख्याएं लिखें जो user_inputs या options_from_calculator में दी गई हैं "
        "(खर्च, अवधि, बचत, पेबैक, पृष्ठ संख्या)। retrieved_chunks के टेक्स्ट से कोई भी संख्या (जैसे GWh, %, तापमान, क्षेत्रफल) बिल्कुल न लें।\n"
        "3. retrieved_chunks का उपयोग केवल गुणात्मक जानकारी (कैसे काम करता है, फायदे, नुकसान, लगाने का तरीका) के लिए करें। लंबे उद्धरण न दें।\n"
        "4. हर विकल्प के साथ उसका स्रोत इस रूप में लिखें: (स्रोत: <file>, पृष्ठ <printed_page>)।\n"
        "5. जहां बचत के आंकड़े हैं वहां उसे 'अनुमान' कहें और options_from_calculator में दी गई अध्ययन की सीमाएं (caveats) दोहराएं। "
        "जहां 'saving data not available' है, वहां साफ लिखें कि बचत का डेटा उपलब्ध नहीं है और कोई संख्या न जोड़ें।\n"
        "6. अपनी तरफ से कोई नया विकल्प, कीमत, अवधि या सलाह न जोड़ें।"
    )

    payload_json = _format_prompt_payload(user_inputs, calc_results, retrieved_chunks)
    allowed_numbers = _collect_allowed_numbers(user_inputs, calc_results, retrieved_chunks)

    first_answer = _call_gemini_with_retry(
        contents=payload_json,
        system_instruction=system_prompt,
    )
    if first_answer is None:
        return _BUSY_MSG_HI

    bad_nums = _find_unallowed_numbers(first_answer, allowed_numbers)
    if not bad_nums:
        return first_answer

    # Retry once with a stricter instruction listing the disallowed numbers
    stricter_prompt = (
        f"{payload_json}\n\n"
        f"चेतावनी: आपके पिछले उत्तर में ये अमान्य संख्याएं थीं जो कैलकुलेटर में नहीं हैं: {bad_nums}। "
        "कृपया दोबारा लिखें और इन संख्याओं का उपयोग बिल्कुल न करें। केवल options_from_calculator की संख्याएं ही लिखें।"
    )
    second_answer = _call_gemini_with_retry(
        contents=stricter_prompt,
        system_instruction=system_prompt,
    )
    if second_answer is None:
        return _BUSY_MSG_HI

    bad_nums_retry = _find_unallowed_numbers(second_answer, allowed_numbers)
    if not bad_nums_retry:
        return second_answer

    return _build_template_summary(user_inputs, calc_results)
