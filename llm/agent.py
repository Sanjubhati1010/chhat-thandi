"""Gemini function-calling agent for Phase F (app_pages/ask.py).

Strictly limited to four offline Python tools:
- run_simulation
- calculate_options
- search_documents
- validation_status

Rules enforced:
- Pre-check with rag.retrieve.retrieve (no-information gate stays active)
- Max 5 tool calls per question; zero web access
- Numeric guard validates every number in the final answer against tool results + user inputs
- Deterministic summary fallback if numeric guard fails after 1 strict retry
- Fail closed on missing key / 429 / 5xx after retries + model fallback; never cache failures
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from google import genai
from google.genai import types

from calc.savings import calculate_options as calc_calculate_options
from llm.client import (
    _DEVANAGARI_TO_ASCII,
    _NO_INFO_HI,
    _find_unallowed_numbers,
    _get_api_key,
    _is_retryable_error,
    _load_settings,
    _sanitize_error,
)
from rag.retrieve import retrieve as rag_retrieve
from sim.engine import SimulationConfig, run_simulation as sim_run_simulation
from sim.layers import InnerBoundaryCondition, RoofAssembly, load_layers
from sim.metrics import compute_metrics
from ui.lab_logic import (
    LAB_BASELINE_SPECS,
    LAB_OPTION_SPECS,
    evaluate_all_lab_trust,
    fetch_jaipur_period_weather,
    parse_validation_verdict,
)

MAX_TOOL_CALLS = 5
ALLOWED_TOOL_NAMES: tuple[str, ...] = (
    "run_simulation",
    "calculate_options",
    "search_documents",
    "validation_status",
)

_UNAVAILABLE_HI = "अभी सर्वर व्यस्त है, कृपया थोड़ी देर बाद कोशिश करें"
_SCOPE_UNAVAILABLE_HI = "अभी इस सवाल की जांच नहीं हो पा रही, कृपया थोड़ी देर बाद कोशिश करें"
_NUMERIC_GUARD_RETRY_NOTE = (
    "पिछले उत्तर में कुछ ऐसे नंबर थे जो किसी भी टूल के परिणाम में नहीं थे: {bad}। "
    "दोबारा सरल हिंदी में जवाब दें और केवल उन्हीं नंबरों का उपयोग करें जो टूल के आउटपुट में आए हैं। कोई नया नंबर न जोड़ें।"
)

_AGENT_SYSTEM_INSTRUCTION = """
You are the Chhat Thandi roof cooling assistant answering homeowners in simple, clear Hindi (Devanagari).
Strict grounding rules:
1. You may ONLY call these 4 offline tools: search_documents, calculate_options, run_simulation, validation_status (max 5 tool calls total).
2. NEVER invent any cost, lifespan, saving percentage, kWh, temperature, humidity, COP, or page number from memory. Every number in your final answer MUST come verbatim from a tool result or user profile.
3. For options with "saving data not available" or disabled simulations, say so plainly — never estimate savings for unverified materials or fan/cooler homes.
4. Cite sources returned by tools as "(स्रोत: <source_file>, पृष्ठ <printed_page>)".
5. If tool outputs do not answer the user's question, answer exactly: "इस बारे में मेरे पास जानकारी नहीं है".
""".strip()

_logger = logging.getLogger(__name__)
_AGENT_CACHE: dict[str, "AgentResponse"] = {}


@dataclass
class ToolTraceItem:
    tool: str
    args: dict[str, Any]
    summary: str
    sources: list[str] = field(default_factory=list)
    ok: bool = True


@dataclass
class AgentResponse:
    status: str  # "ok" | "out_of_scope" | "unavailable" | "numeric_guard_fallback"
    answer: str
    trace: list[ToolTraceItem] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    tool_calls_count: int = 0
    numeric_guard_triggered: bool = False
    cached: bool = False


def _tool_declarations() -> types.Tool:
    """Explicit function-declaration schemas for the 4 allowed tools."""
    decls = [
        types.FunctionDeclaration(
            name="search_documents",
            description="Search NDMA Cool Roof Handbook and LBNL/IIIT field study chunks in local ChromaDB.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "query": {"type": "STRING", "description": "Search query in Hindi, Hinglish, or English."},
                    "doc_type": {"type": "STRING", "description": "Optional filter: handbook_option, handbook_general, or lbnl_report."},
                },
                "required": ["query"],
            },
        ),
        types.FunctionDeclaration(
            name="calculate_options",
            description="Compute budget fit, cost range, lifespan, safety flags, and LBNL paint savings (when AC) using calc/savings.py.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "roof_area_sqft": {"type": "NUMBER"},
                    "budget_rs": {"type": "NUMBER"},
                    "monthly_bill_rs": {"type": "NUMBER"},
                    "tariff_rs_per_kwh": {"type": "NUMBER"},
                    "roof_is_dark": {"type": "BOOLEAN"},
                    "insulated": {"type": "STRING", "description": "yes, no, or unknown"},
                    "cooling": {"type": "STRING", "description": "fan, cooler, or ac"},
                    "roof_type": {"type": "STRING", "description": "RCC flat, sloping, tin, or thatch"},
                },
            },
        ),
        types.FunctionDeclaration(
            name="run_simulation",
            description="Run offline 1-D thermal simulation vs bare concrete ONLY if option layers are verified and validation passed.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "option_id": {"type": "STRING", "description": "Layer option id, e.g. cool_roof_paint, mud_phuska."},
                    "month": {"type": "INTEGER", "description": "Optional Jaipur summer month (4, 5, or 6)."},
                },
                "required": ["option_id"],
            },
        ),
        types.FunctionDeclaration(
            name="validation_status",
            description="Inspect validation verdict in reports/validation_report.md and missing null properties in config/layers.yaml.",
            parameters={"type": "OBJECT", "properties": {}},
        ),
    ]
    return types.Tool(function_declarations=decls)


def _execute_tool(
    name: str,
    args: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[dict[str, Any], ToolTraceItem]:
    """Execute one whitelisted local Python tool cleanly with zero web access."""
    if name not in ALLOWED_TOOL_NAMES:
        payload = {"error": f"Tool '{name}' is not allowed."}
        return payload, ToolTraceItem(tool=name, args=args, summary="blocked unauthorized tool", ok=False)

    if name == "search_documents":
        q = str(args.get("query") or "")
        doc_type = args.get("doc_type")
        out = rag_retrieve(q, doc_type=doc_type)
        snippets = []
        cites: list[str] = []
        for ch in out.get("results", []):
            src_f = ch.get("source_file", "")
            page = ch.get("printed_page", "")
            if src_f and page != "":
                cite = f"{src_f}, पृष्ठ {page}"
                if cite not in cites:
                    cites.append(cite)
            snippets.append(
                {
                    "id": ch.get("id"),
                    "option_id": ch.get("option_id"),
                    "source_file": src_f,
                    "printed_page": page,
                    "score": ch.get("score"),
                    "text": ch.get("text", "")[:900],
                }
            )
        payload = {
            "no_relevant_result": bool(out.get("no_relevant_result")),
            "matched_by": out.get("matched_by"),
            "results": snippets,
        }
        trace = ToolTraceItem(
            tool=name,
            args={"query": q, "doc_type": doc_type},
            summary=f"{len(snippets)} chunks (no_relevant={payload['no_relevant_result']})",
            sources=cites,
            ok=True,
        )
        return payload, trace

    if name == "calculate_options":
        area = args.get("roof_area_sqft", profile.get("area_sqft"))
        budget = args.get("budget_rs", profile.get("budget_rs"))
        bill = args.get("monthly_bill_rs", profile.get("monthly_bill_rs"))
        tariff = args.get("tariff_rs_per_kwh", profile.get("tariff"))
        if area is None or budget is None or bill is None or tariff is None:
            payload = {"error": "Missing required RoofProfile numbers (area, budget, monthly_bill, tariff)."}
            return payload, ToolTraceItem(tool=name, args=args, summary="missing user numbers", ok=False)

        res = calc_calculate_options(
            roof_area_sqft=float(area),
            budget_rs=float(budget),
            monthly_bill_rs=float(bill),
            tariff_rs_per_kwh=float(tariff),
            roof_is_dark=bool(args.get("roof_is_dark", profile.get("dark", False))),
            insulated=str(args.get("insulated", profile.get("insulated", "no"))),
            cooling=str(args.get("cooling", profile.get("cooling", "fan"))),
            roof_type=str(args.get("roof_type", profile.get("roof_type", "RCC flat"))),
        )
        compact_opts = []
        cites = []
        for o in res["options"]:
            src = o.get("source") or {}
            pp = src.get("printed_page")
            if pp is not None:
                cite = f"Cool-Roof-Handbook.pdf, पृष्ठ {pp}"
                if cite not in cites:
                    cites.append(cite)
            compact_opts.append(
                {
                    "id": o["id"],
                    "name_hi": o["name_hi"],
                    "name_en": o["name_en"],
                    "budget_status": o["budget_status"],
                    "cost_display": o["cost_display"],
                    "total_cost_min": o["total_cost_min"],
                    "total_cost_max": o["total_cost_max"],
                    "lifespan": o["lifespan"],
                    "annual_saving_rs": o["annual_saving_rs"],
                    "payback_upper_bound_years": o.get("payback_upper_bound_years"),
                    "break_even_cost_per_sqft_min": o.get("break_even_cost_per_sqft_min"),
                    "break_even_cost_per_sqft_max": o.get("break_even_cost_per_sqft_max"),
                    "printed_page": pp,
                }
            )
        payload = {
            "options": compact_opts,
            "safety_notes": res.get("safety_notes", []),
            "bill_sanity_warning": res.get("bill_sanity_warning"),
        }
        trace = ToolTraceItem(
            tool=name,
            args={"area": area, "budget": budget, "cooling": args.get("cooling", profile.get("cooling"))},
            summary=f"{len(compact_opts)} options calculated",
            sources=cites,
            ok=True,
        )
        return payload, trace

    if name == "validation_status":
        ok_val, verdict = parse_validation_verdict()
        trust_map = evaluate_all_lab_trust()
        verified_ids = [k for k, v in trust_map.items() if v.verified]
        payload = {
            "validation_passed": ok_val,
            "verdict": verdict,
            "verified_options": verified_ids,
            "unverified_options_count": len(trust_map) - len(verified_ids),
        }
        trace = ToolTraceItem(
            tool=name,
            args={},
            summary=f"validation_passed={ok_val}, verified={len(verified_ids)}",
            sources=["reports/validation_report.md", "config/layers.yaml"],
            ok=True,
        )
        return payload, trace

    if name == "run_simulation":
        option_id = str(args.get("option_id") or "")
        month = args.get("month")
        trust_map = evaluate_all_lab_trust()
        st_obj = trust_map.get(option_id)
        if st_obj is None:
            payload = {"status": "unknown_option", "option_id": option_id}
            return payload, ToolTraceItem(tool=name, args=args, summary="unknown option_id", ok=False)
        if not st_obj.verified:
            payload = {
                "status": "disabled",
                "option_id": option_id,
                "validation_passed": st_obj.validation_passed,
                "validation_verdict": st_obj.validation_verdict,
                "missing_properties": list(st_obj.missing_properties),
                "unsourced_layers": list(st_obj.unsourced_layers),
            }
            return payload, ToolTraceItem(
                tool=name,
                args={"option_id": option_id},
                summary=f"disabled (missing={len(st_obj.missing_properties)}, val_ok={st_obj.validation_passed})",
                sources=["config/layers.yaml", "reports/validation_report.md"],
                ok=False,
            )

        # Offline weather lookup strictly (allow_network=False) — zero web access
        try:
            weather = fetch_jaipur_period_weather(month, allow_network=False)
        except Exception as exc:
            payload = {"status": "offline_cache_miss", "error": str(exc)}
            return payload, ToolTraceItem(tool=name, args=args, summary="offline weather cache miss", ok=False)

        layers_map = load_layers()
        spec_map = {sp.id: sp for sp in (LAB_BASELINE_SPECS + LAB_OPTION_SPECS)}
        sp = spec_map[option_id]
        base_sp = LAB_BASELINE_SPECS[0]
        cooling = str(profile.get("cooling", "fan"))
        inner_t = 26.0 if cooling == "ac" else 29.0
        inner_bc = InnerBoundaryCondition(mode="constant", air_temp_C=inner_t)
        cfg = SimulationConfig(dt_seconds=300.0, target_dx_m=0.005, spinup_days=3)

        base_m = compute_metrics(
            sim_run_simulation(RoofAssembly([layers_map[x] for x in base_sp.layer_ids], inner_bc), weather, cfg),
            degree_hour_base_C=35.0,
        )
        opt_m = compute_metrics(
            sim_run_simulation(RoofAssembly([layers_map[x] for x in sp.layer_ids], inner_bc), weather, cfg),
            degree_hour_base_C=35.0,
        )
        payload = {
            "status": "ok",
            "option_id": option_id,
            "peak_outer_surface_temp_C": round(float(opt_m["peak_outer_surface_temp_C"]), 2),
            "peak_inner_surface_temp_C": round(float(opt_m["peak_inner_surface_temp_C"]), 2),
            "inner_peak_drop_vs_concrete_C": round(
                float(base_m["peak_inner_surface_temp_C"]) - float(opt_m["peak_inner_surface_temp_C"]),
                2,
            ),
            "hours_inner_above_35C": round(float(opt_m["hours_inner_above_35C"]), 1),
            "roof_heat_gain_kWh_m2_day": round(float(opt_m["roof_heat_gain_kWh_m2_day"]), 3),
        }
        trace = ToolTraceItem(
            tool=name,
            args={"option_id": option_id, "month": month},
            summary=f"peak_inner={payload['peak_inner_surface_temp_C']} C",
            sources=["data_cache/ (Open-Meteo CC BY 4.0)", "config/layers.yaml"],
            ok=True,
        )
        return payload, trace

    return {"error": "Unhandled tool"}, ToolTraceItem(tool=name, args=args, summary="error", ok=False)


def _collect_tool_allowed_numbers(
    profile: dict[str, Any],
    tool_payloads: list[dict[str, Any]],
) -> set[float]:
    """Collect every allowed number from user profile + executed tool outputs."""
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
            for k, v in obj.items():
                if k in {"saving_caveats", "saving_source", "caveats", "error"}:
                    continue
                _walk(v)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _walk(item)

    _walk(profile)
    for p in tool_payloads:
        _walk(p)
    return allowed


def _build_deterministic_summary(tool_payloads: list[dict[str, Any]], trace: list[ToolTraceItem]) -> str:
    """Build a purely deterministic Hindi fallback summary from executed tool outputs."""
    lines = ["टूल जांच के आधार पर मुख्य जानकारी:"]
    added = False

    for tr, payload in zip(trace, tool_payloads):
        if tr.tool == "calculate_options" and isinstance(payload.get("options"), list):
            fits = [o for o in payload["options"] if o.get("budget_status") in {"fits", "may fit"}][:4]
            for o in fits:
                added = True
                saving_txt = (
                    f"₹{o['annual_saving_rs']['min']}–₹{o['annual_saving_rs']['max']}/वर्ष (अनुमान)"
                    if isinstance(o.get("annual_saving_rs"), dict)
                    else str(o.get("annual_saving_rs"))
                )
                lines.append(
                    f"- {o['name_hi']}: खर्च {o['cost_display']}, उम्र {o['lifespan']}, बचत: {saving_txt} (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ {o.get('printed_page', '-')})"
                )
        elif tr.tool == "validation_status":
            added = True
            lines.append(f"- भौतिकी सत्यापन स्थिति: {payload.get('verdict', '-')}")
        elif tr.tool == "run_simulation":
            added = True
            if payload.get("status") == "ok":
                lines.append(
                    f"- सिमुलेशन ({payload['option_id']}): भीतरी अधिकतम तापमान {payload['peak_inner_surface_temp_C']}°C, कमी {payload['inner_peak_drop_vs_concrete_C']}°C।"
                )
            else:
                lines.append(f"- सिमुलेशन अभी उपलब्ध नहीं है ({payload.get('status')})।")
        elif tr.tool == "search_documents" and payload.get("results"):
            added = True
            top = payload["results"][0]
            lines.append(
                f"- दस्तावेज़ संदर्भ (स्रोत: {top.get('source_file')}, पृष्ठ {top.get('printed_page')}): {top.get('option_id') or 'सामान्य जानकारी'}।"
            )

    if not added:
        return _NO_INFO_HI
    return "\n".join(lines)


def _generate_with_retry(
    client: Any,
    *,
    contents: Any,
    gen_config: types.GenerateContentConfig,
    settings: dict[str, Any],
    api_key: str,
) -> Any | None:
    llm_cfg = settings.get("llm", {})
    primary = llm_cfg["model"]
    fallbacks = list(llm_cfg.get("fallback_models") or [])
    if not fallbacks and llm_cfg.get("fallback_model"):
        fallbacks = [llm_cfg["fallback_model"]]
    max_retries = int(llm_cfg.get("max_retries", 3))
    base_delay = float(llm_cfg.get("retry_delay_seconds", 1.5))

    for model_name in [primary] + fallbacks:
        for attempt in range(max_retries):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=gen_config,
                )
            except Exception as exc:
                safe_msg = _sanitize_error(exc, api_key)
                _logger.warning("Agent Gemini error (%s attempt %d): %s", model_name, attempt + 1, safe_msg)
                if _is_retryable_error(exc) and attempt < max_retries - 1:
                    time.sleep(base_delay * (2**attempt))
                    continue
                if _is_retryable_error(exc):
                    break
                return None
    return None


def _extract_function_calls(resp: Any) -> list[Any]:
    calls = getattr(resp, "function_calls", None)
    if calls:
        return list(calls)
    cands = getattr(resp, "candidates", None) or []
    if cands:
        content = getattr(cands[0], "content", None)
        parts = getattr(content, "parts", None) or []
        found = [getattr(p, "function_call", None) for p in parts if getattr(p, "function_call", None) is not None]
        if found:
            return found
    return []


def _cache_key(question: str, profile: dict[str, Any]) -> str:
    return json.dumps({"q": " ".join(question.strip().lower().split()), "p": profile}, sort_keys=True, ensure_ascii=False)


def run_agent(
    question: str,
    *,
    profile: dict[str, Any] | None = None,
    use_cache: bool = True,
) -> AgentResponse:
    """Run Gemini tool-calling agent strictly offline-safe with pre-gate, tool cap=5, and numeric guard."""
    prof = dict(profile or {})
    q_clean = question.strip()
    if not q_clean:
        return AgentResponse(status="out_of_scope", answer=_NO_INFO_HI)

    key = _cache_key(q_clean, prof)
    if use_cache and key in _AGENT_CACHE:
        cached_resp = _AGENT_CACHE[key]
        return AgentResponse(
            status=cached_resp.status,
            answer=cached_resp.answer,
            trace=list(cached_resp.trace),
            sources=list(cached_resp.sources),
            tool_calls_count=cached_resp.tool_calls_count,
            numeric_guard_triggered=cached_resp.numeric_guard_triggered,
            cached=True,
        )

    # 1. Pre-check with existing retrieval gate
    gate = rag_retrieve(q_clean)
    if gate.get("llm_unavailable"):
        return AgentResponse(status="unavailable", answer=_SCOPE_UNAVAILABLE_HI)
    if gate.get("no_relevant_result"):
        return AgentResponse(status="out_of_scope", answer=_NO_INFO_HI)

    # 2. Fail closed if API key is missing
    api_key = _get_api_key()
    if not api_key:
        return AgentResponse(status="unavailable", answer=_UNAVAILABLE_HI)

    settings = _load_settings()
    client = genai.Client(api_key=api_key)
    tool_spec = _tool_declarations()

    profile_summary = json.dumps(prof, ensure_ascii=False, sort_keys=True)
    contents: list[Any] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=f"User RoofProfile: {profile_summary}\n\nQuestion: {q_clean}")],
        )
    ]

    trace: list[ToolTraceItem] = []
    tool_payloads: list[dict[str, Any]] = []
    all_sources: list[str] = []
    calls_executed = 0
    final_answer_text: str | None = None

    # Allow up to MAX_TOOL_CALLS + 2 turns (tool steps + final text synthesis)
    for _ in range(MAX_TOOL_CALLS + 2):
        tools_enabled = calls_executed < MAX_TOOL_CALLS
        if tools_enabled:
            gen_cfg = types.GenerateContentConfig(
                system_instruction=_AGENT_SYSTEM_INSTRUCTION,
                temperature=0.0,
                tools=[tool_spec],
                tool_config=types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode="AUTO")
                ),
            )
        else:
            gen_cfg = types.GenerateContentConfig(
                system_instruction=_AGENT_SYSTEM_INSTRUCTION,
                temperature=0.0,
            )
        resp = _generate_with_retry(
            client,
            contents=contents,
            gen_config=gen_cfg,
            settings=settings,
            api_key=api_key,
        )
        if resp is None:
            return AgentResponse(
                status="unavailable",
                answer=_UNAVAILABLE_HI,
                trace=trace,
                sources=all_sources,
                tool_calls_count=calls_executed,
            )

        cands = getattr(resp, "candidates", None) or []
        if cands and getattr(cands[0], "content", None) is not None:
            contents.append(cands[0].content)

        fn_calls = _extract_function_calls(resp)
        if not fn_calls:
            final_answer_text = (getattr(resp, "text", None) or "").strip()
            break

        response_parts: list[types.Part] = []
        for fc in fn_calls:
            fc_name = str(getattr(fc, "name", "") or "")
            fc_args = dict(getattr(fc, "args", None) or {})
            if calls_executed >= MAX_TOOL_CALLS:
                err_payload = {
                    "error": f"Tool call budget exceeded (max {MAX_TOOL_CALLS} calls reached). Summarize from gathered results without calling more tools."
                }
                response_parts.append(types.Part.from_function_response(name=fc_name, response=err_payload))
                continue

            calls_executed += 1
            payload, tr = _execute_tool(fc_name, fc_args, prof)
            trace.append(tr)
            tool_payloads.append(payload)
            for s_item in tr.sources:
                if s_item not in all_sources:
                    all_sources.append(s_item)
            response_parts.append(types.Part.from_function_response(name=fc_name, response=payload))

        contents.append(types.Content(role="user", parts=response_parts))

    if not final_answer_text:
        fallback_txt = _build_deterministic_summary(tool_payloads, trace)
        return AgentResponse(
            status="numeric_guard_fallback" if trace else "unavailable",
            answer=fallback_txt if trace else _UNAVAILABLE_HI,
            trace=trace,
            sources=all_sources,
            tool_calls_count=calls_executed,
            numeric_guard_triggered=bool(trace),
        )

    # 3. Numeric guard across user inputs + all tool outputs
    allowed_nums = _collect_tool_allowed_numbers(prof, tool_payloads)
    bad = _find_unallowed_numbers(final_answer_text, allowed_nums)
    if bad:
        retry_contents = list(contents) + [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=_NUMERIC_GUARD_RETRY_NOTE.format(bad=", ".join(bad)))],
            )
        ]
        retry_cfg = types.GenerateContentConfig(
            system_instruction=_AGENT_SYSTEM_INSTRUCTION,
            temperature=0.0,
        )
        retry_resp = _generate_with_retry(
            client,
            contents=retry_contents,
            gen_config=retry_cfg,
            settings=settings,
            api_key=api_key,
        )
        retry_text = (getattr(retry_resp, "text", None) or "").strip() if retry_resp is not None else ""
        if retry_text and not _find_unallowed_numbers(retry_text, allowed_nums):
            final_answer_text = retry_text
        else:
            fallback_txt = _build_deterministic_summary(tool_payloads, trace)
            # Never cache numeric-guard fallback errors
            return AgentResponse(
                status="numeric_guard_fallback",
                answer=fallback_txt,
                trace=trace,
                sources=all_sources,
                tool_calls_count=calls_executed,
                numeric_guard_triggered=True,
            )

    result = AgentResponse(
        status="ok",
        answer=final_answer_text,
        trace=trace,
        sources=all_sources,
        tool_calls_count=calls_executed,
        numeric_guard_triggered=False,
        cached=False,
    )
    if use_cache:
        _AGENT_CACHE[key] = result
    return result
