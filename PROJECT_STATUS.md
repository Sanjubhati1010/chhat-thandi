# Chhat Thandi — Full Project Status Audit (Updated)

**Audit Date:** 2026-12-16 (Re-audit)  
**Previous Audit Baseline:** `PROJECT_STATUS.md` v1 (when `pytest` had 14 tests and the 12-query retrieval table)  
**Workspace:** `c:\Users\sanja\Desktop\chhat-thandi`  
**Mode:** Strictly read-only audit (no code modified, no re-ingest, no package installs).

---

## 0. COMPARISON WITH PREVIOUS VERSION

### What Changed Since v1
- **Config & materials (`config/settings.yaml`, `config/materials.yaml`):**
  - `retrieval.min_relevance_score` lowered from `0.40` to `0.30`.
  - `llm.fallback_models` now lists two fallbacks (`gemini-3.8-flash`, `gemini-3.6-flash`) replacing single `fallback_model`.
  - `xps_sheets` and `broken_china_mosaic` updated from `cost_per_sqft_min: null` to `150–200` (with handbook typo note preserved).
- **Retrieval (`rag/retrieve.py`):** Added word-boundary anchor-word gate (`_has_anchor_word` + `_matches_off_topic_regex`) for user free-text queries and added `fetch_options_by_ids(option_ids)`.
- **Calculator (`calc/savings.py`):**
  - Added `HEAVY_ROOF_STATUS = "not_recommended_without_structural_check"` on `tin` / `thatch` roofs when `weight_warning == True`.
  - Removed rupee savings and payback calculation for `fan` / `cooler` homes (`FAN_COOLER_NO_SAVING = "saving not estimated for fan/cooler homes (study data is from AC buildings)"`).
  - Removed `annual_saving_pct_of_annual_bill`; added `budget_note`, `lifespan_min_years`/`max_years`, `payback_upper_bound_years`, and `cool_roof_paint` `break_even_cost_per_sqft_min`/`max` + Hindi note.
  - Added arithmetic `bill_sanity_warning` (`BILL_SANITY_WARNING_HI`) when `annual_saving_rs_max > monthly_bill_rs * 12`.
- **LLM Client (`llm/client.py`):**
  - Hardened numeric guard (`_is_number_allowed` accepts integer-rounded forms, `₹`/commas, Devanagari digits; removes `saving_caveats` numbers from allowed set; allows chunk `printed_page` only when that option is mentioned).
  - Resolved `source_file` from chunk metadata instead of hardcoding `"Cool-Roof-Handbook.pdf"`.
  - On 429/5xx fallback exhaustion across primary + both fallback models, now returns `_AI_UNAVAILABLE_BANNER` + deterministic `_build_template_summary(...)` instead of `"अभी सर्वर व्यस्त है..."`.
- **UI (`app.py`):** Hindi-ized table columns, status labels, currency formatting (`₹` Indian grouping), and badges; fetches option chunks deterministically via `fetch_options_by_ids`; gates LBNL chunks behind energy/study keywords; caches successful explanations (`@st.cache_data` via `_UncachedLLMUnavailable` exception pattern so failures stay uncached); adds 10s-cooldown `"फिर कोशिश करें"` retry button, scope note, collapsed heavy-option expander, and `"📚 डेटा स्रोत"` expander.
- **Tests, Hygiene, Scripts & Field Docs:** Added `.streamlit/config.toml` (`gatherUsageStats = false`), pinned `requirements.txt`, initialized `git` repo, added `tests/retrieval_cases.yaml`, `tests/test_retrieval_cases.py`, `tests/test_app.py`, `scripts/photo_check.py`, `photos_test/README.md`, `docs/FIELD_TEST.md`, `docs/field_test_template.csv`.

