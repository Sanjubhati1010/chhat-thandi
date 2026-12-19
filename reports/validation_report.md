# Phase C2 Validation Report — Satyam Learning Center (Hyderabad, 2006)

## Verdict: Model **partly reproduces the measurements (PRIMARY blind max outer surface temp within 9.1% / 6.5 °C and Phase II ΔT=21.4°C vs 30.1°C; SECONDARY slab/insulation interface flux diverges by up to 36.9% / 4.6 W/m²)**

## 1. Calibrated Unknowns (Fitted ONLY on Phase I, Frozen for Phases II & III)
- Effective plenum air temperature (`T_plenum` in `[20.0, 30.0] °C` per PDF p.50): **`27.50 °C`** (`interior`)
- Under-slab insulation thermal resistance (`R_ins` in `[1.36, 2.52] m²·K/W`, prior `1.94 ±30%`): **`1.36 m²·K/W`** (`HIT BOUND`; heat capacity treated as negligible)
- Source material properties used without tuning: `bare_concrete_slab` (`L = 0.1524 m`, `k = 1.58`, `rho = 2288`, `cp = 880`, `refl = 0.30`, `emit = 0.90`), `white_cool_coating` (`optical_only`, `refl = 0.70`, `emit = 0.90`), `black_roof_coating` (`optical_only`, `refl = 0.11`, `emit = 0.90`). Note: sensor-shield `0.85` (PDF p.34) was NOT used for any roof layer.

## 2. Primary Metric: Max Roof Outer-Surface Temperature (°C)

| Phase | Role | Roof | Measured (°C) | Predicted (°C) | Error (°C) | Error (%) |
|---|---|---|---:|---:|---:|---:|
| phase_1 | calibration | west | 54.7 | 52.7 | -2.0 | -3.6% |
| phase_1 | calibration | east | 54.7 | 52.7 | -2.0 | -3.6% |
| phase_2 | blind_validation | west | 41.2 | 43.4 | +2.2 | +5.3% |
| phase_2 | blind_validation | east | 71.3 | 64.8 | -6.5 | -9.1% |
| phase_3 | blind_validation | west | 38.3 | 38.9 | +0.6 | +1.5% |
| phase_3 | blind_validation | east | 39.6 | 38.9 | -0.7 | -1.8% |

### Cleanest Identical-Weather Test: Phase II Black minus White Max Surface Temp
- **Measured (East black minus West white):** `30.1 °C` (`71.3 - 41.2 °C`, identical on-site weather)
- **Predicted (Phase II East black `0.11` minus West white `0.70`):** `21.4 °C` (`64.8 - 43.4 °C`, error `-8.7 °C` / `-28.9%`)

## 3. Secondary Metric: Peak Flux at Slab/Insulation Interface (W/m²)
*Note: Measured by `HFT3-L` sensors between bottom of concrete slab and top of under-slab insulation (PDF pp.32, 34). Sensitive to unknown plenum temperature schedules and under-slab R-value.*

| Phase | Role | Roof | Measured (W/m²) | Predicted (W/m²) | Error (W/m²) | Error (%) |
|---|---|---|---:|---:|---:|---:|
| phase_1 | calibration | west | 12.8 | 12.1 | -0.7 | -5.6% |
| phase_1 | calibration | east | 11.0 | 12.1 | +1.1 | +9.8% |
| phase_2 | blind_validation | west | 12.6 | 8.0 | -4.6 | -36.9% |
| phase_2 | blind_validation | east | 21.9 | 18.4 | -3.5 | -16.1% |
| phase_3 | blind_validation | west | 7.6 | 5.6 | -2.0 | -26.2% |
| phase_3 | blind_validation | east | 8.6 | 5.6 | -3.0 | -34.8% |

![Measured vs Predicted Comparison](validation_plot.png)

## 4. Sensitivity Analysis

