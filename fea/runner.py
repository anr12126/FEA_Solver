"""STL-to-result orchestration for linear-elastic analyses."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from numbers import Real
from pathlib import Path
from typing import Any

import numpy as np

from .boundary_conditions import BoundaryConditions, load_boundary_conditions
from .materials import LinearElasticMaterial, get_material
from .meshing import Mesh, generate_mesh
from .solver import (
    SolverResult,
    TransientSolverResult,
    nodal_von_mises,
    solve_mesh,
    solve_mesh_transient,
)


_UNIT_TO_METERS = {
    "m": 1.0,
    "mm": 1e-3,
    "in": 0.0254,
}

_STRESS_COMPONENT_ORDER = ["xx", "yy", "zz", "xy", "yz", "zx"]
_ARRAY_UNITS = {
    "nodes_m": "m",
    "tetrahedra": "zero-based node IDs",
    "displacements": "m",
    "element_stresses": "Pa",
    "element_strains": "dimensionless",
    "nodal_stresses": "Pa",
    "reaction_forces": "N",
    "nodal_von_mises": "Pa",
}


@dataclass(frozen=True)
class AnalysisOutput:
    """Solver fields and archive metadata, optionally paired with a saved path."""

    output_path: Path | None
    mesh: Mesh
    result: SolverResult
    nodal_von_mises: np.ndarray
    archive_metadata: dict[str, Any]
    applied_forces: np.ndarray | None = None
    transient: TransientSolverResult | None = None


def source_unit_scale(source_unit: str) -> float:
    """Return the conversion from an accepted STL unit to meters."""

    if not isinstance(source_unit, str):
        raise ValueError("source_unit must be one of: m, mm, in")
    unit = source_unit.strip().lower()
    try:
        return _UNIT_TO_METERS[unit]
    except KeyError as exc:
        raise ValueError("source_unit must be one of: m, mm, in") from exc


def convert_mesh_to_meters(mesh: Mesh, source_unit: str) -> Mesh:
    """Return a mesh with coordinates converted from source units to meters."""

    scale = source_unit_scale(source_unit)
    return Mesh(
        nodes=tuple(
            tuple(float(coordinate) * scale for coordinate in node)
            for node in mesh.nodes
        ),
        tetrahedra=mesh.tetrahedra,
    )


def _validate_mesh_size(mesh_size: float | None) -> float | None:
    if mesh_size is None:
        return None
    if isinstance(mesh_size, bool) or not isinstance(mesh_size, Real):
        raise ValueError("mesh_size must be a finite positive number in source units")
    value = float(mesh_size)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("mesh_size must be a finite positive number in source units")
    return value


def _metadata(
    source_unit: str,
    scale: float,
    mesh_size: float | None,
    material: LinearElasticMaterial,
) -> dict[str, Any]:
    return {
        "format_version": 1,
        "source_unit": source_unit,
        "source_to_meters_scale": scale,
        "mesh_size": mesh_size,
        "mesh_size_unit": source_unit,
        "material": {
            "name": material.name,
            "youngs_modulus_pa": material.youngs_modulus,
            "poisson_ratio": material.poisson_ratio,
            "density_kg_per_m3": material.density,
        },
        "array_units": _ARRAY_UNITS,
        "stress_component_order": _STRESS_COMPONENT_ORDER,
    }


def _write_result_archive(
    output_path: Path,
    mesh: Mesh,
    result: SolverResult,
    nodal_von_mises_stress: np.ndarray,
    metadata: dict[str, Any],
    transient: TransientSolverResult | None = None,
) -> Path:
    if output_path.suffix.lower() != ".npz":
        raise ValueError("output_path must have a .npz extension")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as archive_file:
        arrays: dict[str, np.ndarray] = {
            "nodes_m": np.asarray(mesh.nodes, dtype=np.float64),
            "tetrahedra": np.asarray(mesh.tetrahedra, dtype=np.int64),
            "displacements": result.displacements,
            "element_stresses": result.element_stresses,
            "element_strains": result.element_strains,
            "nodal_stresses": result.nodal_stresses,
            "reaction_forces": result.reaction_forces,
            "nodal_von_mises": nodal_von_mises_stress,
            "metadata_json": np.asarray(json.dumps(metadata, sort_keys=True), dtype=np.str_),
        }
        if transient is not None:
            arrays.update(
                {
                    "transient_times_s": transient.times,
                    "transient_displacements_m": transient.displacement_history,
                    "transient_relative_static_error": np.asarray(
                        transient.relative_static_error,
                        dtype=np.float64,
                    ),
                }
            )
        np.savez_compressed(
            archive_file,
            **arrays,
        )
    return output_path


def _validate_result_path(output_path: str | Path) -> Path:
    destination = Path(output_path).expanduser()
    if destination.suffix.lower() != ".npz":
        raise ValueError("output_path must have a .npz extension")
    return destination


def _assemble_applied_forces(
    n_nodes: int,
    boundary_conditions: BoundaryConditions,
) -> np.ndarray:
    forces = np.zeros((n_nodes, 3), dtype=np.float64)
    for load in boundary_conditions.forces:
        unique_nodes = tuple(dict.fromkeys(load.node_ids))
        share = np.asarray(load.components, dtype=np.float64) / len(unique_nodes)
        forces[list(unique_nodes)] += share
    return forces


def nodal_shear_and_bending_moment(
    nodes_m: np.ndarray,
    applied_forces: np.ndarray,
    reaction_forces: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute cross-sectional shear force (N) and bending moment (N*m) along the primary axis."""

    nodes = np.asarray(nodes_m, dtype=np.float64)
    applied = np.asarray(applied_forces, dtype=np.float64)
    reactions = np.asarray(reaction_forces, dtype=np.float64)
    if (
        nodes.ndim != 2
        or nodes.shape[1] != 3
        or applied.shape != nodes.shape
        or reactions.shape != nodes.shape
        or not (
            np.all(np.isfinite(nodes))
            and np.all(np.isfinite(applied))
            and np.all(np.isfinite(reactions))
        )
    ):
        raise ValueError(
            "nodes_m, applied_forces, and reaction_forces must be finite arrays of shape (n_nodes, 3)"
        )

    n_nodes = len(nodes)
    if n_nodes < 2:
        return np.zeros(n_nodes, dtype=np.float64), np.zeros(n_nodes, dtype=np.float64)

    net_forces = applied + reactions
    centroid = nodes.mean(axis=0)
    centered = nodes - centroid
    _, singular_values, vh = np.linalg.svd(centered, full_matrices=False)
    if singular_values[0] <= np.finfo(np.float64).eps:
        return np.zeros(n_nodes, dtype=np.float64), np.zeros(n_nodes, dtype=np.float64)

    axis = vh[0]
    major = int(np.argmax(np.abs(axis)))
    if abs(axis[major]) >= 0.995:
        axis = np.zeros(3, dtype=np.float64)
        axis[major] = 1.0
    elif axis[major] < 0:
        axis = -axis

    s = nodes @ axis
    s_min, s_max = float(s.min()), float(s.max())
    span = s_max - s_min
    if span <= np.finfo(np.float64).eps:
        return np.zeros(n_nodes, dtype=np.float64), np.zeros(n_nodes, dtype=np.float64)

    station_keys = np.round((s - s_min) / span, 6)
    unique_keys, inverse = np.unique(station_keys, return_inverse=True)
    n_stations = len(unique_keys)
    if n_stations <= 1:
        return np.zeros(n_nodes, dtype=np.float64), np.zeros(n_nodes, dtype=np.float64)

    asc_order = np.argsort(unique_keys)
    station_counts = np.bincount(inverse, minlength=n_stations)
    station_s = np.bincount(inverse, weights=s, minlength=n_stations) / station_counts

    c_perp = centroid - np.dot(centroid, axis) * axis
    nodal_moments_about_axis = np.cross(nodes - c_perp, net_forces)
    station_f = np.zeros((n_stations, 3), dtype=np.float64)
    station_rf = np.zeros((n_stations, 3), dtype=np.float64)
    np.add.at(station_f, inverse, net_forces)
    np.add.at(station_rf, inverse, nodal_moments_about_axis)

    cum_f = np.zeros((n_stations, 3), dtype=np.float64)
    cum_rf = np.zeros((n_stations, 3), dtype=np.float64)
    running_f = np.zeros(3, dtype=np.float64)
    running_rf = np.zeros(3, dtype=np.float64)
    for idx in asc_order[::-1]:
        cum_f[idx] = running_f
        cum_rf[idx] = running_rf
        running_f = running_f + station_f[idx]
        running_rf = running_rf + station_rf[idx]

    last_idx = asc_order[-1]
    cum_f[last_idx] = -np.sum(station_f[asc_order[:-1]], axis=0)
    cum_rf[last_idx] = -np.sum(station_rf[asc_order[:-1]], axis=0)

    m_vec = cum_rf - np.cross(station_s[:, None] * axis[None, :], cum_f)
    v_trans = cum_f - (cum_f @ axis)[:, None] * axis[None, :]
    m_trans = m_vec - (m_vec @ axis)[:, None] * axis[None, :]
    shear_n = np.linalg.norm(v_trans, axis=1)[inverse]
    moment_nm = np.linalg.norm(m_trans, axis=1)[inverse]
    return shear_n, moment_nm