### What Is Fixed
- **`monthly_bill_rs` unused bug:** Now used strictly for the arithmetic `bill_sanity_warning` check (`annual_saving_rs_max > monthly_bill_rs * 12`).
- **`tin`/`thatch` heavy-option hazard:** All 8 `weight_warning` options are now segregated into `not_recommended_without_structural_check` and hidden in a collapsed UI expander.
- **`fan`/`cooler` over-claiming risk:** No rupee savings or payback are estimated anymore for `fan`/`cooler` homes.
- **`xps_sheets` / `broken_china_mosaic` false `"may fit"`:** Setting range `150–200` classifies them `over_budget` on small budgets (`Case A`, `Case B`, `Case C2`).
- **Numeric guard brittleness:** Rounded integers, Indian commas/`₹`, Devanagari digits, caveat-number exclusion, and option-scoped citation pages are implemented and unit-tested.
- **Hardcoded `"Cool-Roof-Handbook.pdf"` in LLM payload & ungrounded generic Case A retrieval:** Fixed via chunk metadata lookup and `fetch_options_by_ids`.
- **Automated UI, retrieval regression, and retry tests:** Expanded from 14 unit tests to **78 collected tests** (`test_app.py`, `test_retrieval_cases.py`, `test_llm_client.py`, `test_savings.py`).
- **App table English leaks:** Table headers, status labels, costs, lifespans, and saving-unavailable labels in `app.py` are now Hindi.

### What Is Still Open
- **Climate zone (`climate_zone: null`), non-heavy roof compatibility, and 15 `saving_source: "TODO"` entries** remain unverified (`COOLING_COMPATIBILITY` / Jaipur `HD` vs `CM`).
- **Real homeowner field testing & real roof photos:** `photos_test/` is empty and no real Jaipur visits (`docs/FIELD_TEST.md`) or Hindi readability reviews have been completed yet.
- **Live Gemini API instability:** `gemini-3.5-flash-lite` still throws transient `503 UNAVAILABLE` spikes under free-tier load (observed during live `AppTest` verification).
- **English text inside LLM prompt/template (`llm/client.py`):** `_format_prompt_payload` and `_build_template_summary` still pass English phrases (`up to Rs ...`, `6-8 months`, `3-5 years`, `at most ... years...`, `saving not estimated...`), so English strings still appear inside the `"सरल हिंदी में सलाह"` text in both live Gemini answers (Cases A/B/C2) and deterministic fallback output (Case D).

### What Got Worse
- **Anchored off-topic rejection regressed vs v1:** In v1 (`min_relevance_score: 0.40`, no anchor gate), `5/5` off-topic queries in the audit table were rejected. With the threshold lowered to `0.30` and the anchor gate added, **8 out of 10 anchored off-topic queries now FAIL (wrongly accepted)** (`OFF-14, OFF-17, OFF-18, OFF-20, OFF-21, OFF-22, OFF-24, OFF-25`), scoring `0.3020`–`0.5361` simply because they contain an anchor word (`chhat`, `roof`, `terrace`, `tin`, `paint`, `tile`, `waterproof`). Five of those (`0.3020`–`0.3813`) would have been rejected under the old `0.40` cutoff.
- **Devanagari query ranking on expanded suite:** On `REL-16`, `REL-19`, and `REL-20` (Devanagari Hindi), English LBNL report chunks (`lbnl_sec_4_0_2`, `lbnl_sec_0_1_3`, `lbnl_sec_5_4_1`) outrank the target NDMA handbook option (`cool_roof_paint`, `inverted_earthen_pots`) because `_OPTION_ALIASES` in `rag/ingest.py` contains Romanized Hinglish but no Devanagari aliases.

---

## 1. FOLDER TREE

Excluded: `.venv`, `__pycache__`, `.git`, `.pytest_cache`, `chroma_db` internals.

```text
chhat-thandi/
  .env                    (exists; contents NOT opened or printed; ignored in .gitignore)
  .env.example
  .gitignore
  PROJECT_STATUS.md
  README.md
  app.py
  requirements.txt
  .streamlit/
    config.toml
  calc/
    __init__.py
    savings.py
  chroma_db/
    .gitkeep
    (chroma_db SQLite/index files omitted)
  config/
    materials.yaml
    settings.yaml
  data/
    1026804.pdf
    Cool-Roof-Handbook.pdf
  docs/
    FIELD_TEST.md
    field_test_template.csv
  llm/
    __init__.py
    client.py
  photos_test/
    README.md
  rag/
    __init__.py
    ingest.py
    retrieve.py
  scripts/
    photo_check.py
  tests/
    .gitkeep
    retrieval_cases.yaml
    test_app.py
    test_llm_client.py
    test_retrieval_cases.py
    test_savings.py
```

