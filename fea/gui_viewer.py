"""PyVista geometry and picking helpers for the desktop FEA viewer."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pyvista as pv
from PySide6 import QtCore
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker
from vtkmodules.vtkRenderingUI import vtkGenericRenderWindowInteractor

from .gui_model import PointForceInput, SurfacePressureInput
from .meshing import Mesh
from .surface_selection import SurfaceRegion, resolve_pressure_direction
from .units import force_to_newtons, pressure_to_pascals


def load_stl_polydata(stl_path: str | Path) -> pv.PolyData:
    """Load an STL file as a validated PyVista surface mesh."""

    source = Path(stl_path).expanduser()
    if not source.is_file():
        raise ValueError(f"STL file not found: {source}")
    try:
        surface = pv.read(str(source))
    except Exception as exc:
        raise ValueError(f"Could not read STL file {source}: {exc}") from exc
    if (
        not isinstance(surface, pv.PolyData)
        or surface.n_points == 0
        or surface.n_cells == 0
    ):
        raise ValueError(f"STL file contains no surface triangles: {source}")
    return surface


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


_DISPLAY_FIELDS = {
    "displacement": ("displacement_magnitude_m", "Displacement (m)"),
    "stress": ("von_mises_stress_mpa", "Von Mises stress (MPa)"),
    "shear_force": ("shear_force_n", "Shear force (N)"),
    "bending_moment": ("bending_moment_nm", "Bending moment (N*m)"),
}


def _validate_nodal_scalar_field(
    values: np.ndarray,
    n_nodes: int,
    label: str,
) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.shape != (n_nodes,) or not np.all(np.isfinite(array)):
        raise ValueError(f"{label} must be finite values with shape (n_nodes,)")
    return array


def deformed_mesh_grid(
    mesh: Mesh,
    displacements: np.ndarray,
    display_scale: float,
    nodal_von_mises: np.ndarray | None = None,
    *,
    nodal_shear_force: np.ndarray | None = None,
    nodal_bending_moment: np.ndarray | None = None,
) -> pv.UnstructuredGrid:
    """Create a volume grid with scaled deformation and optional scalar result fields."""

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
    if nodal_von_mises is not None:
        grid.point_data["von_mises_stress_mpa"] = (
            _validate_nodal_scalar_field(
                nodal_von_mises,
                len(nodes),
                "nodal_von_mises",
            )
            / 1_000_000.0
        )
    if nodal_shear_force is not None:
        grid.point_data["shear_force_n"] = _validate_nodal_scalar_field(
            nodal_shear_force,
            len(nodes),
            "nodal_shear_force",
        )
    if nodal_bending_moment is not None:
        grid.point_data["bending_moment_nm"] = _validate_nodal_scalar_field(
            nodal_bending_moment,
            len(nodes),
            "nodal_bending_moment",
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


def _fixture_symbol(
    point: np.ndarray,
    surface_normal: np.ndarray,
    length: float,
    clearance: float,
) -> pv.PolyData:
    """Build a SolidWorks-style anchor cone and base pad outside a fixed surface."""

    normal = np.asarray(surface_normal, dtype=np.float64)
    normal_magnitude = float(np.linalg.norm(normal))
    if (
        normal.shape != (3,)
        or not np.all(np.isfinite(normal))
        or not np.isfinite(normal_magnitude)
        or normal_magnitude == 0
    ):
        raise ValueError("surface_normal must have a finite, nonzero magnitude")
    if not np.isfinite(length) or length <= 0:
        raise ValueError("fixture symbol length must be finite and positive")
    if not np.isfinite(clearance) or clearance <= 0:
        raise ValueError("fixture clearance must be finite and positive")

    normal = normal / normal_magnitude
    tip = np.asarray(point, dtype=np.float64) + normal * clearance
    cone_height = length * 0.72
    pad_height = length * 0.22
    cone = pv.Cone(
        center=tip + normal * (cone_height * 0.5),
        direction=-normal,
        height=cone_height,
        radius=length * 0.36,
        resolution=12,
    )
    pad = pv.Cylinder(
        center=tip + normal * (cone_height + pad_height * 0.5),
        direction=normal,
        radius=length * 0.44,
        height=pad_height,
        resolution=12,
    )
    return cone.merge(pad)


def reset_camera_y_up(plotter: QtInteractor) -> None:
    """Reset the camera to a Y-up isometric view framing the visible geometry."""

    bounds = plotter.renderer.ComputeVisiblePropBounds()
    if all(np.isfinite(bounds)) and bounds[0] <= bounds[1]:
        center = np.array(
            [
                0.5 * (bounds[0] + bounds[1]),
                0.5 * (bounds[2] + bounds[3]),
                0.5 * (bounds[4] + bounds[5]),
            ],
            dtype=np.float64,
        )
        diagonal = float(
            np.linalg.norm(
                [
                    bounds[1] - bounds[0],
                    bounds[3] - bounds[2],
                    bounds[5] - bounds[4],
                ]
            )
        )
        offset = max(diagonal, 1.0)
        plotter.camera.focal_point = tuple(center)
        plotter.camera.position = tuple(center + np.array([offset, offset, offset]))
    plotter.camera.up = (0.0, 1.0, 0.0)
    plotter.reset_camera()


def _region_triangle_normals(
    node_positions: np.ndarray,
    triangles: np.ndarray,
    fallback_normal: np.ndarray,
) -> np.ndarray:
    corners = node_positions[triangles]
    cross = np.cross(
        corners[:, 1] - corners[:, 0],
        corners[:, 2] - corners[:, 0],
    )
    lengths = np.linalg.norm(cross, axis=1)
    normals = np.empty_like(cross)
    valid = lengths > 0.0
    normals[valid] = cross[valid] / lengths[valid, None]
    normals[~valid] = fallback_normal
    flip_mask = (normals @ fallback_normal) < 0.0
    normals[flip_mask] = -normals[flip_mask]
    return normals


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
    """Pick boundary cells or points and forward their IDs while hovering."""

    def __init__(self, plotter: QtInteractor) -> None:
        self._plotter = plotter
        self._picker: vtkCellPicker | None = None
        self._observer_id: int | None = None
        self._on_hover: Callable[[int], None] | None = None
        self._pick_points = False
        self._last_qt_position: QtCore.QPoint | None = None

    @property
    def last_qt_position(self) -> QtCore.QPoint | None:
        return self._last_qt_position

    def clear_cursor_position(self) -> None:
        self._last_qt_position = None

    def start_surface_hover(self, on_cell_hover: Callable[[int], None]) -> None:
        self._start(vtkCellPicker(), on_cell_hover, pick_points=False)

    def start_point_hover(
        self,
        on_point_hover: Callable[[int], None],
        *,
        actor_name: str = "boundary-surface",
    ) -> None:
        self._start(
            vtkCellPicker(),
            on_point_hover,
            pick_points=True,
            actor_name=actor_name,
        )

    def _start(
        self,
        picker: vtkCellPicker,
        on_hover: Callable[[int], None],
        *,
        pick_points: bool,
        actor_name: str = "boundary-surface",
    ) -> None:
        self.stop()
        surface_actor = self._plotter.actors.get(actor_name)
        if surface_actor is None:
            return
        picker.SetTolerance(0.005)
        picker.PickFromListOn()
        picker.AddPickList(surface_actor)
        self._picker = picker
        self._on_hover = on_hover
        self._pick_points = pick_points
        self._observer_id = self._plotter.iren.add_observer(
            "MouseMoveEvent",
            self._on_mouse_move,
        )

    def stop(self) -> None:
        if self._observer_id is not None:
            self._plotter.iren.remove_observer(self._observer_id)
        self._observer_id = None
        self._picker = None
        self._on_hover = None
        self._pick_points = False
        self._last_qt_position = None

    def _vtk_to_qt_pos(self, vtk_x: float, vtk_y: float) -> QtCore.QPoint | None:
        interactor = getattr(self._plotter, "interactor", None)
        render_window = getattr(self._plotter, "render_window", None)
        if interactor is None or render_window is None:
            return None
        try:
            widget_w = int(interactor.width())
            widget_h = int(interactor.height())
            rw_size = render_window.GetSize()
            rw_h = int(rw_size[1])
            dpr = (
                float(interactor.devicePixelRatioF())
                if hasattr(interactor, "devicePixelRatioF")
                else 1.0
            )
        except (TypeError, ValueError, AttributeError):
            return None
        if widget_w <= 0 or widget_h <= 0:
            return None
        if rw_h > 0 and abs(rw_h - widget_h * dpr) <= 4 and dpr > 0:
            qt_x = round(vtk_x / dpr)
            qt_y = round((rw_h - 1.0 - vtk_y) / dpr)
        else:
            qt_x = round(vtk_x)
            qt_y = round(widget_h - 1.0 - vtk_y)
        return QtCore.QPoint(
            max(0, min(qt_x, widget_w)),
            max(0, min(qt_y, widget_h)),
        )

    def _on_mouse_move(
        self,
        interactor: vtkGenericRenderWindowInteractor,
        _event: str,
    ) -> None:
        if self._picker is None or self._on_hover is None:
            return
        x_position, y_position = interactor.GetEventPosition()
        self._last_qt_position = self._vtk_to_qt_pos(x_position, y_position)
        self._picker.Pick(x_position, y_position, 0.0, self._plotter.renderer)
        cell_id = self._picker.GetCellId()
        if cell_id < 0:
            picked_id = -1
        elif self._pick_points:
            picked_id = self._picker.GetPointId()
        else:
            picked_id = cell_id
        self._on_hover(picked_id)


@dataclass(frozen=True)
class SurfaceViewerState:
    mesh: Mesh
    surface: pv.PolyData
    surface_faces: tuple[tuple[int, int, int], ...]
    fixed_region: SurfaceRegion | None
    selected_pressure_region: SurfaceRegion | None
    hovered_surface_region: SurfaceRegion | None
    hovered_point_node: int | None
    point_forces: tuple[PointForceInput, ...]
    pressures: tuple[SurfacePressureInput, ...]
    point_force_preview: PointForceInput | None
    pressure_preview: SurfacePressureInput | None
    dark_mode: bool
    fixed_regions: tuple[SurfaceRegion, ...] = ()


class SurfaceViewer:
    """Render the mesh, load overlays, and selection hover feedback."""

    def __init__(self, plotter: QtInteractor) -> None:
        self._plotter = plotter
        self._hover_picker = SurfaceHoverPicker(plotter)

    def start_surface_hover(self, on_cell_hover: Callable[[int], None]) -> None:
        self._hover_picker.start_surface_hover(on_cell_hover)

    def start_point_hover(
        self,
        on_point_hover: Callable[[int], None],
        *,
        actor_name: str = "boundary-surface",
    ) -> None:
        self._hover_picker.start_point_hover(
            on_point_hover,
            actor_name=actor_name,
        )

    def stop_hover(self) -> None:
        self._hover_picker.stop()

    def _all_fixed_regions(
        self,
        state: SurfaceViewerState,
    ) -> tuple[SurfaceRegion, ...]:
        if state.fixed_regions:
            return state.fixed_regions
        if state.fixed_region is not None:
            return (state.fixed_region,)
        return ()

    def update_selection_state(self, state: SurfaceViewerState) -> None:
        selected_cells = np.zeros(len(state.surface_faces), dtype=np.uint8)
        for pressure in state.pressures:
            selected_cells[np.asarray(pressure.region.cell_ids)] = 2
        for fixed_region in self._all_fixed_regions(state):
            selected_cells[np.asarray(fixed_region.cell_ids)] = 1
        if state.selected_pressure_region is not None:
            selected_cells[
                np.asarray(state.selected_pressure_region.cell_ids)
            ] = 3
        if state.hovered_surface_region is not None:
            selected_cells[
                np.asarray(state.hovered_surface_region.cell_ids)
            ] = 4
        state.surface.cell_data["selection_state"] = selected_cells

    def render_stl(
        self,
        stl_surface: pv.PolyData,
        *,
        dark_mode: bool,
    ) -> None:
        """Render the initial STL geometry before tetrahedral meshing."""

        self._plotter.add_mesh(
            stl_surface,
            color="#475569" if dark_mode else "#cbd5e1",
            show_edges=True,
            edge_color="#94a3b8" if dark_mode else "#475569",
            line_width=1,
            pickable=False,
            name="stl-preview",
        )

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
        for region_index, fixed_region in enumerate(self._all_fixed_regions(state)):
            self._add_fixed_support_visuals(
                node_positions,
                fixed_region,
                state.dark_mode,
                prefix=(
                    "fixture-symbol"
                    if region_index == 0
                    else f"fixture-{region_index}-symbol"
                ),
            )
        self._add_point_force_visuals(
            node_positions,
            state.surface_faces,
            state.point_forces,
            state.point_force_preview,
            state.dark_mode,
        )
        self.update_hovered_point_node(
            node_positions,
            state.hovered_point_node,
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

    @property
    def hover_cursor_position(self) -> QtCore.QPoint | None:
        return self._hover_picker.last_qt_position

    def clear_hover_cursor(self) -> None:
        self._hover_picker.clear_cursor_position()

    def render_deformed_mesh(
        self,
        mesh: Mesh,
        displacements: np.ndarray,
        display_scale: float,
        state: SurfaceViewerState,
        *,
        nodal_von_mises: np.ndarray | None = None,
        nodal_shear_force: np.ndarray | None = None,
        nodal_bending_moment: np.ndarray | None = None,
        display_field: str = "displacement",
        display_range: tuple[float, float] | None = None,
    ) -> pv.UnstructuredGrid:
        if display_field == "none":
            grid = deformed_mesh_grid(
                mesh,
                np.zeros_like(np.asarray(displacements, dtype=np.float64)),
                1.0,
                nodal_von_mises=nodal_von_mises,
                nodal_shear_force=nodal_shear_force,
                nodal_bending_moment=nodal_bending_moment,
            )
            undeformed_state = replace(
                state,
                mesh=mesh,
                surface=surface_polydata(mesh, state.surface_faces),
            )
            self.render_surface(undeformed_state)
            return grid
        if display_field not in _DISPLAY_FIELDS:
            valid = ", ".join(repr(key) for key in (*_DISPLAY_FIELDS, "none"))
            raise ValueError(f"display_field must be one of: {valid}")
        if display_field == "stress" and nodal_von_mises is None:
            raise ValueError("nodal_von_mises is required when display_field is 'stress'")
        if display_field == "shear_force" and nodal_shear_force is None:
            raise ValueError(
                "nodal_shear_force is required when display_field is 'shear_force'"
            )
        if display_field == "bending_moment" and nodal_bending_moment is None:
            raise ValueError(
                "nodal_bending_moment is required when display_field is 'bending_moment'"
            )
        grid = deformed_mesh_grid(
            mesh,
            displacements,
            display_scale,
            nodal_von_mises=nodal_von_mises,
            nodal_shear_force=nodal_shear_force,
            nodal_bending_moment=nodal_bending_moment,
        )
        scalar_bar_color = "#e6edf7" if state.dark_mode else "#25334a"
        scalars, bar_title = _DISPLAY_FIELDS[display_field]
        grid.set_active_scalars(scalars)
        self._plotter.add_mesh(
            grid,
            scalars=scalars,
            cmap="turbo",
            clim=display_range,
            show_edges=True,
            edge_color="#728197" if state.dark_mode else "#3d4852",
            scalar_bar_args={
                "title": bar_title,
                "color": scalar_bar_color,
                "title_font_size": 14,
                "label_font_size": 12,
                "shadow": False,
                "fmt": "%.3g",
            },
            name="deformed-mesh",
        )
        self._plotter.add_text(
            f"Deformed mesh  |  Scale {display_scale:g}x",
            position="upper_left",
            font_size=13,
            color=scalar_bar_color,
            font="arial",
            shadow=False,
            name="deformation-scale-label",
        )
        deformed_nodes = (
            np.asarray(mesh.nodes, dtype=np.float64)
            + displacements * display_scale
        )
        for region_index, fixed_region in enumerate(self._all_fixed_regions(state)):
            self._add_fixed_support_visuals(
                deformed_nodes,
                fixed_region,
                state.dark_mode,
                prefix=(
                    "fixture-symbol"
                    if region_index == 0
                    else f"fixture-{region_index}-symbol"
                ),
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
        return grid

    def update_deformed_mesh(
        self,
        grid: pv.UnstructuredGrid,
        mesh: Mesh,
        displacements: np.ndarray,
        display_scale: float,
    ) -> None:
        """Update an existing result grid for transient animation playback."""

        nodes = np.asarray(mesh.nodes, dtype=np.float64)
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
        grid.points = nodes + displacement_array * display_scale
        grid.point_data["displacement_magnitude_m"] = np.linalg.norm(
            displacement_array,
            axis=1,
        )
        grid.GetPoints().Modified()
        grid.Modified()
        self._plotter.render()

    def update_hovered_point_node(
        self,
        node_positions: np.ndarray,
        node_id: int | None,
        dark_mode: bool,
    ) -> None:
        if "hovered-point-node" in self._plotter.actors:
            self._plotter.remove_actor("hovered-point-node", render=False)
        if node_id is None:
            return
        self._plotter.add_points(
            np.asarray(node_positions, dtype=np.float64)[node_id : node_id + 1],
            color="#67e8f9" if dark_mode else "#0891b2",
            point_size=20,
            render_points_as_spheres=True,
            pickable=False,
            name="hovered-point-node",
        )

    def render_measurement(
        self,
        points: tuple[np.ndarray, ...],
        *,
        dark_mode: bool,
    ) -> None:
        for actor_name in ("measurement-line", "measurement-points"):
            if actor_name in self._plotter.actors:
                self._plotter.remove_actor(actor_name, render=False)
        if not points:
            return
        point_array = np.asarray(points, dtype=np.float64)
        color = "#facc15" if dark_mode else "#d97706"
        self._plotter.add_points(
            point_array,
            color=color,
            point_size=18,
            render_points_as_spheres=True,
            pickable=False,
            name="measurement-points",
        )
        if len(point_array) == 2:
            self._plotter.add_mesh(
                pv.Line(point_array[0], point_array[1]),
                color=color,
                line_width=3,
                pickable=False,
                name="measurement-line",
            )

    def _add_fixed_support_visuals(
        self,
        node_positions: np.ndarray,
        fixed_region: SurfaceRegion,
        dark_mode: bool,
        *,
        prefix: str = "fixture-symbol",
    ) -> None:
        if not fixed_region.triangles:
            return
        node_positions = np.asarray(node_positions, dtype=np.float64)
        model_size = float(np.linalg.norm(np.ptp(node_positions, axis=0)))
        if not np.isfinite(model_size) or model_size <= 0:
            return
        triangles = np.asarray(fixed_region.triangles, dtype=np.int64)
        triangle_centers = node_positions[triangles].mean(axis=1)
        fallback_normal = np.asarray(fixed_region.normal, dtype=np.float64)
        fallback_norm = float(np.linalg.norm(fallback_normal))
        if not np.isfinite(fallback_norm) or fallback_norm == 0:
            raise ValueError("fixed_region normal must be finite and nonzero")
        fallback_normal = fallback_normal / fallback_norm
        triangle_normals = _region_triangle_normals(
            node_positions,
            triangles,
            fallback_normal,
        )
        symbol_count = min(len(triangle_centers), 12)
        selected_indices = np.linspace(
            0,
            len(triangle_centers) - 1,
            num=symbol_count,
            dtype=np.int64,
        )
        symbol_length = model_size * 0.028
        clearance = model_size * 0.0025
        color = "#22c55e" if dark_mode else "#15803d"
        for symbol_index, triangle_index in enumerate(selected_indices):
            self._plotter.add_mesh(
                _fixture_symbol(
                    triangle_centers[triangle_index],
                    triangle_normals[triangle_index],
                    symbol_length,
                    clearance,
                ),
                color=color,
                pickable=False,
                name=f"{prefix}-{symbol_index}",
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
                pickable=False,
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
                        pickable=False,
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
                pickable=False,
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
                pickable=False,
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
        triangle_normals = _region_triangle_normals(
            node_positions,
            triangles,
            normal,
        )
        axis_direction = resolve_pressure_direction(pressure.direction_mode)
        pressure_pa = pressure_to_pascals(pressure.magnitude, pressure.unit)
        sign = 1.0 if pressure_pa > 0 else -1.0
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
            tri_normal = triangle_normals[triangle_index]
            arrow_axis = (
                axis_direction if axis_direction is not None else tri_normal
            )
            signed_dir = arrow_axis * sign
            center = triangle_centers[triangle_index]
            if float(np.dot(signed_dir, tri_normal)) < -1e-6:
                start = center + tri_normal * clearance - signed_dir * arrow_length
            else:
                start = center + tri_normal * clearance
            self._plotter.add_mesh(
                _pressure_arrow(start, arrow_axis, pressure_pa, arrow_length),
                color=color,
                pickable=False,
                name=f"{actor_prefix}-{arrow_index}",
            )
