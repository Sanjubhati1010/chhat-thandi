# छत ठंडी (Chhat Thandi)

A Hindi-first cool roof advisor for low-income homes in Rajasthan, India. Users describe their roof type, area, budget, electricity bill, insulation status, cooling appliance, and optional roof photo, and the app recommends cool-roof options with cost ranges, lifespans, safety warnings, and clearly-labelled savings estimates sourced from published documents.

## Architecture & Principles

- **Free to run locally:** Streamlit UI, local persistent ChromaDB, and local multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) via `sentence-transformers`.
- **Deterministic math (`calc/savings.py`):** All cost and saving calculations happen in pure Python reading `config/materials.yaml`. Missing saving ranges (`null`) always report `"saving data not available"` and are never guessed.
- **Provider-isolated LLM (`llm/client.py`):** Uses `google-genai` with `GEMINI_API_KEY` from `.env` and the model name from `config/settings.yaml`. Only describes roof photos (without measuring) and explains retrieved document chunks + calculator results in simple Hindi.
- **Strict grounding & safety:** Every recommendation cites its source file and page number, falls back to `"इस बारे में मेरे पास जानकारी नहीं है"` when retrieval finds nothing relevant, labels every saving figure as an estimate citing its source study, and always displays roof safety warnings.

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
3. Set your chosen Gemini model in `config/settings.yaml`.
4. Ingest the PDFs into ChromaDB:
   ```bash
   python -m rag.ingest
   ```
5. Run unit tests:
   ```bash
   pytest tests/test_savings.py
   ```
6. Launch the Streamlit app:
   ```bash
   streamlit run app.py
   ```

## Related Work

This project builds on and credits the following foundational resources and tools:

- **NDMA Cool Roof Handbook** — *"House Owners' Guide to Alternate Roof Cooling Solutions"* (`data/Cool-Roof-Handbook.pdf`), providing accessible guidance, pros/cons, costs, lifespans, and climate-zone suitability across traditional and modern roof cooling options.
- **LBNL / IIIT Hyderabad Field Study** — (`data/1026804.pdf`), providing measured energy-saving field study results for cool roofs in India.
- **IIIT Hyderabad Cool Roof Calculator** — An established web-based calculator for estimating cool-roof impacts in Indian buildings.
- **Other Cool-Roof Tools** — Including city-level heat action plan calculators and commercial building energy simulation tools (e.g., EnergyPlus / eQUEST wrappers and municipal cool-roof portals).

### How Chhat Thandi Differs

Unlike city-scale portals or commercial building simulators, **Chhat Thandi** is designed specifically to be:
1. **House-level:** Tailored to individual household roof types (RCC flat, sloping, tin, thatch), area, cooling appliances, and monthly bills.
2. **Low-cost:** Filters options directly against a household's stated budget and highlights structural/application constraints up front.
3. **Traditional-materials-first:** Surfaces low-cost and traditional Indian cooling options (such as lime wash, mud phuska, broken china mosaic, thatch shading, and reflective coatings) alongside modern paints.
4. **Hindi-first:** Explains retrieved guidance, safety warnings, and calculator outputs in simple, everyday Hindi for homeowners.