---

## 2. NUMBERS

- **ChromaDB chunk counts (read-only query of `chhat_thandi_docs`):**
  - **Total:** `158`
  - `Cool-Roof-Handbook.pdf`: **`22`** (`16` `cool_roof_option` + `6` `handbook_general`)
  - `1026804.pdf`: **`136`** (`lbnl_section`)
- **Options with / without saving data (`config/materials.yaml`):**
  - **With saving data (1):** `cool_roof_paint` (`10-19%`, `1.21-1.30 kWh/sqft/yr`, `20-22 kWh/m2/yr` dark roof)
  - **Null saving data (15):** `bamboo_thatch_screen`, `green_net_shading`, `roof_mist_cooling`, `gravel_roof`, `modified_bitumen_membrane`, `thermoplastic_membrane`, `heat_insulation_tiles`, `hollow_tiles`, `inverted_earthen_pots`, `mud_phuska`, `xps_sheets`, `lime_concrete`, `broken_china_mosaic`, `thermocrete`, `cellulose_fibre`
- **`config/settings.yaml`:**
  - `llm.provider`: `"gemini"`
  - `llm.model`: `"gemini-3.5-flash-lite"`
  - `llm.fallback_models`: `["gemini-3.8-flash", "gemini-3.6-flash"]`
  - `llm.max_retries`: `3`, `llm.retry_delay_seconds`: `1.5`
  - `embeddings.model_name`: `"paraphrase-multilingual-MiniLM-L12-v2"`
  - `retrieval.top_k`: `5`, `retrieval.min_relevance_score`: `0.30`
  - `location.climate_zone`: `null` (`# TODO (unverified)`)
- **Final `no_relevant_result` rule (`rag/retrieve.py` lines 254–305):**
  1. Empty query, **or** `_matches_off_topic_regex(query)` (`solar panel`, `solar pv`, `photovoltaic`, `bitcoin`, `crypto`, `pizza`, `recipe`), **or** `not _has_anchor_word(query)` (compiled from `_DOMAIN_ANCHOR_WORDS` + `materials.yaml` option names with word boundaries) → reject immediately (`best_score = 0.0`, `no_relevant_result = True`).
  2. Otherwise embed query and take top-1 cosine similarity; accept iff `results` non-empty and `best_score >= 0.30` (no top-1/top-2 gap rule).

---

## 3. PYTEST SUMMARY (WITH XFAIL / SKIPPED)

Command: `.venv\Scripts\python.exe -m pytest -v -rxXs`  
Result: **`66 passed, 12 xfailed, 0 skipped, 0 failed in 75.59s`** (78 collected total):
- `tests/test_app.py`: **4 passed** (`test_app_button_disabled_until_tariff_filled`, `test_app_off_topic_shows_no_info_skips_llm_and_renders_safety`, `test_app_valid_query_renders_scope_sources_and_bill_sanity`, `test_app_retry_button_with_cooldown_and_recovery`)
- `tests/test_llm_client.py`: **12 passed**
- `tests/test_savings.py`: **12 passed**
- `tests/test_retrieval_cases.py`: **38 passed, 12 xfailed, 0 skipped**:
  - `XFAIL` (option ranking wrong): `REL-10`, `REL-16`, `REL-19`, `REL-20`
  - `XFAIL` (anchored off-topic wrongly accepted): `OFF-14`, `OFF-17`, `OFF-18`, `OFF-20`, `OFF-21`, `OFF-22`, `OFF-24`, `OFF-25`

**Still not covered by automated pytest:** live Gemini API calls (all mocked in `test_llm_client.py` and `test_app.py`), `scripts/photo_check.py` (untested and not run), `describe_roof_photo` on real roof photos, and `rag/ingest.py` parsing/cleaning unit tests.

---

## 4. FULL RETRIEVAL TABLE (ALL 50 QUERIES IN `tests/retrieval_cases.yaml`)

