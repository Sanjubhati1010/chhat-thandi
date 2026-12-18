# Phase C Validation Report — Satyam Learning Center (Hyderabad, 2006)

## Status: BLOCKED BY NULL MATERIAL PROPERTIES IN `config/layers.yaml`

No synthetic or guessed material properties were substituted. Execution stopped before calibration/prediction because `config/layers.yaml` leaves required physical properties `null`.

## 1. What Was Found vs Not Found in `data/1026804.pdf`

### Found (with exact PDF & printed page citations)
- **Site & roof area:** Satyam Learning Center (SLC) (Hyderabad, India, 2006); two adjacent buildings (`700 m²` each) — *PDF p.15 / report p.8*.
- **Structure & slab:** G+1 concrete and brick beam-column buildings facing E-W; **`6"` (`0.1524 m`) concrete slab**, `3" thick flooring`, `3'` air-conditioning plenum, **gypsum board** false ceiling — *PDF p.31 / report p.24*.
- **Underside insulation & sensor position:** Roof insulation is installed on the **underside of the concrete slab**; `Campbell Scientific HFT3-L` heat flux sensors sit **between the bottom surface of the concrete slab and the top of the underside roof insulation** — *PDF p.32, 34 / report p.25, 27*.
- **Plenum temperature span:** Ceiling return plenum temperature ranges across `10 K` (**`20 °C` to `30 °C`**) — *PDF p.50 / report p.43*.
- **Measured targets & reflectances (whole-phase maxima):** Phase I (`0.30`, `54.7 °C`, flux `12.8`/`11.0 W/m²`), Phase II (`0.70` aged / `0.80` fresh white `41.2 °C`, `12.6 W/m²`; `0.10`–`0.12` black `71.3 °C`, `21.9 W/m²`; `ΔT = 30.1 °C`), Phase III (`0.70` white `38.3`/`39.6 °C`, `7.6`/`8.6 W/m²`) — *PDF p.13–15, 36 / report p.6–8, 29*.
- **Urban modeling coordinate box:** `17.23°N–17.56°N, 78.3°E–78.6°E` — *PDF p.79 / report p.72*.

### NOT Found in `data/1026804.pdf` (unknown parameters)
- Thermal conductivity `k`, density `ρ`, specific heat `c_p`, and thermal emittance `ε` of the concrete slab, `3"` flooring/screed, white coating, and black coating.
- Dry-film thickness of white and black coatings.
- Material, thickness, or `R`-value of the underside roof insulation (and whether `"3\" thick flooring"` is an interior floor finish or a top roof screed).
- Conditioned lab/plenum indoor air temperature time series or AC setpoint schedules.
- Exact street address / lat-lon of the Satyam Learning Center campus (only the regional Hyderabad box is stated).
- Note: Phase II lists black coating reflectance as `0.10` in Table 2 (p.8) and `0.12` in Sections 4.3 & A2.3 (p.6, p.29).

## 2. Exact Values Needed in `config/layers.yaml` to Unblock Validation

| Layer ID (`config/layers.yaml`) | Missing `null` Properties Needed | Purpose / Context |
|---|---|---|
| `bare_concrete_slab` | `thickness_m`, `conductivity_W_mK`, `density_kg_m3`, `specific_heat_J_kgK`, `solar_reflectance`, `thermal_emittance` | Phase I validation (Satyam bare concrete, 6 in reported on 1026804.pdf p.24; reflectance ~0.30 reported on p.7, thermal k/rho/cp/emittance from published concrete data) & Rajasthan baseline RCC roof |
| `white_cool_coating` | `thickness_m`, `conductivity_W_mK`, `density_kg_m3`, `specific_heat_J_kgK`, `solar_reflectance`, `thermal_emittance` | Phase II West & Phase III West/East validation (aged reflectance ~0.70 reported on 1026804.pdf p.7-8; dry film thickness, k, rho, cp, thermal_emittance from published elastomeric/acrylic specs) |
| `black_roof_coating` | `thickness_m`, `conductivity_W_mK`, `density_kg_m3`, `specific_heat_J_kgK`, `solar_reflectance`, `thermal_emittance` | Phase II East validation (reflectance 0.10-0.12 reported on 1026804.pdf p.6, 8, 29; film thickness, k, rho, cp, thermal_emittance from published black coating specs) |

**Optional / Calibrated Unknown Note (`under_slab_insulation`):** `thickness_m`, `conductivity_W_mK`, `density_kg_m3`, `specific_heat_J_kgK` are also `null`. If populated from a verified spec, they will be used directly; otherwise `under_slab_R` and `T_plenum` remain the Phase I calibration free parameters.

## 3. Verdict

**Blocked (did not run):** Simulation validation cannot be judged credible or non-credible until the published material properties in `config/layers.yaml` are filled in.
