# POST-HOC EXPLORATION (Phase II/III already seen), not a blind validation

**Hypothesis 1 explored:** ERA5 peak smoothing & GHI deficit vs. 30-second logger / on-site CM3 pyranometer measurements.
- **Official blind result (unchanged):** See [reports/validation_report.md](validation_report.md) (`partly reproduces`). This post-hoc check never replaces the blind verdict.

## A. Hourly Simulation vs. Report Hourly Maxima (PDF p.36 Sec A2.4.1)
Comparing the frozen blind hourly predictions against the report's own **hourly** transition plots (`~50 C` concrete, `38 C` white, `65 C` black) rather than Table 2's 30-second spikes (`54.7 / 41.2 / 71.3 C`):
- Phase I bare concrete: simulated `52.7 C` vs. PDF hourly `~50 C` (`+2.7 C`)
- Phase II West white (`0.70`): simulated `43.4 C` vs. PDF hourly `~38 C` (`+5.4 C`)
- Phase II East black (`0.11`): simulated **`64.8 C`** vs. PDF hourly **`~65 C`** (`-0.2 C`)
- Hourly `Delta T` (black minus white): simulated `21.4 C` vs. PDF hourly `27.0 C` (`-5.6 C`)

## B. Single GHI-Matched Exploratory Run: Phase II ERA5 GHI Scaled by Measured Daytime Mean Ratio (`643.0 / 577.6 = 1.113`)
| Roof Case | Measured 30-s Max (C) | Official Blind Pred (C) | Post-Hoc GHI-Scaled Pred (C) | Post-Hoc Error (C / %) |
|---|---:|---:|---:|---|
| Phase II West (white `0.70`) | 41.2 | 43.4 | 44.5 | +3.3 (+8.1%) |
| Phase II East (black `0.11`) | 71.3 | 64.8 | 68.6 | -2.7 (-3.7%) |
| Phase II Black minus White `Delta T` | 30.1 | 21.4 | 24.1 | -6.0 (-20.0%) |
