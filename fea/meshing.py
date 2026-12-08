"""STL mesh generation and project mesh-file support."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Iterable, Sequence

import gmsh


@dataclass(frozen=True)
class Mesh:
    """A three-dimensional tetrahedral mesh with contiguous zero-based IDs."""

    nodes: tuple[tuple[float, float, float], ...]
    tetrahedra: tuple[tuple[int, int, int, int], ...]


class MeshGenerationError(RuntimeError):
    """Raised when Gmsh cannot create a valid tetrahedral volume mesh."""


def generate_mesh(stl_path: str | Path, mesh_size: float | None = None) -> Mesh:
    """Generate a tetrahedral mesh from an STL file.

    Args:
        stl_path: Path to a binary or ASCII STL file.
        mesh_size: Optional maximum Gmsh characteristic mesh element size.

    Returns:
        A Mesh whose node and tetrahedron IDs are contiguous from zero.

    Raises:
        MeshGenerationError: If the file cannot be read or no tetrahedra are produced.
    """
    source = Path(stl_path).expanduser()
    if not source.is_file():
        raise MeshGenerationError(f"STL file not found: {source}")

    try:
        gmsh.initialize(interruptible=False)
    except Exception as exc:
        raise MeshGenerationError(f"Could not initialize Gmsh: {exc}") from exc

    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.Algorithm3D", 1)
        if mesh_size is not None:
            if mesh_size <= 0:
                raise ValueError("mesh_size must be positive")
            gmsh.option.setNumber("Mesh.CharacteristicLengthMax", mesh_size)

        gmsh.model.add("stl_mesh")
        gmsh.merge(str(source.resolve()))

        surface_entities = gmsh.model.getEntities(2)
        if not surface_entities:
            raise MeshGenerationError(f"No surface geometry found in STL file: {source}")

        gmsh.model.mesh.classifySurfaces(math.pi / 3.0, True, True)
        gmsh.model.mesh.createGeometry()

        volumes = gmsh.model.getEntities(3)
        if not volumes:
            surface_tags = [tag for _, tag in gmsh.model.getEntities(2)]
            if not surface_tags:
                raise MeshGenerationError("Could not create a closed volume from the STL surface")
            surface_loop = gmsh.model.geo.addSurfaceLoop(surface_tags)
            gmsh.model.geo.addVolume([surface_loop])
            gmsh.model.geo.synchronize()

        gmsh.model.mesh.generate(3)

        node_tags, node_coordinates, _ = gmsh.model.mesh.getNodes()
        element_types, element_tags, element_node_tags = gmsh.model.mesh.getElements(3)

        if len(node_tags) == 0 or len(element_types) == 0:
            raise MeshGenerationError("Gmsh did not generate a volume mesh")

        tag_to_id = {int(tag): index for index, tag in enumerate(node_tags)}
        nodes = tuple(
            (float(node_coordinates[index]), float(node_coordinates[index + 1]), float(node_coordinates[index + 2]))
            for index in range(0, len(node_coordinates), 3)
        )

        tetrahedra: list[tuple[int, int, int, int]] = []
        for element_type, nodes_for_elements in zip(element_types, element_node_tags):
            if int(element_type) != 4:
                continue
            for index in range(0, len(nodes_for_elements), 4):
                tetrahedron = tuple(tag_to_id[int(tag)] for tag in nodes_for_elements[index:index + 4])
                if len(tetrahedron) == 4:
                    tetrahedra.append(tetrahedron)

        if not tetrahedra:
            raise MeshGenerationError("Gmsh did not generate any tetrahedral elements")

        return Mesh(nodes=nodes, tetrahedra=tuple(tetrahedra))
    except Exception as exc:
        if isinstance(exc, MeshGenerationError):
            raise
        raise MeshGenerationError(str(exc)) from exc
    finally:
        gmsh.finalize()


def _generate_mesh_in_process(
    stl_path: str,
    mesh_size: float,
    result_connection: Connection,
) -> None:
    try:
        try:
            result_connection.send((True, generate_mesh(stl_path, mesh_size)))
        except Exception as exc:
            result_connection.send((False, str(exc)))
    finally:
        result_connection.close()


def write_mesh_file(mesh: Mesh, output_path: str | Path) -> Path:
    """Write a mesh to the project JSON format and return the written path."""
    destination = Path(output_path).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)

    data = {
        "format_version": 1,
        "element_type": "tetrahedron",
        "coordinate_units": "source STL units",
        "nodes": [
            {"id": node_id, "x": x, "y": y, "z": z}
            for node_id, (x, y, z) in enumerate(mesh.nodes)
        ],
        "tetrahedra": [
            {"id": element_id, "nodes": list(node_ids)}
            for element_id, node_ids in enumerate(mesh.tetrahedra)
        ],
    }

    destination.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return destination


def load_mesh_file(mesh_path: str | Path) -> Mesh:
    """Load a project mesh JSON file and validate basic structural consistency."""
    path = Path(mesh_path).expanduser()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read mesh file {path}: {exc}") from exc

    if not isinstance(data, dict) or data.get("format_version") != 1:
        raise ValueError("Unsupported or malformed mesh file format")

    raw_nodes = data.get("nodes")
    raw_elements = data.get("tetrahedra")
    if not isinstance(raw_nodes, list) or not isinstance(raw_elements, list):
        raise ValueError("Mesh file must contain nodes and tetrahedra arrays")

    nodes: list[tuple[float, float, float]] = []
    for expected_id, record in enumerate(raw_nodes):
        if not isinstance(record, dict) or record.get("id") != expected_id:
            raise ValueError("Node IDs must be contiguous and start at zero")
        try:
            coordinate = (float(record["x"]), float(record["y"]), float(record["z"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Each node must contain numeric x, y, and z fields") from exc
        nodes.append(coordinate)

    tetrahedra: list[tuple[int, int, int, int]] = []
    for expected_id, record in enumerate(raw_elements):
        if not isinstance(record, dict) or record.get("id") != expected_id:
            raise ValueError("Tetrahedron IDs must be contiguous and start at zero")
        node_ids = record.get("nodes")
        if not isinstance(node_ids, list) or len(node_ids) != 4:
            raise ValueError("Each tetrahedron must contain exactly four node IDs")
        if any(type(node_id) is not int or node_id < 0 or node_id >= len(nodes) for node_id in node_ids):
            raise ValueError("Tetrahedron contains an invalid node ID")
        tetrahedra.append(tuple(node_ids))

    return Mesh(nodes=tuple(nodes), tetrahedra=tuple(tetrahedra))