Rule: `no_relevant_result == False` counts as `accept`; `True` counts as `reject`. When `expected_option_id` is specified, Pass requires both gate match and `top1_option_id == expected_option_id`. **Strict score without `xfail` excuses: `38/50` pass, `12/50` fail.**

| ID | Expected | Expected Opt | Actual (`no_rel`) | Top-1 Chunk ID | Score | Strict Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `REL-01` | accept | `cool_roof_paint` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.7369` | **PASS** |
| `REL-02` | accept | `cool_roof_paint` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.4961` | **PASS** |
| `REL-03` | accept | `mud_phuska` | accept (`False`) | `handbook_opt_mud_phuska` | `0.4530` | **PASS** |
| `REL-04` | accept | `—` | accept (`False`) | `lbnl_sec_5_7_0` | `0.6267` | **PASS** |
| `REL-05` | accept | `—` | accept (`False`) | `lbnl_sec_abstract_3` | `0.8200` | **PASS** |
| `REL-06` | accept | `cool_roof_paint` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.4195` | **PASS** |
| `REL-07` | accept | `—` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.4403` | **PASS** |
| `REL-08` | accept | `bamboo_thatch_screen` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.4343` | **PASS** |
| `REL-09` | accept | `—` | accept (`False`) | `lbnl_sec_4_1_2` | `0.4702` | **PASS** |
| `REL-10` | accept | `inverted_earthen_pots` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.3564` | **FAIL (XFAIL)** — wrong option |
| `REL-11` | accept | `lime_concrete` | accept (`False`) | `handbook_opt_lime_concrete` | `0.5688` | **PASS** |
| `REL-12` | accept | `broken_china_mosaic` | accept (`False`) | `handbook_opt_broken_china_mosaic` | `0.7105` | **PASS** |
| `REL-13` | accept | `heat_insulation_tiles` | accept (`False`) | `handbook_opt_heat_insulation_tiles` | `0.5796` | **PASS** |
| `REL-14` | accept | `green_net_shading` | accept (`False`) | `handbook_opt_green_net_shading` | `0.7186` | **PASS** |
| `REL-15` | accept | `—` | accept (`False`) | `lbnl_sec_4_1_2` | `0.4271` | **PASS** |
| `REL-16` | accept | `cool_roof_paint` | accept (`False`) | `lbnl_sec_4_0_2` | `0.6278` | **FAIL (XFAIL)** — LBNL outranks paint |
| `REL-17` | accept | `—` | accept (`False`) | `lbnl_sec_5_5_4` | `0.7365` | **PASS** |
| `REL-18` | accept | `—` | accept (`False`) | `handbook_general_pdf10` | `0.6866` | **PASS** |
| `REL-19` | accept | `cool_roof_paint` | accept (`False`) | `lbnl_sec_0_1_3` | `0.5052` | **FAIL (XFAIL)** — LBNL outranks paint |
| `REL-20` | accept | `inverted_earthen_pots` | accept (`False`) | `lbnl_sec_5_4_1` | `0.6227` | **FAIL (XFAIL)** — LBNL outranks pots |
| `REL-21` | accept | `—` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.4160` | **PASS** |
| `REL-22` | accept | `lime_concrete` | accept (`False`) | `handbook_opt_lime_concrete` | `0.6251` | **PASS** |
| `REL-23` | accept | `mud_phuska` | accept (`False`) | `handbook_opt_mud_phuska` | `0.3397` | **PASS** |
| `REL-24` | accept | `cool_roof_paint` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.7196` | **PASS** |
| `REL-25` | accept | `green_net_shading` | accept (`False`) | `handbook_opt_green_net_shading` | `0.6024` | **PASS** |
| `OFF-01` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-02` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-03` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-04` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-05` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-06` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-07` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-08` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-09` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-10` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-11` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-12` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-13` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-14` | reject | `—` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.3020` | **FAIL (XFAIL)** — anchored by `waterproof` |
| `OFF-15` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-16` | reject | `—` | reject (`True`) | `None` (pre-retrieval gate) | `0.0000` | **PASS** |
| `OFF-17` | reject | `—` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.3813` | **FAIL (XFAIL)** — anchored by `chhat` |
| `OFF-18` | reject | `—` | accept (`False`) | `handbook_opt_roof_mist_cooling` | `0.3235` | **FAIL (XFAIL)** — anchored by `chhat` |
| `OFF-19` | reject | `—` | reject (`True`) | `lbnl_sec_4_1_2` | `0.2745` | **PASS** |
| `OFF-20` | reject | `—` | accept (`False`) | `lbnl_sec_4_1_2` | `0.3121` | **FAIL (XFAIL)** — anchored by `chhat` |
| `OFF-21` | reject | `—` | accept (`False`) | `lbnl_sec_5_6_9` | `0.5361` | **FAIL (XFAIL)** — anchored by `roof`/`terrace` |
| `OFF-22` | reject | `—` | accept (`False`) | `handbook_opt_bamboo_thatch_screen` | `0.4477` | **FAIL (XFAIL)** — anchored by `tin` |
| `OFF-23` | reject | `—` | reject (`True`) | `handbook_opt_roof_mist_cooling` | `0.1509` | **PASS** |
| `OFF-24` | reject | `—` | accept (`False`) | `handbook_opt_cool_roof_paint` | `0.3213` | **FAIL (XFAIL)** — anchored by `paint` |
| `OFF-25` | reject | `—` | accept (`False`) | `handbook_opt_hollow_tiles` | `0.4268` | **FAIL (XFAIL)** — anchored by `tile` |

