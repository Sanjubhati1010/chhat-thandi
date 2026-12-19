# Model Card — छत ठंडी (Chhat Thandi)

## 1. Purpose & Intended Use
- **System Name:** Chhat Thandi (`छत ठंडी`)
- **Primary Task:** Hindi-first roof cooling advisor and educational analysis prototype for low- and middle-income households in Rajasthan, India.
- **Inputs:** Roof type (`RCC flat`, `sloping`, `tin`, `thatch`), area (`sqft`), budget (`₹`), monthly electricity bill (`₹`), required per-kWh tariff (`₹/kWh`), dark-surface flag, insulation status, primary cooling appliance (`fan`, `cooler`, `ac`), optional roof photo, and optional free-text question.
- **Outputs:** Deterministic budget/cost ranges, structural safety warnings, retrieved source citations, Hindi plain-language explanations (grounded strictly by numeric guards), and—when feature-flagged and backed by sourced parameters—1-D transient physics comparisons and Monte Carlo net-gain percentiles.
- **Out-of-Scope Users / Non-Uses:** Not a substitute for a licensed civil/structural engineer, licensed electrical audit, waterproof contractor warranty, or energy-bill contract guarantee.

## 2. Data Sources & Licenses
| Dataset / Source | Role in System | Attribution & License | Key Scope Limit |
|---|---|---|---|
| **NDMA & TARU Leading Edge (2021)** — `data/Cool-Roof-Handbook.pdf` | Costs (`₹/sqft`), lifespans, qualitative effectiveness ratings, climate zones, safety warnings for 16 cooling options | Government/NDMA public handbook; credited in `README.md`, `app_pages/about.py`, `app_pages/evidence.py` | 2021 indicative costs; `xps_sheets` & `broken_china_mosaic` print `< Rs 150-200/sqft` (treated as `150–200` pending verification) |
| **LBNL & IIIT Hyderabad** — `data/1026804.pdf` | Cool-roof paint AC energy-saving ranges & Satyam Learning Center (Hyderabad, 2006) Phase I–III measurements | Public LBNL/IIIT report (`osti.gov`) | Commercial office buildings with AC in Hyderabad, not residential Rajasthan or fan/cooler homes |
| **Open-Meteo Historical Weather API (ERA5 / ERA5-Land)** | Hourly dry-bulb temperature, RH, GHI solar radiation, 10 m wind speed, cloud cover, dew point for Jaipur & validation runs | **CC BY 4.0** — Open-Meteo and upstream ECMWF ERA5 / national weather services | Gridded reanalysis (~9–25 km scale), not on-site pyranometer or local rooftop weather tower readings |
| **`config/materials.yaml`** | Structured YAML mirror of the 16 NDMA options + `cool_roof_paint` LBNL range | Project config | 15 of 16 options have `saving_pct = null` |
| **`config/layers.yaml`** | Thermophysical/optical properties for 16 options + 4 concrete/coating/insulation layers | User-supplied published references required | Currently **all 20 entries are `null` (`unverified`)**; engine refuses to run until populated |

## 3. Methodology
1. **Deterministic Cost & Saving Engine (`calc/savings.py`):** Pure Python reading `config/materials.yaml`. Never guesses null savings (`"saving data not available"`), never extrapolates rupees for `fan` or `cooler` homes, flags `weight_warning` materials on `tin`/`thatch` roofs as `not_recommended_without_structural_check`, and checks `annual_saving_max > 12 * monthly_bill_rs`.
2. **Hybrid Retrieval (`rag/ingest.py`, `rag/retrieve.py`):** Local ChromaDB (`paraphrase-multilingual-MiniLM-L12-v2`). Retrieval v3 enforces: (a) hard out-of-scope regex rejection, (b) normalized name/alias match, (c) domain anchor-word gate, (d) Gemini binary scope check (`is_question_in_scope`, temp `0`) + vector similarity threshold `min_relevance_score = 0.30` (fail-closed if LLM unavailable).
3. **LLM Explanation & Grounded Tool Agent (`llm/client.py`, `llm/agent.py`):** Uses Gemini (`gemini-3.5-flash-lite`, fallback chain `gemini-3.8-flash` -> `gemini-3.6-flash` from `config/settings.yaml`). Every number in text responses is checked against calculator / tool outputs + user inputs (`_find_unallowed_numbers`); failures retry once and then fall back to deterministic summaries.
4. **1-D Physics Engine (`sim/engine.py`, `sim/layers.py`, `sim/metrics.py`):** Pure NumPy cell-centered finite-volume implicit solver (`dt = 300 s`, `dx ≈ 5 mm`, `3` spin-up days) with linear wind convection (`5.6 + 4.0 * v`) and Berdahl-Martin sky longwave radiation (`3` Picard iterations per step).
5. **Monte Carlo Payback Risk (`sim/montecarlo.py`):** Fixed-seed (`42`) vectorized NumPy (`N = 10,000`) sampling Uniform/Triangular assumption distributions across handbook costs, lifespans, user tariff (`±20%`), savings, and AC COP (`2.5–3.2` for thermal outputs).

