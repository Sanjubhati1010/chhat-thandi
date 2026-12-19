# Hourly Figure Comparison (Section A2.4.1, Figures 5–10 of `data/1026804.pdf`)

> **Post-hoc disclosure:** The **pre-declared** primary validation metric in [config/validation_cases.yaml](../config/validation_cases.yaml) and [reports/validation_report.md](validation_report.md) is the **whole-phase maximum** from Table 2 (`30-second` logger averages). This hourly figure comparison was **added post-hoc after seeing the blind results**; no model parameters were changed and no new simulation variants were run.

> **Reading accuracy notice:** Every value in the "Figure Peak Read" column below was visually read from the printed time-series axes in [data/1026804.pdf](../data/1026804.pdf) and is **`approximate, read from figure, about +-2 C`**. Note also that Figures 5–8 cover only the 2-week transition window (`8 Mar – 10 Apr 2006`), missing Phase II's hotter May days, and Figures 9–10 cover `11 Jul – 14 Aug 2006` (monsoon), whereas the model column lists the already-computed **whole-phase** hourly maximum from `reports/validation_report.md`.

---

## 1. Per-Figure Reading vs. Whole-Phase Model Hourly Maximum

| Figure | PDF Page (Printed) | Phase & Sub-Period Plotted | Roof (Building / Sensor Loc) | Figure Peak Read (All values: approximate, read from figure, about +-2 C) | Model Whole-Phase Hourly Max (°C) | Error (`model - figure`, °C) | Axis / Data Quality Notes |
|---|---|---|---|---:|---:|---:|---|
| Fig. 5 (pre) | 37 (30) | Phase I end (`8–24 Mar`, Concrete) | West (Loc 1) | `54 °C` *(approximate, read from figure, about +-2 C)* | 52.7 | -1.3 | Subplot title prints `"Location 2"` while caption says `"Location 1"`. |
| Fig. 5 (post) | 37 (30) | Phase II start (`27 Mar – 10 Apr`, White) | West (Loc 1) | `37 °C` *(approximate, read from figure, about +-2 C)* | 43.4 | +6.4 | Plotted window ends Apr 10; Phase II model peak occurred in May (`0.70` aged vs `0.80` fresh). |
| Fig. 6 (pre) | 38 (31) | Phase I end (`8–24 Mar`, Concrete) | West (Loc 2) | `53 °C` *(approximate, read from figure, about +-2 C)* | 52.7 | -0.3 | Clear diurnal trace cleanly above `50 °C` gridline on Mar 21–22. |
| Fig. 6 (post) | 38 (31) | Phase II start (`27 Mar – 10 Apr`, White) | West (Loc 2) | `36 °C` *(approximate, read from figure, about +-2 C)* | 43.4 | +7.4 | Pre-May transition window only. |
| Fig. 7 (pre) | 39 (32) | Phase I end (`8–24 Mar`, Concrete) | East (Loc 1) | `55 °C` *(approximate, read from figure, about +-2 C)* | 52.7 | -2.3 | `0–70 °C` vertical scale. |
| Fig. 7 (post) | 39 (32) | Phase II start (`27 Mar – 10 Apr`, Black) | East (Loc 1) | `63 °C` *(approximate, read from figure, about +-2 C)* | 64.8 | +1.8 | Pre-May transition window (`6–8 Apr`). |
| Fig. 8 (pre) | 40 (33) | Phase I end (`8–24 Mar`, Concrete) | East (Loc 2) | `54 °C` *(approximate, read from figure, about +-2 C)* | 52.7 | -1.3 | `0–70 °C` vertical scale. |
| Fig. 8 (post) | 40 (33) | Phase II start (`27 Mar – 10 Apr`, Black) | East (Loc 2) | `66 °C` *(approximate, read from figure, about +-2 C)* | 64.8 | -1.2 | Peak on Apr 6–8 exceeds `65 °C`. |
| Fig. 9 (pre) | 41 (34) | Phase II late (`11–22 Jul`, Black) | East (Loc 1) | `50 °C` *(approximate, read from figure, about +-2 C)* | 64.8 | +14.8 | Monsoon cloudy days (`11–22 Jul`), not comparable to May whole-phase max. |
| Fig. 9 (post) | 41 (34) | Phase III start (`4–14 Aug`, White) | East (Loc 1) | `32 °C` *(approximate, read from figure, about +-2 C)* | 38.9 | +6.9 | Monsoon August only; Phase III runs through Dec 16. |
| Fig. 10 (pre) | 42 (35) | Phase II late (`11–22 Jul`, Black) | East (Loc 2) | `55 °C` *(approximate, read from figure, about +-2 C; partial trace)* | 64.8 | +9.8 | **Data gap (`13–19 Jul` missing in plot)**; only Jul 11–12 & 19–22 visible (`monsoon`). |
| Fig. 10 (post) | 42 (35) | Phase III start (`4–14 Aug`, White) | East (Loc 2) | `31 °C` *(approximate, read from figure, about +-2 C)* | 38.9 | +7.9 | Monsoon August window only. |

---

## 2. Phase II Black-minus-White Difference (`ΔT`): Figures vs. Model

- **Report pre-declared 30-second Table 2 maxima (PDF p.15):** `71.3 °C (East black) - 41.2 °C (West white) = 30.1 °C`
- **Report hourly text summary (PDF p.36 Sec A2.4.1):** `~65 °C (black) - ~38 °C (white) = ~27.0 °C`
- **Hourly Figures 5–8 peak readings (`27 Mar – 10 Apr`):** East black `63–66 °C` (midpoint `64.5 °C`) minus West white `36–37 °C` (midpoint `36.5 °C`) = **`~28.0 °C`** (`±2.8 °C` combined reading uncertainty)
- **Frozen blind hourly model (`reports/validation_report.md`):** `64.8 °C (East black) - 43.4 °C (West white) = 21.4 °C`

## 3. What Remains Unexplained After 30-s vs. Hourly Sampling

1. Comparing Table 2's 30-second `ΔT` (`30.1 °C`) against Section A2.4.1's hourly `ΔT` (`~27.0 °C`, or `~28.0 °C` in Figs 5–8) accounts for **`~2.1–3.1 °C`** of the gap (`~8.7 °C` total blind `ΔT` shortfall).
2. **About 5-6 C of the black-vs-white difference is not explained** by 30-s vs. hourly sampling alone (`27.0 - 21.4 = 5.6 °C`).
3. Crucially, the black-roof hourly simulation (`64.8 °C`) agrees with Figures 7–8 (`63–66 °C`, Sec A2.4.1 `~65 °C`) to within `-1.2` to `+1.8 °C`, so the remaining `~5–6 °C` unexplained difference comes primarily from the model **over-predicting the white roof** (`43.4 °C` vs `~36–38 °C` in Figs 5–6 / Sec A2.4.1 and `41.2 °C` in Table 2), where static aged `0.70` reflectance (vs `0.80` fresh in Mar–May) accounts for part (~`3.0 °C` post-hoc) and ERA5/film-law discrepancies account for the rest.