Summary of 50 retrieval cases: **`21/25` Relevant (`REL`) pass**, **`17/25` Off-topic (`OFF`) pass** (`15/15` non-anchored/solar off-topic pass; **`2/10` anchored off-topic pass**).

---

## 5. NUMERIC-GUARD BEHAVIOUR (`llm/client.py` lines 228–335, 475–501)

1. **Allowed-set construction (`_collect_allowed_numbers`):**
   - Collects numbers strictly from `user_inputs` and selected numeric calculator fields (`total_cost_min/max`, `cost_display`, `lifespan`, `lifespan_min/max_years`, `annual_saving_kwh_*`, `annual_saving_rs*`, `payback_*`, `break_even_*`).
   - **Excludes** numbers inside `saving_caveats`, `saving_source`, and raw LBNL/handbook chunk body text (so study figures like `10`, `19`, `7`, `2011` or GWh totals cannot slip in unless grounded in `calc_results`).
   - Allows a retrieved chunk's `printed_page` **only if** that option's `id`, `name_en`, `name_hi`, or `option_name` actually appears in `response_text`.
2. **Normalization & rounding tolerance (`_is_number_allowed`, `_find_unallowed_numbers`):**
   - Translates Devanagari digits `०–९` → `0–9`, strips `₹`, ignores `"1026804.pdf"`, strips leading list numbering (`1.`), strips commas inside numbers (`7,432` → `7432`), and accepts exact float matches (`abs(val - ok) < 1e-6`) **or** integer rounding of an allowed value (`val.is_integer() and int(val) == round(ok)`).
3. **Retry & double-failure fallback:**
   - First failure triggers **one stricter retry** listing `bad_nums`.
   - Second failure **discards the LLM response** and returns `_build_template_summary(...)` (observed live in **Case D** during this audit).
4. **Blunt caveat on normalization:** Rounding is exact `round(ok)` (e.g., `7432.24` → `7432`), which passes, while floor/ceil-by-1 rounding (`8176` vs `8175.44`) would still trigger retry/fallback; and `_build_template_summary` outputs English phrases (`up to Rs ...`, `6-8 months`, `3-5 years`) when triggered.

---

## 6. PRIVACY, SAFETY & HONESTY CHECKS