| Sweep | Case | Pred Max Outer Temp (°C) | Pred Peak Interface Flux (W/m²) |
|---|---|---:|---:|
| Reflectance -0.05 | Phase II West (white) | 45.09 | 8.74 |
| Reflectance -0.05 | Phase II East (black) | 66.69 | 19.25 |
| Reflectance +0.05 | Phase II West (white) | 41.76 | 7.25 |
| Reflectance +0.05 | Phase II East (black) | 62.85 | 17.49 |
| Air temp -1.0 C | Phase II West (white) | 42.45 | 7.37 |
| Air temp -1.0 C | Phase II East (black) | 63.92 | 17.83 |
| Air temp +1.0 C | Phase II West (white) | 44.30 | 8.53 |
| Air temp +1.0 C | Phase II East (black) | 65.63 | 18.92 |
| Concrete k = 1.30 W/(m*K) | Phase I bare | 53.41 | 11.35 |
| Concrete k = 1.30 W/(m*K) | Phase II West (white) | 43.64 | 7.57 |
| Concrete k = 1.30 W/(m*K) | Phase II East (black) | 65.91 | 17.41 |
| Concrete k = 1.58 W/(m*K) | Phase I bare | 52.75 | 12.08 |
| Concrete k = 1.58 W/(m*K) | Phase II West (white) | 43.38 | 7.95 |
| Concrete k = 1.58 W/(m*K) | Phase II East (black) | 64.78 | 18.37 |
| Concrete k = 2.00 W/(m*K) | Phase I bare | 52.18 | 12.88 |
| Concrete k = 2.00 W/(m*K) | Phase II West (white) | 43.14 | 8.34 |
| Concrete k = 2.00 W/(m*K) | Phase II East (black) | 63.70 | 19.34 |
| Outer emittance = 0.80 | Phase I bare | 53.31 | 12.39 |
| Outer emittance = 0.80 | Phase II West (white) | 43.75 | 8.13 |
| Outer emittance = 0.80 | Phase II East (black) | 66.00 | 18.94 |
| Outer emittance = 0.90 | Phase I bare | 52.75 | 12.08 |
| Outer emittance = 0.90 | Phase II West (white) | 43.38 | 7.95 |
| Outer emittance = 0.90 | Phase II East (black) | 64.78 | 18.37 |
| Outer emittance = 0.95 | Phase I bare | 52.48 | 11.93 |
| Outer emittance = 0.95 | Phase II West (white) | 43.20 | 7.86 |
| Outer emittance = 0.95 | Phase II East (black) | 64.19 | 18.10 |
| Black reflectance = 0.10 | Phase II East (black) | 65.16 | 18.55 |
| Black reflectance = 0.12 | Phase II East (black) | 64.39 | 18.20 |

## 5. Weakest Assumptions & Honest Discrepancies
1. **Gridded ERA5 reanalysis vs on-site rooftop sensors:** Open-Meteo historical hourly weather at `(17.395°N, 78.450°E)` smooths local urban microclimate, wind gusts, and instantaneous 30-second pyranometer peaks (which govern whole-phase maxima).
2. **Unknown hourly plenum schedule & `under_slab_insulation` spec:** `T_plenum` is idealized as constant over all 24 hours across a phase despite the PDF reporting `20–30 °C` swings depending on outdoor surface temp (p.43), and `R = 1.94 m²·K/W` assumes imperial `R-11` units from a general PDF footnote (p.30) with zero insulation heat capacity.
3. **Roof slab / `3"` flooring ambiguity (PDF p.24):** Only the `6"` (`0.1524 m`) slab was modeled; whether the `"3\" thick flooring"` was floor finish below or screed above the slab is unclear in the report.
4. **Concrete thermal emittance proxy (`0.90`) & wind convection correlation:** Emittance (`0.90`, `0.80–0.90` concrete tile proxy) and outer film law (`5.6 + 4.0*v`) were not measured directly at Satyam Learning Center.
5. **Whole-phase peak metric vs hourly weather:** Instantaneous roof surface spikes depend heavily on peak-hour solar + low wind coincidence inside each multi-month period, whereas interface heat flux lags thermally and depends directly on interior boundary conditions.

