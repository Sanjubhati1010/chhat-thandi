# छत ठंडी (Chhat Thandi)

A Hindi-first cool roof advisor for low-income homes in Rajasthan, India. Users describe their roof type, area, budget, electricity bill, insulation status, cooling appliance, and optional roof photo, and the app recommends cool-roof options with cost ranges, lifespans, safety warnings, and clearly-labelled savings estimates sourced from published documents.

## Architecture & Principles

- **Free to run locally:** Streamlit UI, local persistent ChromaDB, and local multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) via `sentence-transformers`.
- **Deterministic math (`calc/savings.py`):** All cost and saving calculations happen in pure Python reading `config/materials.yaml`. Missing saving ranges (`null`) always report `"saving data not available"` and are never guessed.
- **Provider-isolated LLM (`llm/client.py`):** Uses `google-genai` with `GEMINI_API_KEY` from `.env` and the model name from `config/settings.yaml`. Only describes roof photos (without measuring) and explains retrieved document chunks + calculator results in simple Hindi.
- **Strict grounding & safety:** Every recommendation cites its source file and page number, falls back to `"इस बारे में मेरे पास जानकारी नहीं है"` when retrieval finds nothing relevant, labels every saving figure as an estimate citing its source study, and always displays roof safety warnings.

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
