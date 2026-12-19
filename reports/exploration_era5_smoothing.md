# POST-HOC EXPLORATION (Phase II/III already seen), not a blind validation

**Hypothesis 1 explored:** ERA5 peak smoothing & GHI deficit vs. 30-second logger / on-site CM3 pyranometer measurements.
- **Official blind result (unchanged):** See [reports/validation_report.md](validation_report.md) (`partly reproduces`). This post-hoc check never replaces the blind verdict.

## A. Window-Matched Hourly Simulation vs. Report Hourly Transition Plots (`8 Mar – 10 Apr 2006`, PDF p.36 Sec A2.4.1 & Figs. 5–8)
Comparing the frozen hourly predictions over the **exact same `8 Mar – 10 Apr 2006` transition window** against Section A2.4.1 hourly curve maxima (`~50 C` concrete, `~38 C` white, `~65 C` black; an earlier draft mixed whole-phase May peaks with March–April plots and has been corrected):
- Phase I bare concrete (`8–24 Mar`): simulated `52.6 C` vs. PDF Sec A2.4.1 `~50 C` (`53–55 C` in Figs. 5–8)
- Phase II West white (`27 Mar – 10 Apr`, `0.70`): simulated `41.3 C` vs. PDF hourly `~38 C` (`+3.3 C`; `+4.3 to +5.3 C` vs `36–37 C` Figs. 5–6)
- Phase II East black (`27 Mar – 10 Apr`, `0.11`): simulated **`61.4 C`** vs. PDF hourly **`~65 C`** (`-3.6 C`; `-1.6 to -4.6 C` vs `63–66 C` Figs. 7–8)
- Window-matched hourly `Delta T` (black minus white): simulated `20.1 C` vs. PDF hourly `27.0 C` (`-6.9 C`; `-7.9 C` vs `~28.0 C` Figs. 5–8 midpoints)

## B. Single GHI-Matched Exploratory Run: Phase II ERA5 GHI Scaled by Measured Daytime Mean Ratio (`643.0 / 577.6 = 1.113`)
| Roof Case | Measured 30-s Max (C) | Official Blind Pred (C) | Post-Hoc GHI-Scaled Pred (C) | Post-Hoc Error (C / %) |
|---|---:|---:|---:|---|
| Phase II West (white `0.70`) | 41.2 | 43.4 | 44.5 | +3.3 (+8.1%) |
| Phase II East (black `0.11`) | 71.3 | 64.8 | 68.6 | -2.7 (-3.7%) |
| Phase II Black minus White `Delta T` | 30.1 | 21.4 | 24.1 | -6.0 (-20.0%) |
