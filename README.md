# छत ठंडी (Chhat Thandi)

A Hindi-first cool roof advisor for low-income homes in Rajasthan, India. Users describe their roof type, area, budget, electricity bill, insulation status, cooling appliance, and optional roof photo, and the app recommends cool-roof options with cost ranges, lifespans, safety warnings, and clearly-labelled savings estimates sourced from published documents.

## Architecture & Principles

- **Free to run locally:** Streamlit UI, local persistent ChromaDB, and local multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) via `sentence-transformers`.
- **Deterministic math (`calc/savings.py`):** All cost and saving calculations happen in pure Python reading `config/materials.yaml`. Missing saving ranges (`null`) always report `"saving data not available"` and are never guessed.
- **Provider-isolated LLM (`llm/client.py`):** Uses `google-genai` with `GEMINI_API_KEY` from `.env` and the model name from `config/settings.yaml`. Only describes roof photos (without measuring) and explains retrieved document chunks + calculator results in simple Hindi.
- **Strict grounding & safety:** Every recommendation cites its source file and page number, falls back to `"इस बारे में मेरे पास जानकारी नहीं है"` when retrieval finds nothing relevant, labels every saving figure as an estimate citing its source study, and always displays roof safety warnings.
Phase C: validation harness against the LBNL/IIIT field data (data/1026804.pdf). Show a 10-line plan first and wait for my OK. This phase decides whether the model is credible: be strict and honest.

Measured values to check against the PDF and cite with page numbers (Satyam Learning Center, Hyderabad, 2006; two adjacent 700 m2 buildings, West and East):
- Phase I (16 Jan-22 Mar): both roofs bare concrete, reflectance 0.30; max roof surface temperature 54.7 C; peak ceiling heat flux West 12.8, East 11.0 W/m2.
- Phase II (27 Mar-22 Jul): West white (aged reflectance 0.70), East black (0.10-0.12); max surface temperature West 41.2, East 71.3 C; peak ceiling flux West 12.6, East 21.9 W/m2.
- Phase III (4 Aug-16 Dec): both white; max surface temperature West 38.3, East 39.6 C; peak flux West 7.6, East 8.6 W/m2.
1. Search the PDF and its attachments for the roof construction (slab thickness, screed, insulation, ceiling), the indoor temperature and the site coordinates. Report what is found (with pages) and what is NOT found. Do not guess; unknown items become free parameters.
2. config/validation_cases.yaml with these numbers, pages, and what each measures (a maximum over a whole phase, not a daily value).
3. scripts/validate.py: fetch Open-Meteo weather for Hyderabad for each phase (gridded reanalysis, not on-site weather, so some error is expected) and run the engine for both buildings and all phases.
4. CALIBRATION RULE: calibrate unknown parameters ONLY on Phase I. Freeze them. Predict Phases II and III with no retuning. Report predicted vs measured max surface temperature and peak flux for every case (absolute and percent error) as a table and a plot. Also report the black-vs-white difference in Phase II (measured 30.1 C), which was measured under identical weather.
5. Sensitivity: results when reflectance shifts by +-0.05 and weather by +-1 C.
6. reports/validation_report.md: tables, plots, calibrated values, and one honest verdict: "reproduces the measurements within X", "partly", or "does not". Do not soften a bad result.
7. Create config/layers.yaml: one entry per option in config/materials.yaml plus bare concrete slab and coating layers, ALL properties null with a "needed_for" note. I will fill the values from published sources.
If anything is blocked by null properties, list exactly which values you need and stop. Do not fill them with guesses. STOP.
## Get the data

