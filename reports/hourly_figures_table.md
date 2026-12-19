# Window-Matched Hourly Figure Comparison (Section A2.4.1, Figures 5–10 of `data/1026804.pdf`)

> **Post-hoc & freeze disclosure:** The **pre-declared** primary validation metric in [config/validation_cases.yaml](../config/validation_cases.yaml) and [reports/validation_report.md](validation_report.md) is the **whole-phase maximum** from Table 2 (`30-second` logger averages). This comparison was **added post-hoc after seeing the blind results** and corrected in **Phase C3-c** because an earlier draft mixed whole-phase model peaks (e.g., May) against short-window figure readings (`8 Mar – 10 Apr` and monsoon `Jul–Aug`). Every model value below is now strictly **window-matched** using the already-frozen model (`T_plenum = 27.50 °C`, `R_ins = 1.36 m²·K/W`, unchanged `config/layers.yaml`, Open-Meteo ERA5 weather). Zero parameters were changed and no new variants were tuned.

> **Reading accuracy notice:** Every value in "Figure Reading" was visually read from the printed time-series axes in [data/1026804.pdf](../data/1026804.pdf) and is **`approximate, read from figure, about +-2 C`**.

---

## 1. Window-Matched Hourly Maximum Comparison (Figures 5–10)

| Figure | PDF Page (Printed) | Figure Window & Coating State | Roof | Figure Reading (approx., read from figure, about +-2 C) | Model Window-Matched Max (°C) | Difference (`model - figure`, °C) | Notes |
|---|---|---|---|---:|---:|---:|---|
| Fig. 5 (pre) | 37 (30) | `8–24 Mar 2006` (Phase I bare) | West (Loc 1) | `~54 °C` *(approximate, read from figure, about +-2 C)* | **52.6** (`20-Mar 14:00`) | **-1.4** | Subplot title misprints `"Location 2"`; caption `"Location 1"`. |
| Fig. 6 (pre) | 38 (31) | `8–24 Mar 2006` (Phase I bare) | West (Loc 2) | `~53 °C` *(approximate, read from figure, about +-2 C)* | **52.6** (`20-Mar 14:00`) | **-0.4** | Clear peak above `50 °C` gridline on Mar 21–22. |
| Fig. 7 (pre) | 39 (32) | `8–24 Mar 2006` (Phase I bare) | East (Loc 1) | `~55 °C` *(approximate, read from figure, about +-2 C)* | **52.6** (`20-Mar 14:00`) | **-2.4** | `0–70 °C` vertical scale. |
| Fig. 8 (pre) | 40 (33) | `8–24 Mar 2006` (Phase I bare) | East (Loc 2) | `~54 °C` *(approximate, read from figure, about +-2 C)* | **52.6** (`20-Mar 14:00`) | **-1.4** | `0–70 °C` vertical scale. |
| **Fig. 5 (post)** | 37 (30) | **`27 Mar – 10 Apr 2006` (Phase II white)** | West (Loc 1) | `~37 °C` *(approximate, read from figure, about +-2 C)* | **41.3** (`10-Apr 14:00`) | **+4.3** | White aged `0.70` in frozen model (`0.80` fresh in PDF). |
| **Fig. 6 (post)** | 38 (31) | **`27 Mar – 10 Apr 2006` (Phase II white)** | West (Loc 2) | `~36 °C` *(approximate, read from figure, about +-2 C)* | **41.3** (`10-Apr 14:00`) | **+5.3** | Same frozen West white run over exact plotted window. |
| **Fig. 7 (post)** | 39 (32) | **`27 Mar – 10 Apr 2006` (Phase II black)** | East (Loc 1) | `~63 °C` *(approximate, read from figure, about +-2 C)* | **61.4** (`10-Apr 13:00`) | **-1.6** | Window-matched peak; earlier comparison wrongly used May `64.8 °C`. |
| **Fig. 8 (post)** | 40 (33) | **`27 Mar – 10 Apr 2006` (Phase II black)** | East (Loc 2) | `~66 °C` *(approximate, read from figure, about +-2 C)* | **61.4** (`10-Apr 13:00`) | **-4.6** | Peak on Apr 6–8 exceeds `65 °C`. |
| Fig. 9 (pre) | 41 (34) | `11–22 Jul 2006` (Phase II late black) | East (Loc 1) | `~50 °C` *(approximate, read from figure, about +-2 C)* | **44.6** (`16-Jul 14:00`) | **-5.4** | Monsoon cloudy days (`11–22 Jul`). |
| Fig. 10 (pre) | 42 (35) | `11–22 Jul 2006` (Phase II late black) | East (Loc 2) | `~55 °C` *(approximate, read from figure, about +-2 C; partial trace)* | **44.6** (`16-Jul 14:00`) | **-10.4** | Sensor gap `13–19 Jul` missing in PDF plot. |
| Fig. 9 (post) | 41 (34) | `4–14 Aug 2006` (Phase III white) | East (Loc 1) | `~32 °C` *(approximate, read from figure, about +-2 C)* | **32.0** (`14-Aug 14:00`) | **0.0** | Monsoon August window only (`East` white `0.70`). |
| Fig. 10 (post) | 42 (35) | `4–14 Aug 2006` (Phase III white) | East (Loc 2) | `~31 °C` *(approximate, read from figure, about +-2 C)* | **32.0** (`14-Aug 14:00`) | **+1.0** | Monsoon August window only (`East` white `0.70`). |

