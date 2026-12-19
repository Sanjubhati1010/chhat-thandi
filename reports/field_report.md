# Field Measurement Comparison Report — छत ठंडी (Chhat Thandi)

> **Privacy & Pre-Registration Notice:** Raw per-home sheets stay private in gitignored `data/field/`. This aggregated report shows only anonymous `site_id` codes and 2-decimal location summaries. Evaluation thresholds (`within 5.0 °C` for `>= 70%`; warmer/cooler pair order `>= 80%`) are read strictly from [docs/FIELD_CRITERIA.md](../docs/FIELD_CRITERIA.md) with zero model retuning.

## 1. Sample Sizes & Pre-Registered Criteria Results

- **Total field rows read:** `0`
- **Simulatable rows (frozen RCC / painted / thickness-known XPS):** `0`
- **Empirical-only rows (unsimulatable roofs / unknown layers):** `0`
- **Tape-patch divergent rows (`|surface_median_C - tape_patch_C| > 3.0 °C`):** `0`
- **Simulatable same-day, same-time roof pairs:** `0`
- **Empirical same-day, same-time roof pairs:** `0`

| Criterion (from `docs/FIELD_CRITERIA.md`) | Target | Observed Result | Sample Size | Status |
|---|---:|---:|---:|---|
| Pointwise `|pred - surface_median_C| <= 5.0 °C` | `>= 70%` | `N/A (0 simulatable rows)` | `0` | `PENDING DATA` |
| Same-day, same-time warmer/cooler pair order | `>= 80%` | `N/A (0 pairs)` | `0` | `PENDING DATA` |

![Field Predicted vs Measured Comparison](field_plot.png)

## 2. Simulatable Roofs: Frozen Model vs. Measured Outer Surface

*No simulatable field rows yet.*

## 3. Tape-Patch Divergent Readings (`|surface_median_C - tape_patch_C| > 3.0 °C`)

*No readings exceeded the 3 °C tape-patch divergence threshold.*

## 4. Empirical Comparison Table (Unsimulatable Roofs — Never Dropped)

*No empirical-only rows recorded.*

## 5. Same-Day, Same-Time Roof Pairs (Simulatable & Empirical)

*No same-day, same-time pairs available yet.*

## 6. Reporting Supplement (Not a Change of Criteria)

> **Non-independence warning:** Readings from the same roof (`site_id`) or the same calendar day (`date`) are **not independent** (shared concrete slab, thermal lag, and daily ERA5 grid forcing), so pooled pass rates above are **optimistic**. Pre-registered thresholds in [docs/FIELD_CRITERIA.md](../docs/FIELD_CRITERIA.md) remain unchanged.

### 6.1 Pass Rate per Site
*No per-site readings available yet.*

### 6.2 Pass Rate per Day
*No per-day readings available yet.*

### 6.3 Same-Day Option-minus-Baseline Pair Differences (Measured vs. Model)
*No same-day option-vs-baseline simulatable pairs available yet.*

## 7. Statement of Limits
- **Small sample size:** Convenience field sample covers only a small number of volunteer homes and cannot represent all urban/rural Rajasthan construction details.
- **IR thermometer emissivity error:** Uncalibrated handheld IR sensors can misread white coatings and bare shiny tin roofs by several °C; divergent readings (`> 3 °C` from matte black tape) are flagged above rather than silently edited.
- **Gridded ERA5 weather (~9–25 km) vs. rooftop microclimate:** Open-Meteo reanalysis misses local shading, roof parapet shelter, urban street-canyon heat, and sub-hour cloud transients.
- **Frozen model boundary assumptions:** No parameters, coating aged reflectances (`0.70`), or slab thicknesses were retuned against field readings.