- **API key protection:** Verified across repo scan (`excluding .venv, .env, .git, chroma_db, .pytest_cache, data`): **zero real keys found**. Only `.env.example`, `README.md` example, `llm/client.py` (`os.getenv`, `[REDACTED]` regex in `_sanitize_error`), `scripts/photo_check.py` (`[REDACTED]` regex), `PROJECT_STATUS.md`, and `test_app.py`/`test_llm_client.py` mock fixtures appear.
- **No photo persistence or logging:**
  - `app.py:447-449`: keeps `uploaded_photo.getvalue()` in memory only; passes bytes to `describe_roof_photo`.
  - `llm/client.py:137-152`: resizes only into `io.BytesIO()`; zero disk writes.
  - `app.py:423-425`: shows `"फोटो AI सेवा (Gemini) को भेजी जाती है। कृपया किसी की निजी जानकारी वाली फोटो न डालें।"`
  - `_cached_explain` (`app.py:74-89`, `193-197`) keys cache on JSON strings of `user_inputs`, `calc_results`, `merged_chunks`, and `no_relevant_result` — **never** `photo_bytes` or `photo_info`.
- **No user question/response log files:** Zero `logging.FileHandler` or disk writes in `app.py`, `calc/`, `llm/`, `rag/`, `scripts/` (`open()`/`write_text()` appear only for reading config/YAML/PDFs, or test fixtures). `.streamlit/config.toml` sets `gatherUsageStats = false`.
- **No hardcoded cost/lifespan/saving literals:** Verified by Python `ast` scan of `calc/savings.py`, `llm/client.py`, and `app.py` (only unit conversion `10.7639`, `12`, rounding precision, widget UI defaults, HTTP codes `429`/`500..600`, image limit `1024`, and `10.0`s cooldown).
- **Mandatory tariff block & safety notes:** `tariff_rs_per_kwh` has `value=None` (`app.py:379`), button `disabled=rate_missing` (`app.py:439`), and LLM-independent `safety_notes` + supervision line always render (`app.py:301-306`).

---

## 7. CASES A, B, C2, D END-TO-END OUTPUTS

### Case A (`RCC flat, 500 sqft, budget 30000, bill 3000, rate 8, dark=True, insulated="no", cooling="ac"`)
- **Calculator:**
  - `fits`: `[]`
  - `may fit`: `['bamboo_thatch_screen', 'cool_roof_paint']` (`budget_note: "handbook gives only an upper cost limit"`)
  - `over_budget`: 14 options (`xps_sheets` and `broken_china_mosaic` are now `over_budget` at ₹75,000–₹1,00,000)
  - `not_recommended_without_structural_check`: `[]`
  - `cool_roof_paint`: `cost = up to Rs 50000`, `annual_saving_rs = Rs 7432.24 - Rs 8175.44 / year (estimate)`, `payback_years = "payback range unavailable (cost lower bound unknown)"`, `payback_upper_bound_years = 6.7` (`"at most 6.7 years, using the handbook's upper cost limit (estimate)"`), `break_even = Rs 44.6 - Rs 81.8 / sqft (estimate)` (`अगर कारीगर का रेट ₹44.6 प्रति वर्ग फुट से कम है... ₹81.8 से ज्यादा हो तो कम है (अनुमान)`).
  - `bill_sanity_warning`: `None` (₹8,175.44 ≤ ₹36,000 annual bill; *note: separate AppTest with bill=500 correctly triggered the warning*).
- **Live Gemini explanation:** Succeeded cleanly using deterministic chunks `['handbook_opt_bamboo_thatch_screen', 'handbook_opt_cool_roof_paint']`, cited `(स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 7)` & `पृष्ठ 10`, stated break-even & payback bounds without copying LBNL/caveat `%`. *(Note: echoed `"up to Rs 50000"` in English).*

### Case B (`tin, 300 sqft, budget 8000, bill 1500, rate 7, dark=False, insulated="unknown", cooling="cooler", question="barish mein paint kar sakte hain kya"`)
- **Calculator:**
  - `fits`: `[]`, `may fit`: `['bamboo_thatch_screen', 'cool_roof_paint']`, `over_budget`: 6 options, `not_recommended_without_structural_check`: 8 options (`heat_insulation_tiles`, `hollow_tiles`, `inverted_earthen_pots`, `mud_phuska`, `lime_concrete`, `broken_china_mosaic`, `thermocrete`, `cellulose_fibre`).
  - `cool_roof_paint`: `annual_saving_rs` & `payback_years` = `"saving not estimated for fan/cooler homes (study data is from AC buildings)"`; `payback_upper_bound_years = None`, `break_even = None`.
