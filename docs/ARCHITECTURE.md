# System Architecture — छत ठंडी (Chhat Thandi)

## 1. High-Level Structure
Chhat Thandi is organized into clean, isolated layers separating UI, deterministic calculations, document retrieval, LLM calls, and 1-D thermal simulation:

```text
app.py                          # Multi-page Streamlit router (st.navigation) + shared header & lang toggle
├── app_pages/                  # Renamed from pages/ to prevent Streamlit legacy v1 auto-discovery
│   ├── home.py                 # Landing page, verified vs estimate table, session profile banner
│   ├── advisor.py              # Core Hindi-first roof calculator + RAG + Gemini explanation + safety box
│   ├── lab.py                  # [flag: features.lab] 1-D physics comparison + Plotly charts + trust badges
│   ├── risk.py                 # [flag: features.risk] 10,000-trial Monte Carlo + Tornado sensitivity
│   ├── ask.py                  # [flag: features.ask] Grounded 4-tool Gemini agent + trace expander
│   ├── evidence.py             # [flag: features.evidence] Validation report, licenses, limits, page table
│   └── about.py                # Credits, limitations, privacy policy, session RoofProfile view
├── ui/
│   ├── theme.py                # Light palette (#FBF7F0 / #1F4E79 / #E8A33D), WCAG AA, 390px CSS
│   ├── components.py           # card, badge, metric_tile, section_header, warning_callout, source_chip
│   ├── state.py                # RoofProfile dataclass (session-only) & config/settings.yaml flag reader
│   ├── strings.py              # Centralized "hi" & "en" copy dictionary
│   └── lab_logic.py            # Validation verdict parser, stack trust gating, COP vs LBNL separation
├── calc/savings.py             # Pure Python deterministic cost, budget status, break-even & LBNL savings
├── rag/
│   ├── ingest.py               # NDMA Handbook + LBNL PDF chunker -> chroma_db/ (MiniLM-L12-v2)
│   └── retrieve.py             # Hybrid retrieval v3 (regex -> alias -> domain anchor + LLM gate -> vectors)
├── llm/
│   ├── client.py               # Gemini 3 public funcs (photo, explain, scope) + retry/fallback + num guard
│   └── agent.py                # Grounded Gemini tool agent (4 offline tools, cap=5, tool numeric guard)
├── sim/
│   ├── weather.py              # Open-Meteo historical archive client (CC BY 4.0) + data_cache/ offline cache
│   ├── layers.py               # config/layers.yaml loader & strict non-null RoofAssembly validator
│   ├── engine.py               # Pure-NumPy 1-D implicit finite-volume solver + Berdahl-Martin sky LW
│   ├── metrics.py              # Hourly/daily extrema, hours >35 C, kWh/m2/day, degree-hour reduction
│   └── montecarlo.py           # Vectorized N=10,000 Monte Carlo + Spearman Tornado rank correlations
├── config/
│   ├── settings.yaml           # LLM models, embedding model, retrieval threshold, feature flags
│   ├── materials.yaml          # 16 NDMA roof cooling options + cool_roof_paint LBNL figures
│   ├── layers.yaml             # 20 layer definitions (all numeric thermal props null until sourced)
│   └── validation_cases.yaml   # Satyam Learning Center (Hyderabad, 2006) measured Phase I-III bounds
├── scripts/
│   ├── sim_demo.py             # Standalone DEMO-ONLY physics showcase (synthetic placeholders)
│   ├── validate.py             # Phase I calibration + frozen Phase II/III validation harness
│   └── photo_check.py          # Batch test runner for local roof photos (4s delay, no persistence)
└── reports/
    └── validation_report.md    # Generated validation status (currently BLOCKED by null layers.yaml)
```

## 2. Core Invariants & Safety Boundaries
1. **No AI-Invented Numbers:**
   - `calc/savings.py` performs all financial/saving arithmetic from `config/materials.yaml`. Options without LBNL measurements (`15/16`) return `"saving data not available"`.
   - `llm/client.py` and `llm/agent.py` enforce regex numeric extraction (`_find_unallowed_numbers`, handling Devanagari numerals, commas, `₹`, and integer rounding) against tool/calculator outputs before showing any LLM text.
2. **Strict Material & Physics Gate:**
   - `sim/layers.py` refuses to build or run any stack whose required properties (`thickness_m`, `conductivity_W_mK`, `density_kg_m3`, `specific_heat_J_kgK`, outer `solar_reflectance` & `thermal_emittance`) are `null` in `config/layers.yaml`.
   - `ui/lab_logic.py` and `app_pages/lab.py` keep simulation options disabled unless **all** layer properties are non-null & sourced AND `reports/validation_report.md` does not say `"does not"` or `"blocked"`.
3. **Cooling-Mode Economic Separation:**
   - `fan` and `cooler` profiles never show rupee savings or electricity probabilities in Advisor, Lab, or Risk pages.
   - In Lab (`ac` profiles), physics heat-gain reduction converted via an explicit **COP `2.5–3.2` assumption** is displayed strictly in a separate card from LBNL study figures — never blended into a single metric.
4. **Offline-Safe Weather & Grounded Agent:**
   - `sim/weather.py` caches every Open-Meteo archive response as JSON under `data_cache/`.
   - `llm/agent.py` strictly permits 4 local tools (`run_simulation` with `allow_network=False`, `calculate_options`, `search_documents`, `validation_status`), capped at `5` calls per query, failing closed on missing API key or `429`/`5xx` retries.
5. **Privacy & Session State:**
   - `RoofProfile` lives strictly inside `st.session_state` (`ui/state.py`), uploaded photos stay in memory, and `@st.cache_data` caches never include image bytes or transient API failures.
   - Multipage scripts live inside `app_pages/` (not `pages/`) so Streamlit's old v1 page auto-discovery cannot bypass `st.navigation()` feature flags (`config/settings.yaml`: `lab: false`, `risk: false`, `ask: false`, `evidence: false`).
