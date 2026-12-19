# छत ठंडी (Chhat Thandi)

A Hindi-first cool roof advisor for low-income homes in Rajasthan, India. Users enter their roof type, area, budget, electricity bill, tariff, cooling appliance, and optional roof photo/question, and the app surfaces budget-filtered cool-roof options, structural safety warnings, retrieved document citations, and clearly labelled savings estimates.

For deeper technical details, see [docs/MODEL_CARD.md](docs/MODEL_CARD.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/FIELD_TEST.md](docs/FIELD_TEST.md), [docs/FIELD_PROTOCOL.md](docs/FIELD_PROTOCOL.md), and [docs/FIELD_CRITERIA.md](docs/FIELD_CRITERIA.md).

## Architecture & Highlights

- **Local & free-to-run core:** Streamlit multi-page UI (`app.py` + `app_pages/`), local persistent ChromaDB (`chroma_db/`), and local multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) via `sentence-transformers`.
- **Deterministic math (`calc/savings.py`):** Reads `config/materials.yaml`. Options lacking measured savings (`15/16`) return `"saving data not available"`, fan/cooler homes never receive rupee estimates, and heavy materials on `tin`/`thatch` roofs are flagged `not_recommended_without_structural_check`.
- **Provider-isolated LLM (`llm/client.py`, `llm/agent.py`):** Uses `google-genai` (`gemini-3.5-flash-lite` with `gemini-3.8-flash` & `gemini-3.6-flash` fallbacks in `config/settings.yaml`, `GEMINI_API_KEY` from `.env`). Enforces retrieval gating (`"इस बारे में मेरे पास जानकारी नहीं है"`), numeric guards rejecting invented numbers, retries on `429`/`5xx`, and never caches failures.
- **Physics, Validation & Risk Modules (`sim/`, `scripts/validate.py`):** Pure-NumPy 1-D finite-volume transient roof conduction (`sim/engine.py`), offline-cached Open-Meteo historical weather (`sim/weather.py`, `data_cache/`), LBNL Satyam validation harness (`scripts/validate.py`), and `10,000`-trial Monte Carlo analysis (`sim/montecarlo.py`). Experimental pages (`lab`, `risk`, `ask`, `evidence`) are gated behind `features.*: false` in `config/settings.yaml`.

## Get the Data