- **Question retrieval:** `no_relevant_result=False`, top-3: `[('handbook_opt_cool_roof_paint', 0.4583), ('handbook_opt_bamboo_thatch_screen', 0.3567), ('handbook_opt_green_net_shading', 0.3466)]`.
- **Live Gemini explanation:** Succeeded cleanly, explicitly stated winter/rainy coating restriction (`Cool-Roof-Handbook.pdf, पृष्ठ 10`) and that AC study data does not quantify fan/cooler rupee savings. *(Note: echoed `"Rs 8000.0"`, `"up to Rs 30000"`, `"6-8 months"`, `"3-5 years"` in English).*

### Case C2 (`thatch, 200 sqft, budget 20000, bill 1000, rate 6, dark=False, insulated="no", cooling="fan"`)
- **Calculator:**
  - `fits`: `['bamboo_thatch_screen', 'cool_roof_paint']` (`total_cost_max = 20000 <= 20000`, `budget_note = "handbook gives only an upper cost limit"`), `may fit`: `['roof_mist_cooling']`, `over_budget`: 5 options, `not_recommended_without_structural_check`: 8 heavy options.
  - `cool_roof_paint`: `"saving not estimated for fan/cooler homes (study data is from AC buildings)"`; `break_even = None`. `safety_notes` includes thatch fire risk (`p.7`).
- **Live Gemini explanation:** Succeeded cleanly, cited `पृष्ठ 7`, `पृष्ठ 9`, `पृष्ठ 10`, noted thatch fire risk and `fan`/`cooler` non-quantification. *(Note: echoed `"up to Rs 20000"`, `"Rs 20000 - Rs 30000"`, `"6-8 months"`, `"3-5 years"`).*

### Case D (`tin, 300 sqft, budget 100000, bill 2000, rate 8, dark=False, insulated="no", cooling="ac"`)
- **Calculator:**
  - `fits`: `['bamboo_thatch_screen', 'green_net_shading', 'roof_mist_cooling', 'cool_roof_paint', 'gravel_roof', 'xps_sheets']`, `may fit`: `['modified_bitumen_membrane', 'thermoplastic_membrane']`, `over_budget`: `[]`, `not_recommended_without_structural_check`: 8 heavy options.
  - `cool_roof_paint`: `annual_saving_rs = Rs 2904.0 - Rs 3120.0 / year (estimate)`, `payback_upper_bound_years = 10.3`, `break_even = Rs 29.0 - Rs 52.0 / sqft (estimate)`.
- **Live Gemini explanation:** Triggered **numeric-guard failure twice** and fell back cleanly (without error banner) to `_build_template_summary(...)`, printing all 5 `fits` options with `(स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 7–11)`, payback `at most 10.3 years`, and Hindi break-even note ₹29.0–₹52.0/sqft. *(Fallback template contains raw English tokens like `up to Rs 30000`, `6-8 months`, `3-5 years`, `saving data not available`.)*

---

## 8. GIT DRY-RUN FILE LIST (`git add -n .`) & TRACKED FILES CHECK

`git add -n .` output (20 modified/untracked files staged):

```text
add '.gitignore'
add 'README.md'
add 'app.py'
add 'calc/savings.py'
add 'config/materials.yaml'
add 'config/settings.yaml'
add 'llm/client.py'
add 'rag/retrieve.py'
add 'requirements.txt'
add 'tests/test_llm_client.py'
add 'tests/test_savings.py'
add '.streamlit/config.toml'
add 'PROJECT_STATUS.md'
add 'chroma_db/.gitkeep'
add 'docs/FIELD_TEST.md'
add 'docs/field_test_template.csv'
add 'scripts/photo_check.py'
add 'tests/retrieval_cases.yaml'
add 'tests/test_app.py'
add 'tests/test_retrieval_cases.py'
```