---

## 2. Window-Matched Phase II (`27 Mar – 10 Apr 2006`) Black-minus-White `ΔT`

- **Frozen model (`27 Mar – 10 Apr 2006` window):** East black **`61.4 °C`** minus West white **`41.3 °C`** = **`20.1 °C`**
- **Figures 5–8 peak readings (`27 Mar – 10 Apr 2006`):** East black `63–66 °C` (midpoint `64.5 °C`) minus West white `36–37 °C` (midpoint `36.5 °C`) = **`~28.0 °C`** (`±2.8 °C` reading uncertainty; PDF Sec A2.4.1 text summarizes `~65 - ~38 = ~27.0 °C`)
- **Window-matched hourly `ΔT` shortfall:** **`~6.9–7.9 °C`** (`27.0 - 20.1 = 6.9 °C` vs Sec A2.4.1 text; `28.0 - 20.1 = 7.9 °C` vs Figures 5–8 midpoints)

## 3. Corrected Interpretation (After Removing Earlier Cross-Period Error)

1. In our earlier comparison table, whole-phase May model maxima (`64.8 °C` black, `43.4 °C` white, `ΔT = 21.4 °C`) were mistakenly compared against March–April short-window figures, which falsely suggested the black hourly peak matched within `~0.2 °C` and left an apparent `"~5–6 °C"` gap attributed mainly to white over-prediction.
2. **When matched to the exact `27 Mar – 10 Apr` window**, the gap splits cleanly into two parts:
   - **White roof over-prediction:** **`+3.3 °C` to `+5.3 °C`** (`41.3 °C` model vs `~36–38 °C` measured hourly).
   - **Black roof under-prediction:** **`-1.6 °C` to `-4.6 °C`** (`61.4 °C` model vs `~63–66 °C` measured hourly).
   - Together, **`~6.9–7.9 °C`** of the hourly black-minus-white difference in `27 Mar – 10 Apr` remains unexplained even after removing the `~3.1 °C` (`30.1` vs `27.0 °C`) 30-second-vs-hourly sampling difference.
   - **Known freeze mismatch (`data/1026804.pdf` PDF pp.13–15, 36):** The frozen run used a static aged reflectance of 0.70 for the white coating although the coating was freshly applied (about 0.80) in the 27 Mar-10 Apr window; this is a known mismatch that may explain part of the white-roof over-prediction. It is NOT corrected because of the validation freeze.
3. For the `4–14 Aug` Phase III start window (Figs. 9–10), matching windows removes the apparent `+7 °C` mismatch: model **`32.0 °C`** closely matches **`~31–32 °C`** (`0.0` to `+1.0 °C`).
