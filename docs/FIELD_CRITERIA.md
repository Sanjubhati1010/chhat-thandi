# Pre-Registered Field Agreement Criteria — छत ठंडी (Chhat Thandi)

> **PRE-REGISTRATION NOTICE (LOCKED BEFORE DATA COLLECTION):**  
> This document is written and committed **before any residential field measurement data exists**. In compliance with the Phase C3-c Validation Freeze rule, the numerical thresholds below are fixed prior to field collection and **MUST NOT be changed after seeing field results**. Any future revision must be recorded as a new, dated amendment appended below while preserving this original text untouched.

---

## 1. Pre-Registered Numerical Thresholds (Original Specification)

Evaluation applies via [scripts/field_compare.py](../scripts/field_compare.py) using the **already-frozen physics model** (`T_plenum = 27.50 °C` fallback / measured `room_air_C` inner boundary, frozen [config/layers.yaml](../config/layers.yaml), [config/materials_library.yaml](../config/materials_library.yaml), and Open-Meteo ERA5 weather; **zero retuning**).

1. **Pointwise Temperature Agreement Criterion (`>= 70%` within `5 °C`):**
   - **Definition:** Across all simulatable roof readings (`bare RCC`, `painted RCC`, and `XPS over RCC` where thickness is recorded), the model outer-surface temperature must fall within **`5.0 °C`** (`|predicted_C - surface_median_C| <= 5.0 °C`) for at least **`70 percent`** (`>= 70.0%`) of readings.
2. **Pairwise Warmer / Cooler Ordering Criterion (`>= 80%` correct pairs):**
   - **Definition:** Across all same-day, same-time pairs of distinct simulatable roofs (`|surface_median_A - surface_median_B| > 0`), the model must predict the same sign of difference (`sign(pred_A - pred_B) == sign(meas_A - meas_B)`) in at least **`80 percent`** (`>= 80.0%`) of pairs.

---

## 2. Protocol Rules for Outliers, Tape Patch & Unsimulatable Roofs

- **Tape-patch outlier rule:** As defined in [docs/FIELD_PROTOCOL.md](FIELD_PROTOCOL.md), any reading (simulatable or empirical) where `|surface_median_C - tape_patch_C| > 3.0 °C` must be flagged and reported in a dedicated table alongside the primary all-rows result. Rows may **never** be excluded post-hoc for other reasons.
- **Unsimulatable roofs (`mud phuska`, `thatch`, `tin`, unknown layers/thicknesses):** Never dropped and never faked with proxy material properties. They are routed to the separate **empirical comparison** tables (measured surface & ceiling temperatures and same-day pairs).

---

## 3. Dated Amendments Log

- *None. (Original pre-registered criteria in force; no field data collected as of creation.)*