**Blunt git finding (`git ls-files`):** `git add -n .` excludes `.env`, `chroma_db` database files, `.venv`, and new PDFs, **but `git ls-files` shows `data/1026804.pdf` and `data/Cool-Roof-Handbook.pdf` are ALREADY tracked in the git index/HEAD** from before `data/*.pdf` was ignored. Adding `data/*.pdf` to `.gitignore` does not untrack already-committed/staged PDFs; they will remain in git history/index until removed with `git rm --cached data/*.pdf`.

---

## 9. BLUNT LIST OF THINGS STILL WRONG / RISKY

1. **Both third-party PDFs (`data/1026804.pdf`, `data/Cool-Roof-Handbook.pdf`) are already tracked in `git ls-files`:** `.gitignore` will not untrack them automatically (`git rm --cached data/*.pdf` needed if they were committed in the initial commit).
2. **Retrieval gate accepts 8/10 anchored off-topic queries:** Any irrelevant question containing `"chhat"`, `"roof"`, `"terrace"`, `"tin"`, `"paint"`, `"tile"`, or `"waterproof"` passes the `0.30` gate (`OFF-14, OFF-17, OFF-18, OFF-20, OFF-21, OFF-22, OFF-24, OFF-25`).
3. **Devanagari queries rank LBNL English chunks ahead of NDMA options (`REL-16, REL-19, REL-20`), and `REL-10` (`ulte matke`) misses its target option as top-1.**
4. **Hindi explanation section leaks English strings (`up to Rs ...`, `6-8 months`, `3-5 years`):** Both `llm/client.py`'s `_build_template_summary` (observed in Case D) and `_format_prompt_payload` feed unlocalized English strings into Hindi prose, despite `app.py` table localization.
5. **Live `AppTest` / Gemini `503` instability & Case D double numeric-guard fail:** Primary free-tier model throws intermittent `503 UNAVAILABLE`, and Gemini still occasionally triggers twice on numeric-guard rules (`Case D`).
6. **`README.md:67` wording mismatch on `"fits"` vs `"may fit"`:** `README.md` says `"calc/savings.py cannot confirm 'fits' below Rs 100/sqft and marks them 'may fit'"`, whereas `calc/savings.py:55` DOES mark `bamboo_thatch_screen` and `cool_roof_paint` as `"fits"` whenever `100 * area <= budget_rs` (seen in Case C2 and Case D).
7. **Zero real field validation yet:** Climate zone (`null`), non-heavy roof compatibility, handbook `< Rs 150-200/sqft` cost assumption (`xps_sheets`, `broken_china_mosaic`), `scripts/photo_check.py` (untested/not run), and Jaipur homeowner interviews (`docs/FIELD_TEST.md`) are all pending.

---

## 10. 5-LINE SUMMARY

1. **What works cleanly:** Ingestion (`158` chunks), deterministic calculator safety (`tin`/`thatch` heavy exclusions, `fan`/`cooler` zero-rupee rule, break-even & bill-sanity checks), numeric-guard rounding/fallback, UI Hindi table + cooldown retry, `.env` exclusion, and `66 passed, 12 xfailed` pytest suite.
2. **What got better:** Zero over-claims for `fan`/`cooler` homes, dangerous heavy options quarantined on `tin`/`thatch`, `xps_sheets`/`broken_china_mosaic` fixed from artificial `"may fit"`, UI AppTests added, and repo/field-test docs ready.
3. **What got worse:** Lowering the threshold to `0.30` with a pure keyword anchor gate causes `8/10` anchored off-topic queries (`"chhat par bagwani..."`, `"paint ki dukan..."`, `"tile flooring..."`) to pass wrongly, and Devanagari Hindi queries get outranked by LBNL chunks.
4. **What is still broken/rough:** `data/*.pdf` are already tracked in `git ls-files`, `llm/client.py` template/payload still inject English phrases into Hindi output (`Case D`), `README.md:67` misstates `"fits"` when `budget >= 100 * area`, and free-tier Gemini suffers `503` spikes.
5. **What to do next:** Untrack `data/*.pdf` from git (`git rm --cached`), add Devanagari aliases & tighten anchored off-topic intent handling in `rag/retrieve.py`, localize `llm/client.py` template/payload strings to Hindi, and complete `scripts/photo_check.py` + the 3–5 Jaipur home field tests.
