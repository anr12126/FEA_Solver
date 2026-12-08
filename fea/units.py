"""Unit conversions for user-facing force, pressure, and material inputs."""

from __future__ import annotations

import math
from numbers import Real


_FORCE_TO_NEWTONS = {
    "N": 1.0,
    "kN": 1_000.0,
    "lbf": 4.4482216152605,
}
_PRESSURE_TO_PASCALS = {
    "Pa": 1.0,
    "kPa": 1_000.0,
    "MPa": 1_000_000.0,
    "psi": 6_894.757293168,
}
_MODULUS_TO_PASCALS = {
    "Pa": 1.0,
    "MPa": 1_000_000.0,
    "GPa": 1_000_000_000.0,
    "psi": 6_894.757293168,
    "ksi": 6_894_757.293168,
}


def _convert_to_si(value: float, unit: str, scales: dict[str, float], kind: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{kind} value must be a finite number")
    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        raise ValueError(f"{kind} value must be a finite number")
    try:
        scale = scales[unit]
    except (KeyError, TypeError) as exc:
        available = ", ".join(scales)
        raise ValueError(f"{kind} unit must be one of: {available}") from exc
    return numeric_value * scale


def force_to_newtons(value: float, unit: str) -> float:
    """Convert a force magnitude from N, kN, or lbf to newtons."""

    return _convert_to_si(value, unit, _FORCE_TO_NEWTONS, "Force")


def pressure_to_pascals(value: float, unit: str) -> float:
    """Convert pressure from Pa, kPa, MPa, or psi to pascals."""

    return _convert_to_si(value, unit, _PRESSURE_TO_PASCALS, "Pressure")


def modulus_to_pascals(value: float, unit: str) -> float:
    """Convert Young's modulus from Pa, MPa, GPa, psi, or ksi to pascals."""

    return _convert_to_si(value, unit, _MODULUS_TO_PASCALS, "Young's modulus")
