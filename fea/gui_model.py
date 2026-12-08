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


@dataclass(frozen=True)
class PointForceInput:
    node_id: int
    components: tuple[float, float, float]
    unit: str


def custom_material(
    youngs_modulus: float,
    modulus_unit: str,
    poisson_ratio: float,
) -> LinearElasticMaterial:
    """Create an SI-valued custom material from desktop form values."""

    return LinearElasticMaterial(
        name="custom",
        youngs_modulus=modulus_to_pascals(youngs_modulus, modulus_unit),
        poisson_ratio=poisson_ratio,
    )


def build_boundary_conditions(
    mesh: Mesh,
    source_unit: str,
    fixed_region: SurfaceRegion,
    surface_pressures: Sequence[SurfacePressureInput],
    point_forces: Sequence[PointForceInput],
) -> BoundaryConditions:
    """Build solver boundary conditions from the current mesh selections."""

    meter_mesh = convert_mesh_to_meters(mesh, source_unit)
    if not fixed_region.node_ids:
        raise ValueError("A fixed surface must contain at least one mesh node")
    if any(node_id < 0 or node_id >= len(mesh.nodes) for node_id in fixed_region.node_ids):
        raise ValueError("Fixed surface contains an out-of-range mesh node ID")

    forces: list[PointLoad] = []
    for surface_pressure in surface_pressures:
        pressure_pa = pressure_to_pascals(
            surface_pressure.magnitude,
            surface_pressure.unit,
        )
        forces.extend(
            surface_pressure_loads(meter_mesh, surface_pressure.region, pressure_pa)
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

    fixed_support = DisplacementConstraint(
        node_ids=fixed_region.node_ids,
        components=(0.0, 0.0, 0.0),
    )
    return BoundaryConditions(
        forces=tuple(forces),
        displacements=(fixed_support,),
    )