def analyze_mesh(
    mesh: Mesh,
    source_unit: str,
    material: LinearElasticMaterial,
    boundary_conditions: BoundaryConditions,
    mesh_size: float | None = None,
) -> AnalysisOutput:
    """Solve an existing mesh and retain results in memory without saving."""

    scale = source_unit_scale(source_unit)
    unit = source_unit.strip().lower()
    validated_mesh_size = _validate_mesh_size(mesh_size)
    meter_mesh = convert_mesh_to_meters(mesh, unit)
    result = solve_mesh(meter_mesh, material, boundary_conditions)
    von_mises = nodal_von_mises(result.nodal_stresses)
    applied_forces = _assemble_applied_forces(len(meter_mesh.nodes), boundary_conditions)
    metadata = _metadata(unit, scale, validated_mesh_size, material)
    return AnalysisOutput(
        output_path=None,
        mesh=meter_mesh,
        result=result,
        nodal_von_mises=von_mises,
        archive_metadata=metadata,
        applied_forces=applied_forces,
    )


def analyze_transient_mesh(
    mesh: Mesh,
    source_unit: str,
    material: LinearElasticMaterial,
    boundary_conditions: BoundaryConditions,
    mesh_size: float | None = None,
) -> AnalysisOutput:
    """Solve a step-load transient analysis and retain its full history in memory."""

    scale = source_unit_scale(source_unit)
    unit = source_unit.strip().lower()
    validated_mesh_size = _validate_mesh_size(mesh_size)
    meter_mesh = convert_mesh_to_meters(mesh, unit)
    transient = solve_mesh_transient(meter_mesh, material, boundary_conditions)
    result = transient.static_result
    von_mises = nodal_von_mises(result.nodal_stresses)
    applied_forces = _assemble_applied_forces(len(meter_mesh.nodes), boundary_conditions)
    metadata = _metadata(unit, scale, validated_mesh_size, material)
    metadata["analysis_method"] = "linear_transient_step"
    metadata["transient"] = {
        "mass_model": "lumped",
        "integration_method": "Newmark average acceleration",
        "damping_model": "stiffness-proportional",
        "damping_ratio": transient.damping_ratio,
        "time_step_s": transient.time_step_s,
        "duration_s": float(transient.times[-1]),
        "first_natural_frequency_hz": transient.first_natural_frequency_hz,
        "relative_static_error": transient.relative_static_error,
    }
    return AnalysisOutput(
        output_path=None,
        mesh=meter_mesh,
        result=result,
        nodal_von_mises=von_mises,
        archive_metadata=metadata,
        applied_forces=applied_forces,
        transient=transient,
    )


