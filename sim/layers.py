"""Layer library loader and RoofAssembly validation for Chhat Thandi physics engine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Sequence

import yaml

DEFAULT_LAYERS_PATH = Path(__file__).resolve().parent.parent / "config" / "layers.yaml"

# ISO 6946:2017 Table 7 horizontal element with downward heat flow:
# R_si = 0.17 m^2*K/W -> h_in = 1 / 0.17 ~= 5.88 W/(m^2*K).
DEFAULT_H_IN_W_M2K = 5.88

REQUIRED_THERMAL_PROPERTIES: tuple[str, ...] = (
    "thickness_m",
    "conductivity_W_mK",
    "density_kg_m3",
    "specific_heat_J_kgK",
)
REQUIRED_OUTER_SURFACE_PROPERTIES: tuple[str, ...] = (
    "solar_reflectance",
    "thermal_emittance",
)
SCHEMA_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "thickness_m",
    "conductivity_W_mK",
    "density_kg_m3",
    "specific_heat_J_kgK",
    "solar_reflectance",
    "thermal_emittance",
    "source",
    "confidence",
)


class LayerPropertyError(ValueError):
    """Raised when a required material property is null, missing, or unphysical."""


@dataclass(frozen=True)
class InnerBoundaryCondition:
    """Indoor boundary condition paired with a constant or hourly indoor air temperature."""

    mode: Literal["constant", "schedule"] = "constant"
    air_temp_C: float | Sequence[float] = 28.0
    h_in_W_m2K: float = DEFAULT_H_IN_W_M2K

    def validate(self, expected_hours: int | None = None) -> None:
        if self.h_in_W_m2K is None or not math.isfinite(float(self.h_in_W_m2K)) or float(self.h_in_W_m2K) <= 0:
            raise LayerPropertyError(
                f"Inner boundary 'h_in_W_m2K' must be a finite positive number, got {self.h_in_W_m2K!r}."
            )
        if self.mode == "constant":
            if isinstance(self.air_temp_C, (list, tuple)):
                raise LayerPropertyError("Inner boundary 'air_temp_C' must be scalar when mode='constant'.")
            if self.air_temp_C is None or not math.isfinite(float(self.air_temp_C)):
                raise LayerPropertyError(
                    f"Inner boundary 'air_temp_C' is invalid: {self.air_temp_C!r}."
                )
        elif self.mode == "schedule":
            if not isinstance(self.air_temp_C, (list, tuple)) or len(self.air_temp_C) == 0:
                raise LayerPropertyError(
                    "Inner boundary 'air_temp_C' must be a non-empty hourly sequence when mode='schedule'."
                )
            if expected_hours is not None and len(self.air_temp_C) != expected_hours:
                raise LayerPropertyError(
                    f"Inner boundary schedule length ({len(self.air_temp_C)}) does not match weather hours ({expected_hours})."
                )
            for idx, val in enumerate(self.air_temp_C):
                if val is None or not math.isfinite(float(val)):
                    raise LayerPropertyError(
                        f"Inner boundary schedule 'air_temp_C[{idx}]' is invalid: {val!r}."
                    )
        else:
            raise LayerPropertyError(f"Unsupported inner boundary mode: {self.mode!r}.")


@dataclass(frozen=True)
class MaterialLayer:
    """Single roof layer supporting solid, optical-only, or pure-resistance definitions.

    - Standard solid layer: requires thickness_m, conductivity_W_mK, density_kg_m3, and
      specific_heat_J_kgK (plus solar_reflectance & thermal_emittance when exposed outermost).
    - Optical-only layer (`optical_only=True`): has zero thickness/thermal properties and
      only overrides the outermost solar_reflectance and thermal_emittance of the layer below.
    - Pure-resistance layer (`thermal_resistance_m2K_W` set): models lumped steady R-value
      (e.g., under-slab insulation); heat capacity of that layer is treated as negligible.
    """

    id: str
    name: str
    thickness_m: float | None = None
    conductivity_W_mK: float | None = None
    density_kg_m3: float | None = None
    specific_heat_J_kgK: float | None = None
    solar_reflectance: float | None = None
    thermal_emittance: float | None = None
    source: str | None = None
    confidence: str | None = None
    needed_for: str | None = None
    optical_only: bool = False
    thermal_resistance_m2K_W: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "MaterialLayer":
        optical_only = bool(raw.get("optical_only", False))
        r_val = raw.get("thermal_resistance_m2K_W")
        required_keys = ["id", "name", "solar_reflectance", "thermal_emittance", "source", "confidence"]
        if not optical_only and r_val is None:
            required_keys = list(SCHEMA_FIELDS)

        missing_keys = [k for k in required_keys if k not in raw]
        if missing_keys:
            raise LayerPropertyError(
                f"Layer {raw.get('id', '<unknown>')!r} is missing schema key(s): {', '.join(missing_keys)}"
            )
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            thickness_m=None if raw.get("thickness_m") is None else float(raw["thickness_m"]),
            conductivity_W_mK=None if raw.get("conductivity_W_mK") is None else float(raw["conductivity_W_mK"]),
            density_kg_m3=None if raw.get("density_kg_m3") is None else float(raw["density_kg_m3"]),
            specific_heat_J_kgK=None if raw.get("specific_heat_J_kgK") is None else float(raw["specific_heat_J_kgK"]),
            solar_reflectance=None if raw.get("solar_reflectance") is None else float(raw["solar_reflectance"]),
            thermal_emittance=None if raw.get("thermal_emittance") is None else float(raw["thermal_emittance"]),
            source=None if raw.get("source") is None else str(raw["source"]),
            confidence=None if raw.get("confidence") is None else str(raw["confidence"]),
            needed_for=None if raw.get("needed_for") is None else str(raw["needed_for"]),
            optical_only=optical_only,
            thermal_resistance_m2K_W=None if r_val is None else float(r_val),
        )


@dataclass(frozen=True)
class RoofAssembly:
    """Ordered stack of layers from outside (index 0) to inside (index -1) + inner boundary.

    Note: Any layer specified via ``thermal_resistance_m2K_W`` contributes steady thermal
    resistance only and its thermal capacitance is treated as negligible.
    """

    layers: tuple[MaterialLayer, ...] | list[MaterialLayer]
    inner_boundary: InnerBoundaryCondition

    def validate(self, require_outer_optical: bool = True, expected_hours: int | None = None) -> None:
        if not self.layers:
            raise LayerPropertyError("RoofAssembly must contain at least one layer.")

        solid_count = 0
        for idx, layer in enumerate(self.layers):
            if layer.optical_only:
                if idx != 0:
                    raise LayerPropertyError(
                        f"Optical-only layer '{layer.id}' must be outermost (index 0), found at index {idx}."
                    )
                for prop in REQUIRED_OUTER_SURFACE_PROPERTIES:
                    val = getattr(layer, prop)
                    if val is None or (isinstance(val, float) and not math.isfinite(val)):
                        raise LayerPropertyError(
                            f"Cannot simulate optical-only layer '{layer.id}': required property '{prop}' is null/missing."
                        )
                    if not (0.0 <= float(val) <= 1.0):
                        raise LayerPropertyError(
                            f"Cannot simulate optical-only layer '{layer.id}': property '{prop}' must be in [0, 1], got {val}."
                        )
                continue

            if layer.thermal_resistance_m2K_W is not None:
                r_val = float(layer.thermal_resistance_m2K_W)
                if not math.isfinite(r_val) or r_val <= 0:
                    raise LayerPropertyError(
                        f"Cannot simulate layer '{layer.id}': property 'thermal_resistance_m2K_W' must be > 0, got {r_val}."
                    )
            else:
                solid_count += 1
                for prop in REQUIRED_THERMAL_PROPERTIES:
                    val = getattr(layer, prop)
                    if val is None or (isinstance(val, float) and not math.isfinite(val)):
                        raise LayerPropertyError(
                            f"Cannot simulate layer '{layer.id}': required property '{prop}' is null/missing."
                        )
                    if float(val) <= 0:
                        raise LayerPropertyError(
                            f"Cannot simulate layer '{layer.id}': property '{prop}' must be > 0, got {val}."
                        )

            if idx == 0 and require_outer_optical:
                for prop in REQUIRED_OUTER_SURFACE_PROPERTIES:
                    val = getattr(layer, prop)
                    if val is None or (isinstance(val, float) and not math.isfinite(val)):
                        raise LayerPropertyError(
                            f"Cannot simulate outer layer '{layer.id}': required property '{prop}' is null/missing."
                        )
                    if not (0.0 <= float(val) <= 1.0):
                        raise LayerPropertyError(
                            f"Cannot simulate outer layer '{layer.id}': property '{prop}' must be in [0, 1], got {val}."
                        )

        if solid_count < 1:
            raise LayerPropertyError(
                "RoofAssembly must contain at least one solid thermal layer (not solely optical_only/resistance)."
            )

        self.inner_boundary.validate(expected_hours=expected_hours)

    def effective_outer_optical(self) -> tuple[float, float]:
        """Return (solar_reflectance, thermal_emittance) for the outermost exposed surface."""
        outer = self.layers[0]
        if outer.solar_reflectance is None or outer.thermal_emittance is None:
            raise LayerPropertyError(
                f"Outer layer '{outer.id}' is missing solar_reflectance or thermal_emittance."
            )
        return float(outer.solar_reflectance), float(outer.thermal_emittance)

    def conduction_resistance_m2K_W(self) -> float:
        """Exact conductive resistance sum(L_i/k_i + R_i) across stack layers."""
        total = 0.0
        for layer in self.layers:
            if layer.optical_only:
                continue
            if layer.thermal_resistance_m2K_W is not None:
                r_val = float(layer.thermal_resistance_m2K_W)
                if r_val <= 0:
                    raise LayerPropertyError(
                        f"Layer '{layer.id}' thermal_resistance_m2K_W must be > 0, got {r_val}."
                    )
                total += r_val
                continue
            for prop in ("thickness_m", "conductivity_W_mK"):
                val = getattr(layer, prop)
                if val is None or float(val) <= 0:
                    raise LayerPropertyError(
                        f"Cannot compute resistance for layer '{layer.id}': property '{prop}' is null/invalid."
                    )
            total += float(layer.thickness_m) / float(layer.conductivity_W_mK)
        return total

    def analytic_u_value_W_m2K(self, h_out_W_m2K: float, h_in_W_m2K: float | None = None) -> float:
        """Exact steady-state overall heat transfer coefficient U [W/(m^2*K)]."""
        if h_out_W_m2K <= 0:
            raise ValueError(f"h_out_W_m2K must be > 0, got {h_out_W_m2K}")
        h_in = float(self.inner_boundary.h_in_W_m2K) if h_in_W_m2K is None else float(h_in_W_m2K)
        if h_in <= 0:
            raise ValueError(f"h_in_W_m2K must be > 0, got {h_in}")
        r_total = (1.0 / float(h_out_W_m2K)) + self.conduction_resistance_m2K_W() + (1.0 / h_in)
        return 1.0 / r_total


def load_layers(path: Path | None = None) -> dict[str, MaterialLayer]:
    """Load config/layers.yaml preserving every null field cleanly as None."""
    layers_path = path or DEFAULT_LAYERS_PATH
    with layers_path.open("r", encoding="utf-8") as f:
        payload = yaml.safe_load(f) or {}
    raw_layers = payload.get("layers") or []
    result: dict[str, MaterialLayer] = {}
    for entry in raw_layers:
        layer = MaterialLayer.from_dict(entry)
        result[layer.id] = layer
    return result


def build_assembly(
    layer_ids: Sequence[str],
    inner_boundary: InnerBoundaryCondition | None = None,
    *,
    layers_map: dict[str, MaterialLayer] | None = None,
    layers_path: Path | None = None,
    validate: bool = True,
) -> RoofAssembly:
    """Construct a RoofAssembly from layer ids (outside to inside) and optionally validate."""
    catalog = layers_map if layers_map is not None else load_layers(layers_path)
    chosen: list[MaterialLayer] = []
    for lid in layer_ids:
        if lid not in catalog:
            raise KeyError(f"Unknown layer id: {lid!r}")
        chosen.append(catalog[lid])
    assembly = RoofAssembly(
        layers=chosen,
        inner_boundary=inner_boundary or InnerBoundaryCondition(),
    )
    if validate:
        assembly.validate()
    return assembly
