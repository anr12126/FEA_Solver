"""Translation from desktop GUI selections to solver input objects."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .boundary_conditions import (
    BoundaryConditions,
    DisplacementConstraint,
    PointLoad,
)
from .materials import LinearElasticMaterial
from .meshing import Mesh
from .runner import convert_mesh_to_meters
from .surface_selection import SurfaceRegion, surface_pressure_loads
from .units import force_to_newtons, modulus_to_pascals, pressure_to_pascals


@dataclass(frozen=True)
class SurfacePressureInput:
    region: SurfaceRegion
    magnitude: float
    unit: str
    direction_mode: str = "normal"


@dataclass(frozen=True)
class PointForceInput:
    node_id: int
    components: tuple[float, float, float]
    unit: str


@dataclass(frozen=True)
class FixedSupportInput:
    region: SurfaceRegion
    axes: tuple[bool, bool, bool] = (True, True, True)


def custom_material(
    youngs_modulus: float,
    modulus_unit: str,
    poisson_ratio: float,
    density: float | None = None,
) -> LinearElasticMaterial:
    """Create an SI-valued custom material from desktop form values."""

    return LinearElasticMaterial(
        name="custom",
        youngs_modulus=modulus_to_pascals(youngs_modulus, modulus_unit),
        poisson_ratio=poisson_ratio,
        density=density,
    )


def build_boundary_conditions(
    mesh: Mesh,
    source_unit: str,
    fixed_region: SurfaceRegion | None,
    surface_pressures: Sequence[SurfacePressureInput],
    point_forces: Sequence[PointForceInput],
    *,
    fixed_supports: Sequence[FixedSupportInput] = (),
) -> BoundaryConditions:
    """Build solver boundary conditions from the current mesh selections."""

    meter_mesh = convert_mesh_to_meters(mesh, source_unit)
    supports = (
        tuple(fixed_supports)
        if fixed_supports
        else ((FixedSupportInput(fixed_region),) if fixed_region is not None else ())
    )
    if not supports:
        raise ValueError("A fixed surface must contain at least one mesh node")

    node_axes: dict[int, list[bool]] = {}
    for support in supports:
        if not support.region.node_ids:
            raise ValueError("A fixed surface must contain at least one mesh node")
        if len(support.axes) != 3 or not any(support.axes):
            raise ValueError("A fixed support must constrain at least one axis")
        for node_id in support.region.node_ids:
            if node_id < 0 or node_id >= len(mesh.nodes):
                raise ValueError("Fixed surface contains an out-of-range mesh node ID")
            axes_mask = node_axes.setdefault(node_id, [False, False, False])
            for axis_index, fixed in enumerate(support.axes):
                if fixed:
                    axes_mask[axis_index] = True

    forces: list[PointLoad] = []
    for surface_pressure in surface_pressures:
        pressure_pa = pressure_to_pascals(
            surface_pressure.magnitude,
            surface_pressure.unit,
        )
        forces.extend(
            surface_pressure_loads(
                meter_mesh,
                surface_pressure.region,
                pressure_pa,
                direction=surface_pressure.direction_mode,
            )
        )

    for point_force in point_forces:
        if point_force.node_id < 0 or point_force.node_id >= len(mesh.nodes):
            raise ValueError("Point load references an out-of-range mesh node ID")
        if len(point_force.components) != 3:
            raise ValueError("Point force must include X, Y, and Z components")
        components = tuple(
            force_to_newtons(component, point_force.unit)
            for component in point_force.components
        )
        forces.append(
            PointLoad(
                node_ids=(point_force.node_id,),
                components=components,
            )
        )

    grouped_nodes: dict[tuple[bool, bool, bool], list[int]] = {}
    for node_id in sorted(node_axes):
        signature = (
            node_axes[node_id][0],
            node_axes[node_id][1],
            node_axes[node_id][2],
        )
        grouped_nodes.setdefault(signature, []).append(node_id)

    displacements = tuple(
        DisplacementConstraint(
            node_ids=tuple(node_ids),
            components=tuple(0.0 if fixed else None for fixed in signature),
        )
        for signature, node_ids in grouped_nodes.items()
    )
    return BoundaryConditions(
        forces=tuple(forces),
        displacements=displacements,
    )