Place the two third-party source PDFs in `data/` using these exact file names before running ingestion (excluded from git via `.gitignore`, owned by their authors/publishers, and credited under [Related Work](#related-work)):

- **`data/Cool-Roof-Handbook.pdf`** — NDMA *"House Owners' Guide to Alternate Roof Cooling Solutions"*  
  Download URL: https://nsdma.nagaland.gov.in/sites/default/files/2021-06/Cool-Roof-Handbook.pdf
- **`data/1026804.pdf`** — LBNL / IIIT Hyderabad field study report  
  Download URL: https://www.osti.gov/servlets/purl/1026804

## Setup

1. Create and activate a virtual environment, then install dependencies:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Create a `.env` file (never commit it; copy `.env.example`) with your Gemini API key:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```
3. Confirm Gemini models and feature flags in `config/settings.yaml` (currently `gemini-3.5-flash-lite` with `gemini-3.8-flash` and `gemini-3.6-flash` fallbacks; `features.lab/risk/ask/evidence: false`).
4. Ingest both PDFs into local ChromaDB:
   ```powershell
   python -m rag.ingest
   ```

## Run & Verification Commands

- **Launch the Streamlit web app:**
  ```powershell
  streamlit run app.py
  ```
- **Run the test suite:**
  ```powershell
  pytest
  ```
- **Run the Phase B standalone physics demo (uses clearly labelled DEMO-ONLY placeholders, not real material values):**
  ```powershell
  python scripts/sim_demo.py
  ```
- **Run Phase C validation against `data/1026804.pdf` (requires verified values in `config/layers.yaml`; otherwise stops cleanly and updates `reports/validation_report.md`):**
  ```powershell
  python scripts/validate.py
  ```
- **Optional — batch-check local roof photos (place `.jpg`/`.jpeg`/`.png` files in `photos_test/`, waits 4s between Gemini calls):**
  ```powershell
  python scripts/photo_check.py
  ```
- **Optional — compare private field readings (`data/field/`, gitignored) against the frozen model and generate `reports/field_report.md`:**
  ```powershell
  python scripts/field_compare.py data/field/your_site_readings.csv
  ```
  > **Field data privacy rule:** Raw site CSVs inside `data/field/` (copied from `data/field/field_readings_template.csv`) use anonymous `site_id` codes and 2-decimal coordinates only, stay gitignored, and must never be committed or published—**only aggregated results may be shared** (`reports/field_report.md`).

## Related Work

This project builds on and credits the following foundational resources:

- **NDMA Cool Roof Handbook & TARU Leading Edge (2021)** — *"House Owners' Guide to Alternate Roof Cooling Solutions"* (`data/Cool-Roof-Handbook.pdf`), providing cost bounds, lifespans, qualitative effectiveness ratings, climate-zone guidance, and safety warnings.
- **LBNL / IIIT Hyderabad Field Study** — (`data/1026804.pdf`), providing Satyam Learning Center (Hyderabad, 2006) monitored temperature/heat-flux data and commercial AC energy-saving estimates for cool-roof paint.
- **Open-Meteo Historical Weather API** — Weather data (ECMWF ERA5 / ERA5-Land reanalysis and national weather services) used in `sim/weather.py` is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with credit to Open-Meteo and upstream data providers (cached under `data_cache/`, no API key required).
- **IIIT Hyderabad Cool Roof Calculator** — Web-based cool-roof calculator (c. 2010; current online availability not verified).
- **Other Cool-Roof Tools** — Municipal heat action plan portals and commercial building calculators.

### How Chhat Thandi Differs

1. **House-level:** Tailored to individual household roof types (`RCC flat`, `sloping`, `tin`, `thatch`), roof area, cooling appliances, and electricity tariff.
2. **Low-cost:** Evaluates options against household budget (`fits` / `may fit` / `over_budget`) and structural safety up front.
3. **Traditional-materials-first:** Surfaces low-cost and traditional Indian cooling options (lime concrete, mud phuska, broken china mosaic, bamboo/thatch shading) alongside reflective coatings.
4. **Hindi-first:** Presents guidance, safety boxes, and grounded AI explanations in simple everyday Hindi.

## Limitations & Current Gaps

- **Null physics layer library (`config/layers.yaml`):** All `20` material entries currently have `null` thermophysical/optical values so zero properties are guessed. Consequently, `reports/validation_report.md` is **`BLOCKED`**, `scripts/validate.py` stops cleanly naming missing values, and Lab simulation options remain disabled until published values are populated and validated.
- **Source cost typo (`xps_sheets`, `broken_china_mosaic`):** The NDMA handbook prints `< Rs 150-200/sqft`; `config/materials.yaml` treats this likely typo as the range `Rs 150-200/sqft` pending verification.
- **Upper-limit-only options:** `bamboo_thatch_screen` and `cool_roof_paint` have only an upper cost bound (`< Rs 100/sqft`), so `calc/savings.py` marks them `"may fit"` with `"handbook gives only an upper cost limit"`.
- **Unfiltered climate zone & compatibility:** Climate zone (`config/settings.yaml`: Composite per ECBC vs hot-and-dry in some studies) is not used for filtering because every option in `config/materials.yaml` lists both `HD` and `CM`. Non-heavy roof compatibility is unverified.
- **1-D physics & LBNL study limits:** `sim/engine.py` models 1-D conduction only (no 2-D bridges, shading, air cavities, moisture, or mist evaporation) using ERA5 gridded weather rather than site sensors. Measured electricity savings apply solely to cool roof paint in Hyderabad AC office buildings, not fan/cooler homes.
- **Retrieval & status snapshot notes:** Three test queries (`OFF-21`, `REL-29`, `OFF-30`) remain documented `xfail` cases in `tests/retrieval_cases.yaml`. `PROJECT_STATUS.md` reflects an earlier pre-Phase-A audit snapshot and has not yet been re-audited for Phases A–G.
