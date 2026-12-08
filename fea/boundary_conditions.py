"""Force and displacement boundary-condition data structures and JSON loading."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any


AXES = ("x", "y", "z")


@dataclass(frozen=True)
class PointLoad:
    """A load applied to one or more mesh nodes."""

    node_ids: tuple[int, ...]
    components: tuple[float, float, float]

    def __post_init__(self) -> None:
        _validate_node_ids(self.node_ids)
        _validate_unique_node_ids(self.node_ids, "Force node IDs")
        _validate_vector(self.components, "Force components")


@dataclass(frozen=True)
class DisplacementConstraint:
    """A fixed displacement applied to one or more mesh nodes."""

    node_ids: tuple[int, ...]
    components: tuple[float | None, float | None, float | None]

    def __post_init__(self) -> None:
        _validate_node_ids(self.node_ids)
        for value in self.components:
            if value is not None:
                _validate_finite(value, "Displacement component")
        if all(value is None for value in self.components):
            raise ValueError("A displacement constraint must constrain at least one axis")


@dataclass(frozen=True)
class BoundaryConditions:
    """All force loads and displacement constraints for an analysis."""

    forces: tuple[PointLoad, ...] = ()
    displacements: tuple[DisplacementConstraint, ...] = ()


def load_boundary_conditions(path: str | Path) -> BoundaryConditions:
    """Load boundary conditions from a JSON file."""

    source = Path(path)
    try:
        with source.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in boundary-condition file {source}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Boundary-condition JSON must contain a top-level object")

    forces_data = data.get("forces", [])
    displacements_data = data.get("displacements", [])
    if not isinstance(forces_data, list):
        raise ValueError("'forces' must be a list")
    if not isinstance(displacements_data, list):
        raise ValueError("'displacements' must be a list")

    forces = tuple(
        PointLoad(
            node_ids=_parse_node_ids(entry, "force"),
            components=_parse_force_components(entry),
        )
        for entry in forces_data
    )
    displacements = tuple(
        DisplacementConstraint(
            node_ids=_parse_node_ids(entry, "displacement"),
            components=_parse_displacement_components(entry),
        )
        for entry in displacements_data
    )
    return BoundaryConditions(forces=forces, displacements=displacements)


def _validate_node_ids(node_ids: tuple[int, ...]) -> None:
    if not node_ids:
        raise ValueError("A boundary condition must include at least one node ID")
    if any(not isinstance(node_id, int) or isinstance(node_id, bool) or node_id < 0 for node_id in node_ids):
        raise ValueError("Node IDs must be non-negative integers")


def _validate_unique_node_ids(node_ids: tuple[int, ...], label: str) -> None:
    if len(node_ids) != len(set(node_ids)):
        raise ValueError(f"{label} must be unique within an entry")


def _validate_finite(value: float, label: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{label} must be numeric")
    if not math.isfinite(float(value)):
        raise ValueError(f"{label} must be finite")


def _validate_vector(values: tuple[float, float, float], label: str) -> None:
    for value in values:
        _validate_finite(value, label)


def _parse_node_ids(entry: Any, kind: str) -> tuple[int, ...]:
    if not isinstance(entry, dict):
        raise ValueError(f"Each {kind} entry must be an object")
    node_ids = entry.get("node_ids")
    if not isinstance(node_ids, list):
        raise ValueError(f"Each {kind} entry must include 'node_ids' as a list")
    if any(not isinstance(node_id, int) or isinstance(node_id, bool) or node_id < 0 for node_id in node_ids):
        raise ValueError(f"{kind.capitalize()} node IDs must be non-negative integers")
    if not node_ids:
        raise ValueError(f"A {kind} entry must include at least one node ID")
    if kind == "force":
        _validate_unique_node_ids(tuple(node_ids), "Force node IDs")
    return tuple(node_ids)


def _parse_components(entry: Any, kind: str) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise ValueError(f"Each {kind} entry must be an object")
    components = entry.get("components")
    if not isinstance(components, dict):
        raise ValueError(f"Each {kind} entry must include 'components' as an object")
    return components


def _parse_force_components(entry: Any) -> tuple[float, float, float]:
    components = _parse_components(entry, "force")
    unknown = set(components) - set(AXES)
    if unknown:
        raise ValueError(f"Unknown force component(s): {', '.join(sorted(unknown))}")
    values = []
    for axis in AXES:
        if axis not in components:
            raise ValueError(f"Force components must include '{axis}'")
        value = components[axis]
        _validate_finite(value, f"{axis.upper()} force")
        values.append(float(value))
    return values[0], values[1], values[2]


def _parse_displacement_components(
    entry: Any,
) -> tuple[float | None, float | None, float | None]:
    components = _parse_components(entry, "displacement")
    unknown = set(components) - set(AXES)
    if unknown:
        raise ValueError(f"Unknown displacement component(s): {', '.join(sorted(unknown))}")
    values = []
    for axis in AXES:
        value = components.get(axis)
        if value is not None:
            _validate_finite(value, f"{axis.upper()} displacement")
            values.append(float(value))
        else:
            values.append(None)
    if all(value is None for value in values):
        raise ValueError("A displacement constraint must constrain at least one axis")
    return values[0], values[1], values[2]
