# Phase C3 Diagnostics — LBNL/IIIT Satyam Learning Center (Hyderabad, 2006)

All findings below are read-only diagnostics on [data/1026804.pdf](file:///c:/Users/sanja/Desktop/chhat-thandi/data/1026804.pdf), cached 2006 Open-Meteo ERA5 weather in `data_cache/`, and the frozen Phase C2 blind validation run ([reports/validation_report_v1_blind.md](file:///c:/Users/sanja/Desktop/chhat-thandi/reports/validation_report_v1_blind.md)). Zero model parameters were modified.

---

## 1. Measurement Protocol & Environmental Evidence in `data/1026804.pdf`

| Diagnostic Question | Finding from `data/1026804.pdf` | Exact Citations |
|---|---|---|
| **Sampling & averaging interval** | Every sensor was scanned continuously (`~every 1 s`) and averaged values were recorded **every 30 seconds**. | PDF p.12 (report p.5), PDF p.32 (p.25), PDF p.35 (p.28) |
| **How "max roof surface temperature" was computed** | Table 2 lists **whole-phase maxima** (`54.7 °C` Phase I; `41.2 °C` West white & `71.3 °C` East black Phase II; `38.3 / 39.6 °C` Phase III) from the 30-second recorded logger series. By contrast, Section A2.4.1 explicitly reports lower **hourly time-series** maxima (`~50 °C` Phase I bare concrete, `38 °C` Phase II West white, `65 °C` Phase II East black) across the 2-week transition windows in Figures 5–10. | PDF p.14–15 (p.7–8 Table 2), PDF p.36 (p.29 Section A2.4.1) |
| **Measured solar radiation (GHI)** | Measured on-site with a Kipp & Zonen CM3 horizontal pyranometer (`±10%` daily sum accuracy). Instantaneous/hourly peak GHI is **not stated** in the report text; Table 2 reports only daytime **`9AM–5PM` averages**: Phase I `653 W/m²`, Phase II `643 W/m²`, Phase III `529 W/m²`. | PDF p.15 (p.8 Table 2), PDF p.32–34 (p.25–27) |
| **Measured wind speed** | **Silent:** Zero anemometers appear in Table 6 sensor inventory and no wind speeds are reported anywhere in `data/1026804.pdf`. | PDF p.32 (p.25 Table 6) |
| **White coating reflectance & aging trend** | West roof coated white **March 23–26, 2006** with initial reflectance **`0.80` (fresh)** and **`0.70` (aged)**; East roof coated black **March 23–26** and overcoated white **July 23–August 3, 2006** (`0.70` Phase III). The report is **silent on intermediate reflectance dates** or decay curve between `0.80` and `0.70`. | PDF p.13–15 (p.6–8), PDF p.36 (p.29 Table 8) |

---

## 2. ERA5 Reanalysis vs. Report Weather & Peak-Hour Heat Transfer Coefficients

Model exterior convection law: `h_conv = 5.6 + 4.0 * v_10m` (`W/(m²·K)`). Radiative sky exchange coefficient `h_rad` is linearized at `T_s_out` and Berdahl-Martin `T_sky`.

| Phase / Roof | ERA5 Peak GHI (W/m²) | ERA5 `9–17h` Mean (`Tair`, `GHI`) | Report `9AM–5PM` Mean (`Tair`, `GHI`) | Peak-Hour Stamp | `v_10m` at Peak (m/s) | `h_conv` (W/m²K) | `h_rad` (W/m²K) | `h_out_total` (W/m²K) |
|---|---:|---|---|---|---|---:|---:|---:|
| **Phase I West/East (bare `0.30`)** | 995.0 | `29.7 °C`, `641.4 W/m²` (`9–16h`: `693.8`) | `29.1 °C`, `653 W/m²` | `2006-03-20T14:00` | 2.50 | 15.60 | 6.44 | **22.04** |
| **Phase II West (white `0.70`)** | 1029.0 | `32.3 °C`, `577.6 W/m²` (`9–16h`: `622.8`) | `32.4 °C`, `643 W/m²` | `2006-05-08T15:00` | 1.22 | 10.48 | 6.32 | **16.80** |
| **Phase II East (black `0.11`)** | 1029.0 | `32.3 °C`, `577.6 W/m²` (`9–16h`: `622.8`) | `32.4 °C`, `643 W/m²` | `2006-05-07T13:00` | 0.36 | 7.04 | 6.55 | **13.59** |
| **Phase III West/East (white `0.70`)** | 935.0 | `27.3 °C`, `474.2 W/m²` (`9–16h`: `519.8`) | `27.2 °C`, `529 W/m²` | `2006-09-12T15:00` | 0.82 | 8.88 | 6.01 | **14.89** |

**Literature check on `h_out_total`:**
- **ISO 6946:2017** design winter/windy exterior surface resistance (`R_se = 0.04 m²·K/W`, assumed `v = 4 m/s`) implies `h_out = 25.0 W/(m²·K)`.
- Under calm daytime clear-sky conditions (`v ~ 0.3–1.5 m/s`), the classic linearized wind law (`h_c = 5.6–5.7 + 3.8–4.0 * v`, McAdams / Watmuff cited in Duffie & Beckman *Solar Engineering of Thermal Processes*, Ch. 3 & 6) plus radiant `h_rad ~ 6.0–6.6 W/(m²·K)` gives **`h_out_total ≈ 13–18 W/(m²·K)`** — directly consistent with our simulated `13.59–16.80 W/(m²·K)` in Phases II–III (`v = 0.36–1.22 m/s`). Note that at Phase II East's peak hour (`64.78 °C`), `v_10m = 0.36 m/s` is already near calm (`h_conv = 7.04` vs zero-wind intercept `5.60 W/(m²·K)`).

---

## 3. Hourly-Mean vs. 30-Second Instantaneous Peak Gap Estimate

Direct comparison between the report's own **30-second Table 2 maxima** (PDF p.15) and its **1-hour averaged transition plots** (Section A2.4.1, PDF p.36):

| Roof Condition | Report 30-s Max (Table 2, p.8) | Report Hourly Max (Sec A2.4.1, p.29) | 30-s minus Hourly Gap | Blind Hourly Simulation (`validate.py`) |
|---|---:|---:|---:|---:|
| Phase I bare concrete | `54.7 °C` | `~50 °C` | **`+4.7 °C`** | `52.7 °C` |
| Phase II West white | `41.2 °C` | `~38 °C` | **`+3.2 °C`** | `43.4 °C` |
| Phase II East black | `71.3 °C` | `~65 °C` | **`+6.3 °C`** | **`64.8 °C`** |
| **Phase II Black − White `ΔT`** | **`30.1 °C`** | **`27.0 °C`** (`65 - 38`) | **`+3.1 °C`** | `21.4 °C` |

- Notice two compounding effects:
  1. Moving from 1-hour averages to 30-second logger extrema raises measured peaks by `+3.2 °C` (white) to **`+6.3 °C` (black)** (`+3.1 °C` on black-vs-white `ΔT`!). Remarkably, our blind **hourly** simulation for East black (**`64.8 °C`**) matches the PDF's **hourly** East black figure (**`~65 °C`**) within `0.2 °C`.
  2. In Phase II, ERA5 `9AM–5PM` (`9–17h`) mean GHI is `577.6 W/m²` vs. `643 W/m²` measured on site (`-10.2%`, or `-3.1%` over `9–16h`). Because `h_total = 13.59 W/(m²·K)` on the black roof (`α = 0.89`), every `-100 W/m²` smoothing/underprediction in peak GHI lowers equilibrium surface temperature by `~0.89 * 100 / 13.59 = 6.5 °C` transiently minus slab storage damping.

---

## 4. Hypothesis Verdicts

*(Pre-declared metric notice: [config/validation_cases.yaml](../config/validation_cases.yaml) and [reports/validation_report.md](validation_report.md) pre-declared whole-phase 30-second maxima as the primary validation target; the hourly Figure 5–10 comparison in [reports/hourly_figures_table.md](hourly_figures_table.md) was added post-hoc after seeing results.)*

1. **Hypothesis 1 — ERA5 / hourly smoothing (`hourly reanalysis + 1-h resolution vs. 30-s maxima`): `partly supported`**
   - *Evidence:* PDF pp.12, 15, 32, 35, 36 show 30-second Table 2 maxima (`54.7`, `41.2`, `71.3 °C`) exceed Section A2.4.1 hourly curve maxima (`~50`, `38`, `65 °C`) by `3.2–6.3 °C`, and ERA5 Phase II daytime GHI (`577.6 W/m²`) trails Table 2's measured `643 W/m²` by `10.2%`. This **explains the black-roof gap** (`64.8 °C` model matches `63–66 °C` in Figs. 7–8 and `~65 °C` in Sec A2.4.1), **but does NOT explain the white/concrete over-prediction** (`43.4 °C` model vs `36–37 °C` in Figs. 5–6 / `~38 °C` Sec A2.4.1). **About 5-6 C of the black-vs-white difference is not explained** (`27.0 °C` hourly PDF `ΔT` vs `21.4 °C` model `ΔT`).
2. **Hypothesis 2 — Using 10 m ERA5 wind directly for rooftop convection: `cannot tell`**
   - *Evidence:* `data/1026804.pdf` has **zero wind measurements** (`Table 6` p.25 lists no anemometer). Additionally, at the Phase II East peak hour, ERA5 `v_10m` is already `0.36 m/s` (`h_conv = 7.04` vs `5.60` at zero wind), so unmeasured parapet shelter could add at most `~1.4 W/(m²·K)` reduction during that peak hour — though afternoon mean winds (`3.56 m/s` in Phase II) cannot be verified against site data. **Per Phase C3 rules, no post-hoc wind variant was run.**
3. **Hypothesis 3 — Time-varying white reflectance (`0.80` fresh March -> `0.70` aged later): `consistent with, based on one data point`**
   - *Evidence:* PDF pp.14–15, 36 state the March 23–26 white coating started at `0.80` fresh before aging to `0.70`, with zero intermediate measurements. Using `0.80` in Phase II West lowered predicted max (`43.4 -> 40.4 °C` vs `41.2 °C` Table 2 / `38 °C` hourly), while Phase III (months later at `0.70`) matched `38.3 / 39.6 °C`; however, only that single Phase II West observation supports this inference.
