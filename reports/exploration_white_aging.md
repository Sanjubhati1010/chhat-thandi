# POST-HOC EXPLORATION (Phase II/III already seen), not a blind validation

**Hypothesis 3 explored:** Fresh white coating reflectance `0.80` (applied Mar 23-26, 2006, PDF p.14-15) vs. static aged `0.70` during Phase II peak heat (~6 weeks post-application).
- **Official blind result (unchanged):** See [reports/validation_report.md](validation_report.md) (`partly reproduces`). This post-hoc check never replaces the blind verdict.

## Single Run Comparison (Phase II West with `solar_reflectance = 0.80`, frozen `T_plenum = 27.50 C`, `R_ins = 1.36`)
| Roof Case | Measured Max (C) | Official Blind (`0.70` aged) | Post-Hoc (`0.80` fresh) | Post-Hoc Error (C / %) |
|---|---:|---:|---:|---|
| Phase II West white | 41.2 (30-s) / ~38 (hr) | 43.4 C | **40.4 C** | -0.8 C vs 30-s / +2.4 C vs PDF hr |
| Phase II East black (`0.11`) | 71.3 | 64.8 C | 64.8 C (unchanged) | -6.5 C (-9.1%) |
| Phase II Black minus White `Delta T` | 30.1 C | 21.4 C | **24.4 C** | -5.7 C (-19.0%) |
| Secondary: West Peak Interface Flux (W/m2) | 12.6 | 8.0 | 6.5 | -6.1 W/m2 |

**Takeaway:** Fresh reflectance `0.80` eliminates the West white overprediction (`43.4 -> 40.4 C`) and improves Phase II `Delta T` (`21.4 -> 24.4 C`), though East black peak underprediction (`-6.5 C`) from ERA5 smoothing remains.