def save_analysis_output(
    analysis: AnalysisOutput,
    output_path: str | Path,
) -> Path:
    """Write an in-memory analysis to the shared NumPy result archive format."""

    destination = _validate_result_path(output_path)
    return _write_result_archive(
        destination,
        analysis.mesh,
        analysis.result,
        analysis.nodal_von_mises,
        analysis.archive_metadata,
        analysis.transient,
    )


def run_mesh_analysis(
    mesh: Mesh,
    source_unit: str,
    material: LinearElasticMaterial,
    boundary_conditions: BoundaryConditions,
    output_path: str | Path,
    mesh_size: float | None = None,
) -> AnalysisOutput:
    """Solve an existing mesh and save results without remeshing its source STL."""

    destination = _validate_result_path(output_path)
    analysis = analyze_mesh(
        mesh,
        source_unit,
        material,
        boundary_conditions,
        mesh_size,
    )
    written_path = save_analysis_output(analysis, destination)
    return replace(analysis, output_path=written_path)


def run_analysis(
    stl_path: str | Path,
    source_unit: str,
    material_name: str,
    boundary_conditions_path: str | Path,
    output_path: str | Path,
    mesh_size: float | None = None,
) -> Path:
    """Mesh an STL, solve it, and save the agreed self-contained result archive."""

    source_unit_scale(source_unit)
    unit = source_unit.strip().lower()
    validated_mesh_size = _validate_mesh_size(mesh_size)
    source = Path(stl_path).expanduser()
    boundary_source = Path(boundary_conditions_path).expanduser()
    destination = Path(output_path).expanduser()
    if destination.suffix.lower() != ".npz":
        raise ValueError("output_path must have a .npz extension")

    material = get_material(material_name)
    boundary_conditions = load_boundary_conditions(boundary_source)
    source_mesh = generate_mesh(source, validated_mesh_size)
    result = run_mesh_analysis(
        source_mesh,
        unit,
        material,
        boundary_conditions,
        destination,
        validated_mesh_size,
    )
    if result.output_path is None:
        raise RuntimeError("run_mesh_analysis completed without saving an archive")
    return result.output_path
