"""Boundary-surface extraction and planar-region selection for tetrahedral meshes."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import math

import numpy as np

from .boundary_conditions import PointLoad
from .meshing import Mesh


@dataclass(frozen=True)
class SurfaceRegion:
    """A connected, approximately coplanar patch of the mesh boundary."""

    cell_ids: tuple[int, ...]
    triangles: tuple[tuple[int, int, int], ...]
    node_ids: tuple[int, ...]
    area: float
    normal: tuple[float, float, float]


def _validate_region_request(
    seed_cell_id: int,
    relative_tolerance: float,
    normal_tolerance: float,
) -> None:
    if isinstance(seed_cell_id, bool) or not isinstance(seed_cell_id, int):
        raise ValueError("seed_cell_id must be an integer")
    if (
        not np.isfinite(relative_tolerance)
        or relative_tolerance <= 0
        or not np.isfinite(normal_tolerance)
        or normal_tolerance <= 0
        or normal_tolerance >= 1
    ):
        raise ValueError("surface tolerances must be finite and positive")


def boundary_faces(mesh: Mesh) -> tuple[tuple[int, int, int], ...]:
    """Return outward-oriented triangles that occur on only one tetrahedron."""

    nodes = np.asarray(mesh.nodes, dtype=np.float64)
    tetrahedra = np.asarray(mesh.tetrahedra)
    if nodes.ndim != 2 or nodes.shape[1:] != (3,) or not np.all(np.isfinite(nodes)):
        raise ValueError("mesh nodes must be finite coordinates with shape (n_nodes, 3)")
    if (
        tetrahedra.ndim != 2
        or tetrahedra.shape[1:] != (4,)
        or not np.issubdtype(tetrahedra.dtype, np.integer)
        or np.issubdtype(tetrahedra.dtype, np.bool_)
    ):
        raise ValueError("mesh tetrahedra must have integer shape (n_elements, 4)")
    tetrahedra = tetrahedra.astype(np.int64, copy=False)
    if np.any(tetrahedra < 0) or np.any(tetrahedra >= len(nodes)):
        raise ValueError("mesh tetrahedra contain an out-of-range node ID")
    if any(np.unique(tetrahedron).size != 4 for tetrahedron in tetrahedra):
        raise ValueError("each tetrahedron must contain four distinct node IDs")

    faces: dict[tuple[int, int, int], tuple[tuple[int, int, int], int]] = {}
    for tetrahedron in tetrahedra:
        for opposite_index in range(4):
            opposite_node = int(tetrahedron[opposite_index])
            face = [
                int(node_id)
                for index, node_id in enumerate(tetrahedron)
                if index != opposite_index
            ]
            a, b, c = nodes[face]
            normal = np.cross(b - a, c - a)
            if np.linalg.norm(normal) == 0:
                raise ValueError("mesh contains a degenerate tetrahedron face")
            if np.dot(normal, nodes[opposite_node] - a) > 0:
                face[1], face[2] = face[2], face[1]

            key = tuple(sorted(face))
            oriented_face, count = faces.get(key, (tuple(face), 0))
            if count == 2:
                raise ValueError("mesh contains a non-manifold tetrahedron face")
            faces[key] = (oriented_face, count + 1)

    return tuple(
        faces[key][0]
        for key in sorted(faces)
        if faces[key][1] == 1
    )


class SurfaceRegionSelector:
    """Reuse boundary geometry and adjacency when selecting multiple patches."""

    def __init__(self, mesh: Mesh) -> None:
        self._faces = boundary_faces(mesh)
        self.faces = self._faces
        nodes = np.asarray(mesh.nodes, dtype=np.float64)
        faces_array = np.asarray(self._faces, dtype=np.int64).reshape((-1, 3))
        points = nodes[faces_array]
        raw_normals = np.cross(
            points[:, 1] - points[:, 0],
            points[:, 2] - points[:, 0],
        )
        self._areas = np.linalg.norm(raw_normals, axis=1) * 0.5
        if np.any(self._areas <= 0):
            raise ValueError("mesh boundary contains a degenerate triangle")
        self._normals = raw_normals / (2.0 * self._areas[:, None])
        self._scale = float(np.linalg.norm(np.ptp(nodes, axis=0)))
        self._neighbors: list[set[int]] = [set() for _ in self._faces]

        edge_cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        for cell_id, face in enumerate(self._faces):
            for start in range(3):
                edge = tuple(sorted((face[start], face[(start + 1) % 3])))
                edge_cells[edge].append(cell_id)
        for cell_ids in edge_cells.values():
            for cell_id in cell_ids:
                self._neighbors[cell_id].update(
                    other for other in cell_ids if other != cell_id
                )

        self._points = points

    def select_coplanar_region(
        self,
        seed_cell_id: int,
        *,
        relative_tolerance: float = 1e-8,
        normal_tolerance: float = 1e-6,
    ) -> SurfaceRegion:
        """Select the connected boundary patch coplanar with a picked triangle."""

        _validate_region_request(
            seed_cell_id,
            relative_tolerance,
            normal_tolerance,
        )
        if not 0 <= seed_cell_id < len(self._faces):
            raise ValueError("seed_cell_id is outside the boundary surface")
        if not np.isfinite(self._scale) or self._scale <= 0:
            raise ValueError("mesh must have nonzero spatial extent")

        seed_normal = self._normals[seed_cell_id]
        seed_origin = self._points[seed_cell_id, 0]
        distance_tolerance = self._scale * relative_tolerance

        def lies_on_seed_plane(cell_id: int) -> bool:
            return (
                float(np.dot(self._normals[cell_id], seed_normal))
                >= 1.0 - normal_tolerance
                and float(
                    np.max(
                        np.abs(
                            (self._points[cell_id] - seed_origin) @ seed_normal
                        )
                    )
                )
                <= distance_tolerance
            )

        selected: set[int] = {seed_cell_id}
        pending = deque([seed_cell_id])
        while pending:
            current = pending.popleft()
            for neighbor in self._neighbors[current]:
                if neighbor not in selected and lies_on_seed_plane(neighbor):
                    selected.add(neighbor)
                    pending.append(neighbor)

        cell_ids = tuple(sorted(selected))
        selected_faces = tuple(self._faces[cell_id] for cell_id in cell_ids)
        node_ids = tuple(
            sorted({node_id for face in selected_faces for node_id in face})
        )
        area = float(sum(self._areas[cell_id] for cell_id in cell_ids))
        return SurfaceRegion(
            cell_ids=cell_ids,
            triangles=selected_faces,
            node_ids=node_ids,
            area=area,
            normal=tuple(float(component) for component in seed_normal),
        )


def select_coplanar_region(
    mesh: Mesh,
    seed_cell_id: int,
    *,
    relative_tolerance: float = 1e-8,
    normal_tolerance: float = 1e-6,
) -> SurfaceRegion:
    """Select the connected boundary patch coplanar with a picked triangle."""

    _validate_region_request(
        seed_cell_id,
        relative_tolerance,
        normal_tolerance,
    )
    selector = SurfaceRegionSelector(mesh)
    return selector.select_coplanar_region(
        seed_cell_id,
        relative_tolerance=relative_tolerance,
        normal_tolerance=normal_tolerance,
    )


def surface_pressure_loads(
    mesh: Mesh,
    region: SurfaceRegion,
    pressure_pa: float,
) -> tuple[PointLoad, ...]:
    """Convert signed normal pressure into equivalent triangle nodal forces."""

    if (
        isinstance(pressure_pa, bool)
        or not isinstance(pressure_pa, (int, float, np.number))
        or not np.isfinite(pressure_pa)
    ):
        raise ValueError("pressure_pa must be a finite number")
    nodes = np.asarray(mesh.nodes, dtype=np.float64)
    normal = np.asarray(region.normal, dtype=np.float64)
    if normal.shape != (3,) or not np.all(np.isfinite(normal)):
        raise ValueError("surface region normal must be a finite 3D vector")
    normal_length = float(np.linalg.norm(normal))
    if normal_length == 0:
        raise ValueError("surface region normal must be nonzero")
    normal /= normal_length

    loads: list[PointLoad] = []
    for triangle in region.triangles:
        if (
            len(triangle) != 3
            or any(node_id < 0 or node_id >= len(nodes) for node_id in triangle)
        ):
            raise ValueError("surface region contains an invalid triangle")
        a, b, c = nodes[np.asarray(triangle, dtype=np.int64)]
        area = float(np.linalg.norm(np.cross(b - a, c - a)) * 0.5)
        if not math.isfinite(area) or area <= 0:
            raise ValueError("surface region contains a degenerate triangle")
        force = float(pressure_pa) * area * normal
        loads.append(
            PointLoad(
                node_ids=triangle,
                components=tuple(float(component) for component in force),
            )
        )
    return tuple(loads)
