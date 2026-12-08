"""PyVista geometry and picking helpers for the desktop FEA viewer."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker
from vtkmodules.vtkRenderingUI import vtkGenericRenderWindowInteractor

from .gui_model import PointForceInput, SurfacePressureInput
from .meshing import Mesh
from .surface_selection import SurfaceRegion
from .units import force_to_newtons, pressure_to_pascals


def surface_polydata(
    mesh: Mesh,
    triangles: tuple[tuple[int, int, int], ...],
) -> pv.PolyData:
    """Create a PyVista surface from project mesh nodes and triangle indices."""

    face_array = np.asarray(triangles, dtype=np.int64)
    if face_array.ndim != 2 or face_array.shape[1] != 3 or not len(face_array):
        raise ValueError("triangles must be a non-empty array with shape (n_faces, 3)")
    if np.any(face_array < 0) or np.any(face_array >= len(mesh.nodes)):
        raise ValueError("triangles contain an out-of-range mesh node ID")
    cells = np.column_stack(
        (np.full(len(face_array), 3, dtype=np.int64), face_array)
    ).ravel()
    return pv.PolyData(np.asarray(mesh.nodes, dtype=np.float64), cells)


def deformed_mesh_grid(
    mesh: Mesh,
    displacements: np.ndarray,
    display_scale: float,
) -> pv.UnstructuredGrid:
    """Create a volume grid with scaled deformation and displacement magnitudes."""

    nodes = np.asarray(mesh.nodes, dtype=np.float64)
    elements = np.asarray(mesh.tetrahedra, dtype=np.int64)
    displacement_array = np.asarray(displacements, dtype=np.float64)
    if displacement_array.shape != nodes.shape or not np.all(
        np.isfinite(displacement_array)
    ):
        raise ValueError("displacements must be finite values with shape (n_nodes, 3)")
    if (
        isinstance(display_scale, bool)
        or not np.isfinite(display_scale)
        or display_scale <= 0
    ):
        raise ValueError("display_scale must be finite and positive")
    cells = np.column_stack(
        (np.full(len(elements), 4, dtype=np.int64), elements)
    ).ravel()
    cell_types = np.full(
        len(elements),
        int(pv.CellType.TETRA),
        dtype=np.uint8,
    )
    grid = pv.UnstructuredGrid(
        cells,
        cell_types,
        nodes + displacement_array * display_scale,
    )
    grid.point_data["displacement_magnitude_m"] = np.linalg.norm(
        displacement_array,
        axis=1,
    )
    return grid


def _point_force_arrow(
    start: np.ndarray,
    force_vector: np.ndarray,
    length: float,
) -> pv.PolyData:
    vector = np.asarray(force_vector, dtype=np.float64)
    if vector.shape != (3,) or not np.all(np.isfinite(vector)):
        raise ValueError("force_vector must be a finite three-dimensional vector")
    magnitude = float(np.linalg.norm(vector))
    if magnitude == 0:
        raise ValueError("force_vector must be nonzero")
    if not np.isfinite(length) or length <= 0:
        raise ValueError("arrow length must be finite and positive")
    return pv.Arrow(
        start=np.asarray(start, dtype=np.float64),
        direction=vector / magnitude,
        scale=length,
    )


def _pressure_arrow(
    start: np.ndarray,
    surface_normal: np.ndarray,
    pressure_pa: float,
    length: float,
) -> pv.PolyData:
    if not np.isfinite(pressure_pa) or pressure_pa == 0:
        raise ValueError("pressure must be finite and nonzero")
    direction = np.asarray(surface_normal, dtype=np.float64)
    if direction.shape != (3,) or not np.all(np.isfinite(direction)):
        raise ValueError("surface_normal must be a finite three-dimensional vector")
    normal_magnitude = float(np.linalg.norm(direction))
    if not np.isfinite(normal_magnitude) or normal_magnitude == 0:
        raise ValueError("surface_normal must have a finite, nonzero magnitude")
    direction = direction / normal_magnitude
    if pressure_pa < 0:
        direction = -direction
    return _point_force_arrow(start, direction, length)


def _surface_node_normal(
    node_id: int,
    node_positions: np.ndarray,
    surface_faces: tuple[tuple[int, int, int], ...],
) -> np.ndarray:
    positions = np.asarray(node_positions, dtype=np.float64)
    if (
        positions.ndim != 2
        or positions.shape[1] != 3
        or not np.all(np.isfinite(positions))
        or node_id < 0
        or node_id >= len(positions)
    ):
        raise ValueError("point-load node and mesh positions must be valid")
    faces = np.asarray(surface_faces, dtype=np.int64)
    if faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError("surface faces must have shape (n_faces, 3)")
    incident_faces = faces[np.any(faces == node_id, axis=1)]
    if len(incident_faces) == 0:
        raise ValueError("point-load node must lie on the boundary surface")
    triangles = positions[incident_faces]
    face_normals = np.cross(
        triangles[:, 1] - triangles[:, 0],
        triangles[:, 2] - triangles[:, 0],
    )
    face_magnitudes = np.linalg.norm(face_normals, axis=1)
    valid_faces = np.isfinite(face_magnitudes) & (face_magnitudes > 0)
    if not np.any(valid_faces):
        raise ValueError("point-load node has no valid boundary face normals")
    face_normals = face_normals[valid_faces]
    face_magnitudes = face_magnitudes[valid_faces]
    normal = np.sum(face_normals, axis=0)
    magnitude = float(np.linalg.norm(normal))
    if magnitude <= np.finfo(np.float64).eps * float(np.sum(face_magnitudes)):
        normal = face_normals[int(np.argmax(face_magnitudes))]
        magnitude = float(np.linalg.norm(normal))
    return normal / magnitude


def _surface_point_force_arrow(
    point: np.ndarray,
    force_vector: np.ndarray,
    surface_normal: np.ndarray,
    length: float,
    clearance: float,
) -> pv.PolyData:
    """Keep point-load arrows outside the local boundary half-space."""
    vector = np.asarray(force_vector, dtype=np.float64)
    magnitude = float(np.linalg.norm(vector))
    if vector.shape != (3,) or not np.all(np.isfinite(vector)) or magnitude == 0:
        raise ValueError("force_vector must be a finite nonzero 3D vector")
    normal = np.asarray(surface_normal, dtype=np.float64)
    normal_magnitude = float(np.linalg.norm(normal))
    if (
        normal.shape != (3,)
        or not np.all(np.isfinite(normal))
        or not np.isfinite(normal_magnitude)
        or normal_magnitude == 0
    ):
        raise ValueError("surface_normal must have a finite, nonzero magnitude")
    if not np.isfinite(clearance) or clearance <= 0:
        raise ValueError("surface clearance must be finite and positive")
    normal = normal / normal_magnitude
    direction = vector / magnitude
    surface_tip = np.asarray(point, dtype=np.float64) + normal * clearance
    start = (
        surface_tip - direction * length
        if np.dot(direction, normal) < 0
        else surface_tip
    )
    return _point_force_arrow(start, vector, length)


def nearest_mesh_node_id(mesh: Mesh, point: np.ndarray) -> int:
    """Return the mesh node matching a picked point on the visible surface."""

    picked_point = np.asarray(point, dtype=np.float64)
    if picked_point.shape != (3,) or not np.all(np.isfinite(picked_point)):
        raise ValueError("picked point must be a finite 3D coordinate")
    mesh_nodes = np.asarray(mesh.nodes, dtype=np.float64)
    distances = np.linalg.norm(mesh_nodes - picked_point, axis=1)
    node_id = int(np.argmin(distances))
    tolerance = max(
        float(np.linalg.norm(np.ptp(mesh_nodes, axis=0))) * 1e-8,
        np.finfo(np.float64).eps,
    )
    if distances[node_id] > tolerance:
        raise ValueError("picked point does not match a mesh node")
    return node_id


def nearest_surface_cell_id(surface: pv.PolyData, point: np.ndarray) -> int:
    """Map a picked surface coordinate to its closest boundary triangle."""

    picked_point = np.asarray(point, dtype=np.float64)
    if (
        picked_point.shape != (3,)
        or not np.all(np.isfinite(picked_point))
        or surface.n_cells == 0
    ):
        raise ValueError("picked point and boundary surface must be valid")
    return int(surface.find_closest_cell(picked_point))


class SurfaceHoverPicker:
    """Pick only the boundary surface and forward hovered cell IDs."""

    def __init__(self, plotter: QtInteractor) -> None:
        self._plotter = plotter
        self._picker: vtkCellPicker | None = None
        self._observer_id: int | None = None
        self._on_cell_hover: Callable[[int], None] | None = None

    def start(self, on_cell_hover: Callable[[int], None]) -> None:
        self.stop()
        surface_actor = self._plotter.actors.get("boundary-surface")
        if surface_actor is None:
            return
        picker = vtkCellPicker()
        picker.SetTolerance(0.005)
        picker.PickFromListOn()
        picker.AddPickList(surface_actor)
        self._picker = picker
        self._on_cell_hover = on_cell_hover
        self._observer_id = self._plotter.iren.add_observer(
            "MouseMoveEvent",
            self._on_mouse_move,
        )

    def stop(self) -> None:
        if self._observer_id is not None:
            self._plotter.iren.remove_observer(self._observer_id)
        self._observer_id = None
        self._picker = None
        self._on_cell_hover = None

    def _on_mouse_move(
        self,
        interactor: vtkGenericRenderWindowInteractor,
        _event: str,
    ) -> None:
        if self._picker is None or self._on_cell_hover is None:
            return
        x_position, y_position = interactor.GetEventPosition()
        self._picker.Pick(x_position, y_position, 0.0, self._plotter.renderer)
        self._on_cell_hover(self._picker.GetCellId())


@dataclass(frozen=True)
class SurfaceViewerState:
    mesh: Mesh
    surface: pv.PolyData
    surface_faces: tuple[tuple[int, int, int], ...]
    fixed_region: SurfaceRegion | None
    selected_pressure_region: SurfaceRegion | None
    hovered_fixed_region: SurfaceRegion | None
    point_forces: tuple[PointForceInput, ...]
    pressures: tuple[SurfacePressureInput, ...]
    point_force_preview: PointForceInput | None
    pressure_preview: SurfacePressureInput | None
    dark_mode: bool


class SurfaceViewer:
    """Render the mesh, load overlays, and fixed-surface hover feedback."""

    def __init__(self, plotter: QtInteractor) -> None:
        self._plotter = plotter
        self._hover_picker = SurfaceHoverPicker(plotter)

    def start_fixed_surface_hover(self, on_cell_hover: Callable[[int], None]) -> None:
        self._hover_picker.start(on_cell_hover)

    def stop_fixed_surface_hover(self) -> None:
        self._hover_picker.stop()

    def update_selection_state(self, state: SurfaceViewerState) -> None:
        selected_cells = np.zeros(len(state.surface_faces), dtype=np.uint8)
        for pressure in state.pressures:
            selected_cells[np.asarray(pressure.region.cell_ids)] = 2
        if state.fixed_region is not None:
            selected_cells[np.asarray(state.fixed_region.cell_ids)] = 1
        if state.selected_pressure_region is not None:
            selected_cells[
                np.asarray(state.selected_pressure_region.cell_ids)
            ] = 3
        if state.hovered_fixed_region is not None:
            selected_cells[
                np.asarray(state.hovered_fixed_region.cell_ids)
            ] = 4
        state.surface.cell_data["selection_state"] = selected_cells

    def render_surface(self, state: SurfaceViewerState) -> None:
        colors = (
            ["#354153", "#2f9a68", "#e7a44d", "#c65f3e", "#69b8ff"]
            if state.dark_mode
            else ["#cbd5e1", "#25a55f", "#e98b27", "#c2410c", "#1677c8"]
        )
        self.update_selection_state(state)
        self._plotter.add_mesh(
            state.surface,
            scalars="selection_state",
            cmap=colors,
            clim=(0, 4),
            show_edges=True,
            edge_color="#728197" if state.dark_mode else "#3d4852",
            line_width=1,
            show_scalar_bar=False,
            pickable=True,
            name="boundary-surface",
        )
        node_positions = np.asarray(state.mesh.nodes, dtype=np.float64)
        self._add_point_force_visuals(
            node_positions,
            state.surface_faces,
            state.point_forces,
            state.point_force_preview,
            state.dark_mode,
        )
        for load_index, pressure in enumerate(state.pressures):
            self._add_pressure_visuals(
                node_positions,
                pressure,
                f"pressure-arrow-{load_index}",
                state.dark_mode,
            )
        if state.pressure_preview is not None:
            self._add_pressure_visuals(
                node_positions,
                state.pressure_preview,
                "pressure-preview-arrow",
                state.dark_mode,
                preview=True,
            )

    def render_deformed_mesh(
        self,
        mesh: Mesh,
        displacements: np.ndarray,
        display_scale: float,
        state: SurfaceViewerState,
    ) -> None:
        grid = deformed_mesh_grid(mesh, displacements, display_scale)
        self._plotter.add_mesh(
            grid,
            scalars="displacement_magnitude_m",
            cmap="turbo",
            show_edges=True,
            edge_color="#728197" if state.dark_mode else "#3d4852",
            scalar_bar_args={"title": "Displacement (m)"},
            name="deformed-mesh",
        )
        self._plotter.add_text(
            f"Deformed mesh  |  Scale {display_scale:g}x",
            position="upper_left",
            font_size=13,
            color="#e6edf7" if state.dark_mode else "#25334a",
            font="arial",
            shadow=True,
            name="deformation-scale-label",
        )
        deformed_nodes = (
            np.asarray(mesh.nodes, dtype=np.float64)
            + displacements * display_scale
        )
        self._add_point_force_visuals(
            deformed_nodes,
            state.surface_faces,
            state.point_forces,
            state.point_force_preview,
            state.dark_mode,
        )
        for load_index, pressure in enumerate(state.pressures):
            self._add_pressure_visuals(
                deformed_nodes,
                pressure,
                f"pressure-arrow-{load_index}",
                state.dark_mode,
            )
        if state.pressure_preview is not None:
            self._add_pressure_visuals(
                deformed_nodes,
                state.pressure_preview,
                "pressure-preview-arrow",
                state.dark_mode,
                preview=True,
            )

    def _add_point_force_visuals(
        self,
        node_positions: np.ndarray,
        surface_faces: tuple[tuple[int, int, int], ...],
        point_forces: tuple[PointForceInput, ...],
        preview_force: PointForceInput | None,
        dark_mode: bool,
    ) -> None:
        node_positions = np.asarray(node_positions, dtype=np.float64)
        model_size = float(np.linalg.norm(np.ptp(node_positions, axis=0)))
        if point_forces:
            node_ids = [point_force.node_id for point_force in point_forces]
            points = node_positions[node_ids]
            force_vectors = np.asarray(
                [
                    [
                        force_to_newtons(component, point_force.unit)
                        for component in point_force.components
                    ]
                    for point_force in point_forces
                ],
                dtype=np.float64,
            )
            magnitudes = np.linalg.norm(force_vectors, axis=1)
            max_magnitude = float(np.max(magnitudes))
            self._plotter.add_points(
                points,
                color="#58a6ff" if dark_mode else "#1d4ed8",
                point_size=14,
                render_points_as_spheres=True,
                name="point-load-nodes",
            )
            if max_magnitude > 0 and model_size > 0:
                for index, (node_id, point, vector, magnitude) in enumerate(
                    zip(node_ids, points, force_vectors, magnitudes)
                ):
                    if magnitude == 0:
                        continue
                    arrow_length = model_size * 0.15 * (
                        0.25 + 0.75 * float(magnitude) / max_magnitude
                    )
                    surface_normal = _surface_node_normal(
                        node_id,
                        node_positions,
                        surface_faces,
                    )
                    self._plotter.add_mesh(
                        _surface_point_force_arrow(
                            point,
                            vector,
                            surface_normal,
                            arrow_length,
                            model_size * 0.005,
                        ),
                        color="#ff7777" if dark_mode else "#dc2626",
                        name=f"point-load-arrow-{index}",
                    )

        if preview_force is None:
            return

        committed_node_ids = {point_force.node_id for point_force in point_forces}
        preview_point = node_positions[preview_force.node_id]
        preview_vector = np.asarray(
            [
                force_to_newtons(component, preview_force.unit)
                for component in preview_force.components
            ],
            dtype=np.float64,
        )
        preview_magnitude = float(np.linalg.norm(preview_vector))
        if preview_magnitude > 0 or preview_force.node_id not in committed_node_ids:
            self._plotter.add_points(
                np.asarray([preview_point]),
                color="#facc15" if dark_mode else "#d97706",
                point_size=18,
                render_points_as_spheres=True,
                name="point-load-preview-node",
            )
        if preview_magnitude > 0 and model_size > 0:
            surface_normal = _surface_node_normal(
                preview_force.node_id,
                node_positions,
                surface_faces,
            )
            self._plotter.add_mesh(
                _surface_point_force_arrow(
                    preview_point,
                    preview_vector,
                    surface_normal,
                    model_size * 0.18,
                    model_size * 0.005,
                ),
                color="#facc15" if dark_mode else "#d97706",
                name="point-load-preview-arrow",
            )

    def _add_pressure_visuals(
        self,
        node_positions: np.ndarray,
        pressure: SurfacePressureInput,
        actor_prefix: str,
        dark_mode: bool,
        *,
        preview: bool = False,
    ) -> None:
        node_positions = np.asarray(node_positions, dtype=np.float64)
        triangles = np.asarray(pressure.region.triangles, dtype=np.int64)
        triangle_centers = node_positions[triangles].mean(axis=1)
        normal = np.asarray(pressure.region.normal, dtype=np.float64)
        normal_magnitude = float(np.linalg.norm(normal))
        if not np.isfinite(normal_magnitude) or normal_magnitude == 0:
            raise ValueError("pressure region normal must be finite and nonzero")
        normal = normal / normal_magnitude
        pressure_pa = pressure_to_pascals(pressure.magnitude, pressure.unit)
        model_size = float(np.linalg.norm(np.ptp(node_positions, axis=0)))
        arrow_length = model_size * 0.12
        arrow_count = min(len(triangle_centers), 12)
        selected_indices = np.linspace(
            0,
            len(triangle_centers) - 1,
            num=arrow_count,
            dtype=np.int64,
        )
        color = (
            ("#facc15" if dark_mode else "#d97706")
            if preview
            else ("#5eead4" if dark_mode else "#0f766e")
        )
        clearance = model_size * 0.005
        for arrow_index, triangle_index in enumerate(selected_indices):
            start_offset = (
                clearance if pressure_pa > 0 else arrow_length + clearance
            )
            start = triangle_centers[triangle_index] + normal * start_offset
            self._plotter.add_mesh(
                _pressure_arrow(start, normal, pressure_pa, arrow_length),
                color=color,
                name=f"{actor_prefix}-{arrow_index}",
            )