## 4. Metrics & Verification Summary
- **Analytic & Numerical Physics Verification (`tests/test_sim.py`):**
  - Steady-state 2-layer flux agrees with analytic `U`-value within `< 0.5%`.
  - Discrete energy balance residual `-8.11e-6 J/m²` over `11.02 kJ/m²` (`< 1e-10` relative error).
  - Homogeneous slab step-change matches 80-mode Fourier series within `< 1.5%` for `t >= 1200 s`.
  - Mesh/time-step convergence (`dx/2 = 2.5 mm`, `dt/2 = 150 s`): peak temp and daily gain shift by `<= 0.032%`.
- **Empirical Field Validation (`scripts/validate.py`, `reports/validation_report.md`):**
  - **Official Frozen Verdict (Phase C2):** **`partly reproduces the measurements`** — blind Phase II/III max outer-surface temperatures fall within `9.1%` (`6.5 °C`), Phase II Black minus White `ΔT = 21.4 °C` vs `30.1 °C` measured (`-28.9%`), and secondary slab/insulation interface flux diverges by up to `36.9%` (`4.6 W/m²`).
  - **Window-Matched Check (`8 Mar – 10 Apr 2006`, Figs. 5–8):** In the `27 Mar – 10 Apr` coated sub-window, the frozen model outputs `41.3 °C` (West white) and `61.4 °C` (East black), `ΔT = 20.1 °C` vs `~27–28 °C` read from Figures 5–8 / Section A2.4.1. **The frozen run used a static aged reflectance of 0.70 for the white coating although the coating was freshly applied (about 0.80) in the 27 Mar-10 Apr window; this is a known mismatch that may explain part of the white-roof over-prediction. It is NOT corrected because of the validation freeze.** *(Verified in `data/1026804.pdf`: fresh `0.80` vs aged `0.70` is reported at PDF p.13 Sec 4.3, PDF p.14 Sec 4.4, PDF p.15 Table 2, and PDF p.36 Attachment 2 / Table 8.)*
  - **Validation Freeze Rule (Phase C3-c):** **No further model changes, recalibrations, or post-hoc variants will be made for this LBNL/IIIT Hyderabad dataset (`data/1026804.pdf`).** Any future model variant or film-coefficient/aging change must be evaluated on **new independent data** rather than re-testing against these already-seen 2006 Satyam Learning Center measurements.
- **Retrieval Benchmark (`tests/retrieval_cases.yaml`):**
  - Offline retrieval regression checks track relevant Hinglish/English/Devanagari queries vs anchored off-topic queries; `OFF-21`, `REL-29`, and `OFF-30` remain documented `xfail` edge cases.
- **Automated Test Suite:** Run `pytest` locally to verify all unit, regression, Monte Carlo, agent, and Streamlit `AppTest` checks (see `README.md`).

## 5. Known Limitations & Non-Capabilities
- **1-D conduction only:** Ignores edge/beam thermal bridges, roof/parapet/tree shading, ventilated air gaps under bamboo/thatch canopies, moisture transport, and evaporative mist cooling.
- **Gated Experimental Pages:** `lab`, `risk`, `ask`, and `evidence` are shipped behind `features.*: false` flags in `config/settings.yaml`.
- **Unverified material compatibility & climate filtering:** `calc/savings.py` does not filter by Rajasthan sub-zone (`config/settings.yaml` marks climate filtering inactive since all options list `HD` and `CM`), and non-heavy roof compatibility is unverified.
- **LLM Scope & Translation Boundaries:** `is_question_in_scope` is non-deterministic when online (fails closed offline), and `llm/client.py` generates explanations strictly in Hindi even when the UI is toggled to English.

## 6. Ethical, Safety & Privacy Considerations
- **Photo Privacy:** Optional uploaded photos are resized in memory and transmitted to Google's Gemini API (`llm/client.py`) solely for visual inspection (`describe_roof_photo`). Photos, personal inputs, and `RoofProfile` are never written to disk (`RoofProfile` lives only in `st.session_state`), and `GEMINI_API_KEY` is excluded from logs, cache keys, and error strings.
- **Physical Roof Safety:** Structural safety notes (`not_recommended_without_structural_check`, thatch fire hazard, wet-season coating limits, mason/engineer supervision) are injected deterministically from `calc/savings.py` and `ui/strings.py` — never left to LLM discretion.
- **Honest Uncertainty:** Unverified layer physics properties fail explicitly rather than defaulting to guesses, and Monte Carlo probabilities always render alongside their distribution assumptions (`Uniform` / `Triangular`) without showing rupee returns for fan/cooler households.