Place the two third-party source PDFs in `data/` using these exact file names before running ingestion (they are excluded from git via `.gitignore`, belong to their respective authors/publishers, and are credited under [Related Work](#related-work)):

- **`data/Cool-Roof-Handbook.pdf`** — NDMA *"House Owners' Guide to Alternate Roof Cooling Solutions"*  
  Download URL: https://nsdma.nagaland.gov.in/sites/default/files/2021-06/Cool-Roof-Handbook.pdf
- **`data/1026804.pdf`** — LBNL / IIIT Hyderabad field study report  
  Download URL: https://www.osti.gov/servlets/purl/1026804

## Setup

1. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Create a `.env` file (never commit it) with your Gemini API key:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```
3. Confirm or customize the Gemini model and fallback models in `config/settings.yaml` (currently `gemini-3.5-flash-lite` with `gemini-3.8-flash` and `gemini-3.6-flash` fallbacks).
4. Ingest the PDFs into ChromaDB:
   ```bash
   python -m rag.ingest
   ```
5. Run unit tests:
   ```bash
   pytest
   ```
6. Launch the Streamlit app:
   ```bash
   streamlit run app.py
   ```
7. Optional — batch-check local roof photos (place `.jpg`/`.jpeg`/`.png` files in `photos_test/`, wait 4s between calls):
   ```bash
   python scripts/photo_check.py
   ```

## Related Work

This project builds on and credits the following foundational resources and tools:

- **NDMA Cool Roof Handbook & TARU** — *"House Owners' Guide to Alternate Roof Cooling Solutions"* (`data/Cool-Roof-Handbook.pdf`), developed with TARU Leading Edge / NDMA, providing accessible guidance, pros/cons, costs, lifespans, and climate-zone suitability across traditional and modern roof cooling options.
- **LBNL / IIIT Hyderabad Field Study** — (`data/1026804.pdf`), providing measured energy-saving field study results for cool roofs in India.
- **Open-Meteo Historical Weather API** — Weather data (ERA5 / ERA5-Land reanalysis and national weather services) used in `sim/weather.py` is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with credit to Open-Meteo and upstream data providers (cached locally under `data_cache/`, no API key required).
- **IIIT Hyderabad Cool Roof Calculator** — An established web-based cool-roof calculator (c. 2010; current online availability not verified) for estimating cool-roof impacts in Indian buildings.
- **Other Cool-Roof Tools** — Including city-level heat action plan calculators and municipal cool-roof portals.

### How Chhat Thandi Differs

Unlike city-scale portals or commercial building simulators, **Chhat Thandi** is designed specifically to be:
1. **House-level:** Tailored to individual household roof types (RCC flat, sloping, tin, thatch), area, cooling appliances, and monthly bills.
2. **Low-cost:** Evaluates options against a household's stated budget (`fits` / `may fit` / `over_budget`) and highlights structural/application constraints up front.
3. **Traditional-materials-first:** Surfaces low-cost and traditional Indian cooling options (such as lime concrete, mud phuska, broken china mosaic, thatch shading, and reflective coatings) alongside modern paints.
4. **Hindi-first:** Explains retrieved guidance, safety warnings, and calculator outputs in simple, everyday Hindi for homeowners.

## Limitations

- **Source cost typo (`xps_sheets`, `broken_china_mosaic`):** The NDMA handbook prints `< Rs 150-200/sqft` for Extruded Polystyrene (XPS) Sheets and Broken China Mosaic; `config/materials.yaml` treats this likely typo as the range `Rs 150-200/sqft` (pending verification).
- **Upper-limit-only options:** For `bamboo_thatch_screen` and `cool_roof_paint`, the handbook provides only an upper cost bound (`< Rs 100/sqft`), so `calc/savings.py` cannot confirm `"fits"` below `Rs 100/sqft` and marks them `"may fit"` with `"handbook gives only an upper cost limit"`.
- **Climate zone not used for filtering & unverified roof compatibility:** Climate zone (`config/settings.yaml`: Composite per ECBC city table vs hot-and-dry in other sources) is not used for filtering because every option in `config/materials.yaml` lists both `HD` and `CM`. Non-heavy roof-type compatibility remains unverified; heavy (`weight_warning`) options are marked `not_recommended_without_structural_check` on `tin` and `thatch` roofs.
- **Free-text question answers:** Free-text answers can be wrong or incomplete because the scope check (`is_question_in_scope`) is a language-model call and is not deterministic.
