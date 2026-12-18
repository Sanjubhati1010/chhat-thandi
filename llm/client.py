"""Gemini LLM client for Chhat Thandi.

This is the ONLY module in the project that communicates with an LLM provider.
Exposes strictly three public functions:
- describe_roof_photo(image_bytes, mime_type) -> dict
- explain_recommendations(user_inputs, calc_results, retrieved_chunks, no_relevant_result) -> str
- is_question_in_scope(question) -> bool | None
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
_AI_UNAVAILABLE_BANNER = "AI की व्याख्या अभी उपलब्ध नहीं है"
_DEVANAGARI_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")

_logger = logging.getLogger(__name__)
_SCOPE_CACHE: dict[str, bool] = {}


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
    temperature: float | None = None,
) -> str | None:
    """Call primary model with exponential backoff (max_retries), then fallback models."""
    settings = _load_settings()
    llm_cfg = settings.get("llm", {})
    primary_model = llm_cfg["model"]
    fallback_models: list[str] = list(llm_cfg.get("fallback_models") or [])
    if not fallback_models and llm_cfg.get("fallback_model"):
        fallback_models = [llm_cfg["fallback_model"]]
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
    if temperature is not None:
        config_kwargs["temperature"] = temperature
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

    for fb_model in fallback_models:
        try:
            resp = client.models.generate_content(
                model=fb_model,
                contents=contents,
                config=gen_config,
            )
            return (resp.text or "").strip()
        except Exception as exc:
            _logger.warning(
                "Gemini fallback call failed (%s): %s",
                fb_model,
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
        return {"error": _AI_UNAVAILABLE_BANNER}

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


def _resolve_option_source_file(
    opt: dict[str, Any],
    calc_results: dict[str, Any],
    chunk_by_opt_id: dict[str, dict[str, Any]],
) -> str:
    """Resolve source_file from retrieved chunk metadata first, then calc source_docs."""
    oid = opt.get("id")
    if oid and oid in chunk_by_opt_id and chunk_by_opt_id[oid].get("source_file"):
        return str(chunk_by_opt_id[oid]["source_file"])

    src = opt.get("source") or {}
    doc_key = src.get("doc")
    source_docs = calc_results.get("source_docs") or {}
    if doc_key and doc_key in source_docs and source_docs[doc_key].get("file"):
        return Path(source_docs[doc_key]["file"]).name
    return str(doc_key or "unknown")


def _collect_allowed_numbers(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
    response_text: str = "",
) -> set[float]:
    """Collect allowed numeric literals from user_inputs, calc numbers, and cited chunk pages.

    Excludes numbers that appear only inside saving_caveats, saving_source, or raw study text.
    Citation page numbers are allowed only for retrieved chunks whose option is mentioned in response_text.
    """
    allowed: set[float] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            allowed.add(float(obj))
            return
        if isinstance(obj, str):
            norm = obj.translate(_DEVANAGARI_TO_ASCII).replace("₹", "")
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

    calc_numeric_fields = (
        "total_cost_min",
        "total_cost_max",
        "cost_display",
        "lifespan",
        "lifespan_min_years",
        "lifespan_max_years",
        "annual_saving_kwh_min",
        "annual_saving_kwh_max",
        "annual_saving_rs_min",
        "annual_saving_rs_max",
        "annual_saving_rs",
        "payback_years",
        "payback_upper_bound_years",
        "payback_upper_bound_label",
        "break_even_cost_per_sqft_min",
        "break_even_cost_per_sqft_max",
        "break_even_label",
        "break_even_note_hi",
    )

    opt_aliases: dict[str, set[str]] = {}
    for opt in calc_results.get("options", []):
        for field in calc_numeric_fields:
            _walk(opt.get(field))
        oid = opt.get("id")
        if oid:
            names: set[str] = {str(oid).lower()}
            for key in ("name_en", "name_hi"):
                raw_name = str(opt.get(key) or "").strip().lower()
                if raw_name:
                    names.add(raw_name)
                    # Also match base name before parenthetical details
                    base_name = raw_name.split("(")[0].strip()
                    if base_name:
                        names.add(base_name)
            opt_aliases[oid] = names

    resp_low = response_text.lower()
    for chunk in retrieved_chunks:
        oid = chunk.get("option_id")
        if not oid:
            continue
        aliases = set(opt_aliases.get(oid, {str(oid).lower()}))
        if chunk.get("option_name"):
            aliases.add(str(chunk["option_name"]).strip().lower())
        if any(alias and alias in resp_low for alias in aliases):
            _walk(chunk.get("printed_page"))

    return allowed


def _is_number_allowed(val: float, allowed_numbers: set[float]) -> bool:
    for ok in allowed_numbers:
        if abs(val - ok) < 1e-6:
            return True
        if val.is_integer() and int(val) == round(ok):
            return True
    return False


def _find_unallowed_numbers(text: str, allowed_numbers: set[float]) -> list[str]:
    """Extract numeric tokens (stripping ₹, commas, Devanagari digits) and report unallowed ones."""
    norm = text.translate(_DEVANAGARI_TO_ASCII).replace("₹", "")
    norm = norm.replace("1026804.pdf", " ")
    norm = re.sub(r"(?m)^\s*\d+[.)]\s+", "", norm)

    bad: list[str] = []
    for token in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", norm):
        val = float(token.replace(",", ""))
        if not _is_number_allowed(val, allowed_numbers):
            bad.append(token)
    return bad


def _build_template_summary(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]] | None = None,
) -> str:
    """Deterministic Hindi fallback summary built purely from calc_results (zero LLM text)."""
    chunk_by_opt_id = {
        ch["option_id"]: ch for ch in (retrieved_chunks or []) if ch.get("option_id")
    }
    options = calc_results.get("options", [])
    preferred = [o for o in options if o.get("budget_status") in {"fits", "may fit"}][:5]

    lines = [
        f"आपकी {user_inputs.get('roof_area_sqft', '')} वर्ग फुट छत और Rs {user_inputs.get('budget_rs', '')} बजट के आधार पर मुख्य विकल्प:"
    ]
    if not preferred:
        lines.append("दिए गए बजट और छत सुरक्षा जांच के अनुसार अभी कोई उपयुक्त विकल्प नहीं मिला।")
    for opt in preferred:
        src = opt.get("source") or {}
        src_file = _resolve_option_source_file(opt, calc_results, chunk_by_opt_id)
        printed_page = src.get("printed_page", "")
        status = opt.get("budget_status")
        status_note = (
            "बजट में फिट (fits)"
            if status == "fits"
            else f"बजट में आ सकता है — वास्तविक कोटेशन पर निर्भर ({opt.get('budget_note') or opt.get('cost_display')})"
        )
        saving = opt.get("annual_saving_rs")
        if isinstance(saving, dict):
            saving_text = f"सालाना बचत (अनुमान): Rs {saving.get('min')} - Rs {saving.get('max')}"
            if opt.get("payback_upper_bound_label"):
                saving_text += f", पेबैक: {opt.get('payback_upper_bound_label')}"
            if opt.get("break_even_note_hi"):
                saving_text += f", {opt.get('break_even_note_hi')}"
        elif isinstance(saving, str) and "fan/cooler" in saving.lower():
            saving_text = saving
        else:
            saving_text = "बचत का डेटा उपलब्ध नहीं है (saving data not available)"
        lines.append(
            f"- {opt.get('name_hi') or opt.get('name_en')}: "
            f"खर्च {opt.get('cost_display')} ({status_note}), अवधि {opt.get('lifespan')}, {saving_text} "
            f"(स्रोत: {src_file}, पृष्ठ {printed_page})"
        )
    lines.append("नोट: छत के प्रकार और शहर की जलवायु की जांच अभी सत्यापित नहीं है।")
    return "\n".join(lines)


def _format_prompt_payload(
    user_inputs: dict[str, Any],
    calc_results: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
) -> str:
    chunk_by_opt_id = {ch["option_id"]: ch for ch in retrieved_chunks if ch.get("option_id")}
    compact_options = []
    for opt in calc_results.get("options", []):
        if opt.get("budget_status") not in {"fits", "may fit"}:
            continue
        src = opt.get("source") or {}
        compact_options.append(
            {
                "id": opt.get("id"),
                "name_hi": opt.get("name_hi"),
                "name_en": opt.get("name_en"),
                "cost_display": opt.get("cost_display"),
                "budget_status": opt.get("budget_status"),
                "budget_note": opt.get("budget_note"),
                "lifespan": opt.get("lifespan"),
                "needs_structural_check": opt.get("needs_structural_check"),
                "season_limit": opt.get("season_limit"),
                "annual_saving_rs": opt.get("annual_saving_rs"),
                "payback_years": opt.get("payback_years"),
                "payback_upper_bound_label": opt.get("payback_upper_bound_label"),
                "payback_upper_bound_note": opt.get("payback_upper_bound_note"),
                "break_even_cost_per_sqft_min": opt.get("break_even_cost_per_sqft_min"),
                "break_even_cost_per_sqft_max": opt.get("break_even_cost_per_sqft_max"),
                "break_even_label": opt.get("break_even_label"),
                "break_even_note_hi": opt.get("break_even_note_hi"),
                "source_file": _resolve_option_source_file(opt, calc_results, chunk_by_opt_id),
                "printed_page": src.get("printed_page"),
            }
        )

    qualitative_chunks = [
        {
            "source_file": ch.get("source_file"),
            "printed_page": ch.get("printed_page"),
            "option_id": ch.get("option_id"),
            "section": ch.get("section"),
            "text": ch.get("text"),
        }
        for ch in retrieved_chunks
    ]

    payload = {
        "user_inputs": user_inputs,
        "compatibility_note": calc_results.get("compatibility_note"),
        "suitable_options_from_calculator": compact_options,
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
        "2. केवल वही संख्याएं लिखें जो user_inputs या suitable_options_from_calculator में दी गई हैं "
        "(खर्च, अवधि, बचत, पेबैक, पृष्ठ संख्या)। retrieved_chunks के टेक्स्ट से कोई भी संख्या (जैसे GWh, %, तापमान, क्षेत्रफल) बिल्कुल न लें।\n"
        "3. retrieved_chunks का उपयोग केवल गुणात्मक जानकारी (कैसे काम करता है, फायदे, नुकसान, लगाने का तरीका) के लिए करें। लंबे उद्धरण न दें।\n"
        "   यदि उपयोगकर्ता के प्रश्न का कोई हिस्सा दिए गए विकल्प या retrieved_chunks के टेक्स्ट में नहीं मिलता, तो उस हिस्से का उत्तर ठीक यही दें: \"इस बारे में मेरे पास जानकारी नहीं है\"। सामान्य जानकारी से कभी उत्तर न दें।\n"
        "4. हर विकल्प के साथ उसका स्रोत इस रूप में लिखें: (स्रोत: <source_file>, पृष्ठ <printed_page>)।\n"
        "5. बजट नियम: किसी विकल्प को 'बजट में फिट' (fits the budget) तभी कहें जब budget_status == 'fits' हो। "
        "यदि budget_status == 'may fit' है, तो साफ लिखें कि खर्च वास्तविक कोटेशन पर निर्भर करेगा और अधिकतम सीमा (upper limit) बताएं। "
        "जो विकल्प suitable_options_from_calculator में नहीं हैं (जैसे over_budget या not_recommended_without_structural_check), उन्हें बिल्कुल सुझाएं नहीं।\n"
        "6. जहां बचत के आंकड़े हैं वहां उसे 'अनुमान' कहें और payback_upper_bound_label / payback_upper_bound_note व break_even_note_hi लिखें। "
        "अध्ययन के प्रतिशत या caveat टेक्स्ट (Do not restate study percentages or caveat text) बिल्कुल न लिखें; ऐप उन्हें अलग से दिखाता है। "
        "जहां 'saving data not available' या 'saving not estimated for fan/cooler homes' है, वहां साफ लिखें कि बचत का अनुमान उपलब्ध नहीं है और कोई संख्या न जोड़ें।\n"
        "7. अपनी तरफ से कोई नया विकल्प, कीमत, अवधि या सलाह न जोड़ें।"
    )

    payload_json = _format_prompt_payload(user_inputs, calc_results, retrieved_chunks)

    first_answer = _call_gemini_with_retry(
        contents=payload_json,
        system_instruction=system_prompt,
    )
    if first_answer is None:
        return f"{_AI_UNAVAILABLE_BANNER}\n\n{_build_template_summary(user_inputs, calc_results, retrieved_chunks)}"

    allowed_first = _collect_allowed_numbers(
        user_inputs, calc_results, retrieved_chunks, response_text=first_answer
    )
    bad_nums = _find_unallowed_numbers(first_answer, allowed_first)
    if not bad_nums:
        return first_answer

    stricter_prompt = (
        f"{payload_json}\n\n"
        f"चेतावनी: आपके पिछले उत्तर में ये अमान्य संख्याएं थीं जो कैलकुलेटर में नहीं हैं: {bad_nums}। "
        "कृपया दोबारा लिखें और इन संख्याओं का उपयोग बिल्कुल न करें। केवल suitable_options_from_calculator की संख्याएं ही लिखें।"
    )
    second_answer = _call_gemini_with_retry(
        contents=stricter_prompt,
        system_instruction=system_prompt,
    )
    if second_answer is None:
        return f"{_AI_UNAVAILABLE_BANNER}\n\n{_build_template_summary(user_inputs, calc_results, retrieved_chunks)}"

    allowed_retry = _collect_allowed_numbers(
        user_inputs, calc_results, retrieved_chunks, response_text=second_answer
    )
    bad_nums_retry = _find_unallowed_numbers(second_answer, allowed_retry)
    if not bad_nums_retry:
        return second_answer

    return _build_template_summary(user_inputs, calc_results, retrieved_chunks)


def is_question_in_scope(question: str) -> bool | None:
    """Check via Gemini (YES/NO) whether an anchored question is about roof cooling.

    Returns True (YES), False (NO), or None when the LLM is unavailable/errored.
    Caches only valid YES/NO answers; never caches None failures.
    """
    q_key = " ".join((question or "").strip().lower().split())
    if not q_key:
        return False
    if q_key in _SCOPE_CACHE:
        return _SCOPE_CACHE[q_key]

    scope_prompt = (
        "Is this question about keeping a house roof cool, roof cooling materials, "
        "roof heat, or electricity saving from roof cooling? Answer strictly ONE word: YES or NO.\n"
        "Questions about maintenance, precautions, safety checks before installing, cost, "
        "lifespan, or how to apply any roof-cooling option are YES.\n"
        "Examples of YES:\n"
        "- 'reflective coating lagane ka sahi tarika kya hai'\n"
        "- 'cool roof lagane se pehle chhat par kya check karna zaroori hai'\n"
        "- 'गर्मी से बचाव के लिए छत की देखभाल और सावधानी क्या रखें'\n"
        "- 'bamboo shade ki umar aur kharch kitna hota hai'\n"
        "- 'is chhat ki safai aur dekhbhal kaise karni chahiye'\n"
        "- 'what safety precautions apply to roof cooling installations'\n"
        "Examples of NO:\n"
        "- 'mobile tower lagwane ke liye chhat kiraye par dena hai'\n"
        "- 'ghar ki boundary wall par railing ka kharch'\n"
        "- 'kitchen chimney lagwane ka rate kya hai'\n"
        "- 'छत पर कूलर रखने का स्टैंड कितने का आता है'\n"
        "- 'submersible water pump repair cost in Jaipur'\n"
        "- 'chhat par badminton khelne ke liye lighting lagwani hai'"
    )
    raw_text = _call_gemini_with_retry(
        contents=f"Question: {question.strip()}",
        system_instruction=scope_prompt,
        temperature=0.0,
    )
    if raw_text is None:
        return None

    tokens = re.findall(r"\b(YES|NO)\b", raw_text.strip().upper())
    if tokens and tokens[0] == "NO":
        _SCOPE_CACHE[q_key] = False
        return False
    if tokens and tokens[0] == "YES":
        _SCOPE_CACHE[q_key] = True
        return True
    return None
