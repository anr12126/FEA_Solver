"""Local desktop setup window for STL-based finite element analysis."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from pyvistaqt import QtInteractor

from .boundary_conditions import BoundaryConditions
from .gui_model import (
    PointForceInput,
    SurfacePressureInput,
    build_boundary_conditions,
    custom_material,
)
from .materials import LinearElasticMaterial, get_material
from .meshing import Mesh, MeshGenerationError, generate_mesh
from .runner import AnalysisOutput, run_mesh_analysis
from .surface_selection import (
    SurfaceRegion,
    boundary_faces,
    select_coplanar_region,
)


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


@dataclass(frozen=True)
class _LoadEntry:
    label: str
    pressure: SurfacePressureInput | None = None
    point_force: PointForceInput | None = None


class _MeshWorkerSignals(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)


class _MeshWorker(QtCore.QRunnable):
    def __init__(self, stl_path: Path, mesh_size: float) -> None:
        super().__init__()
        self.stl_path = stl_path
        self.mesh_size = mesh_size
        self.signals = _MeshWorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            mesh = generate_mesh(self.stl_path, self.mesh_size)
        except (MeshGenerationError, OSError, ValueError) as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.succeeded.emit(mesh)


class _AnalysisWorkerSignals(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)


class _AnalysisWorker(QtCore.QRunnable):
    def __init__(
        self,
        mesh: Mesh,
        source_unit: str,
        material: LinearElasticMaterial,
        boundary_conditions: BoundaryConditions,
        output_path: Path,
        mesh_size: float,
    ) -> None:
        super().__init__()
        self.mesh = mesh
        self.source_unit = source_unit
        self.material = material
        self.boundary_conditions = boundary_conditions
        self.output_path = output_path
        self.mesh_size = mesh_size
        self.signals = _AnalysisWorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            result = run_mesh_analysis(
                self.mesh,
                self.source_unit,
                self.material,
                self.boundary_conditions,
                self.output_path,
                self.mesh_size,
            )
        except (ValueError, OSError, RuntimeError, np.linalg.LinAlgError) as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.succeeded.emit(result)


class MainWindow(QtWidgets.QMainWindow):
    """Interactive STL mesh setup with connected planar surface selection."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FEA Solver")
        self.resize(1280, 800)

        self._mesh: Mesh | None = None
        self._surface: pv.PolyData | None = None
        self._surface_faces: tuple[tuple[int, int, int], ...] = ()
        self._mesh_source_path: Path | None = None
        self._mesh_source_unit: str | None = None
        self._mesh_source_size: float | None = None
        self._fixed_region: SurfaceRegion | None = None
        self._selected_pressure_region: SurfaceRegion | None = None
        self._selected_point_node: int | None = None
        self._load_entries: list[_LoadEntry] = []
        self._worker: _MeshWorker | None = None
        self._analysis_worker: _AnalysisWorker | None = None
        self._analysis_output: AnalysisOutput | None = None
        self._active_pick_kind: str | None = None
        self._thread_pool = QtCore.QThreadPool.globalInstance()
        self._picking_enabled = False

        self._build_widgets()
        self._connect_signals()

    def _build_widgets(self) -> None:
        container = QtWidgets.QWidget()
        root_layout = QtWidgets.QHBoxLayout(container)
        controls = QtWidgets.QWidget()
        controls.setMaximumWidth(420)
        controls_layout = QtWidgets.QVBoxLayout(controls)

        file_group = QtWidgets.QGroupBox("Model")
        file_layout = QtWidgets.QGridLayout(file_group)
        self._stl_path = QtWidgets.QLineEdit()
        self._stl_path.setPlaceholderText("Select an STL file")
        self._browse_button = QtWidgets.QPushButton("Browse...")
        file_layout.addWidget(self._stl_path, 0, 0)
        file_layout.addWidget(self._browse_button, 0, 1)

        self._unit = QtWidgets.QComboBox()
        self._unit.addItems(("mm", "m", "in"))
        self._mesh_size = QtWidgets.QDoubleSpinBox()
        self._mesh_size.setRange(0.000001, 1_000_000_000.0)
        self._mesh_size.setDecimals(6)
        self._mesh_size.setValue(100.0)
        self._mesh_size.setSuffix(" source units")
        form = QtWidgets.QFormLayout()
        form.addRow("STL length unit:", self._unit)
        form.addRow("Maximum mesh size:", self._mesh_size)
        file_layout.addLayout(form, 1, 0, 1, 2)

        self._mesh_button = QtWidgets.QPushButton("Generate preview mesh")
        self._mesh_button.setDefault(True)
        controls_layout.addWidget(file_group)
        controls_layout.addWidget(self._mesh_button)

        material_group = QtWidgets.QGroupBox("Material")
        material_layout = QtWidgets.QFormLayout(material_group)
        self._material = QtWidgets.QComboBox()
        self._material.addItems(("aluminum", "steel", "custom"))
        self._youngs_modulus = QtWidgets.QDoubleSpinBox()
        self._youngs_modulus.setRange(0.000001, 1_000_000_000_000_000.0)
        self._youngs_modulus.setDecimals(6)
        self._youngs_modulus.setValue(200.0)
        self._modulus_unit = QtWidgets.QComboBox()
        self._modulus_unit.addItems(("GPa", "MPa", "Pa", "psi", "ksi"))
        self._poisson_ratio = QtWidgets.QDoubleSpinBox()
        self._poisson_ratio.setRange(-0.999999, 0.499999)
        self._poisson_ratio.setDecimals(6)
        self._poisson_ratio.setValue(0.3)
        modulus_row = QtWidgets.QHBoxLayout()
        modulus_row.addWidget(self._youngs_modulus)
        modulus_row.addWidget(self._modulus_unit)
        self._custom_material_form = QtWidgets.QWidget()
        custom_form_layout = QtWidgets.QFormLayout(self._custom_material_form)
        custom_form_layout.setContentsMargins(0, 0, 0, 0)
        custom_form_layout.addRow("Young's modulus:", modulus_row)
        custom_form_layout.addRow("Poisson's ratio:", self._poisson_ratio)
        material_layout.addRow("Preset:", self._material)
        material_layout.addRow(self._custom_material_form)
        controls_layout.addWidget(material_group)

        selection_group = QtWidgets.QGroupBox("Fixed support")
        selection_layout = QtWidgets.QVBoxLayout(selection_group)
        self._select_surface_button = QtWidgets.QPushButton("Select planar surface")
        self._select_surface_button.setEnabled(False)
        self._selection_status = QtWidgets.QLabel("No fixed surface selected")
        self._selection_status.setWordWrap(True)
        self._selection_instructions = QtWidgets.QLabel(
            "Pick one triangle on a planar surface. Connected coplanar triangles "
            "are grouped and fully fixed in X, Y, and Z."
        )
        self._selection_instructions.setWordWrap(True)
        selection_layout.addWidget(self._select_surface_button)
        selection_layout.addWidget(self._selection_status)
        selection_layout.addWidget(self._selection_instructions)
        controls_layout.addWidget(selection_group)

        loads_group = QtWidgets.QGroupBox("Loads")
        loads_layout = QtWidgets.QVBoxLayout(loads_group)
        self._select_pressure_button = QtWidgets.QPushButton("Pick pressure surface")
        self._select_pressure_button.setEnabled(False)
        pressure_instructions = QtWidgets.QLabel(
            "Positive pressure follows the surface's outward normal; negative "
            "pressure reverses it."
        )
        pressure_instructions.setWordWrap(True)
        self._pressure_selection_status = QtWidgets.QLabel("No pressure surface picked")
        self._pressure_selection_status.setWordWrap(True)
        pressure_row = QtWidgets.QHBoxLayout()
        self._pressure_value = QtWidgets.QDoubleSpinBox()
        self._pressure_value.setRange(-1e15, 1e15)
        self._pressure_value.setDecimals(6)
        self._pressure_unit = QtWidgets.QComboBox()
        self._pressure_unit.addItems(("MPa", "kPa", "Pa", "psi"))
        pressure_row.addWidget(self._pressure_value)
        pressure_row.addWidget(self._pressure_unit)
        self._add_pressure_button = QtWidgets.QPushButton("Add normal pressure")
        self._add_pressure_button.setEnabled(False)
        loads_layout.addWidget(self._select_pressure_button)
        loads_layout.addWidget(pressure_instructions)
        loads_layout.addWidget(self._pressure_selection_status)
        loads_layout.addLayout(pressure_row)
        loads_layout.addWidget(self._add_pressure_button)

        self._select_point_button = QtWidgets.QPushButton("Pick point-load node")
        self._select_point_button.setEnabled(False)
        self._point_selection_status = QtWidgets.QLabel("No mesh node picked")
        self._point_selection_status.setWordWrap(True)
        force_form = QtWidgets.QFormLayout()
        self._force_components: dict[str, QtWidgets.QDoubleSpinBox] = {}
        for axis in ("X", "Y", "Z"):
            component = QtWidgets.QDoubleSpinBox()
            component.setRange(-1e15, 1e15)
            component.setDecimals(6)
            self._force_components[axis.lower()] = component
            force_form.addRow(f"{axis} force:", component)
        self._force_unit = QtWidgets.QComboBox()
        self._force_unit.addItems(("N", "kN", "lbf"))
        force_form.addRow("Force unit:", self._force_unit)
        self._add_point_force_button = QtWidgets.QPushButton("Add point force")
        self._add_point_force_button.setEnabled(False)
        loads_layout.addWidget(self._select_point_button)
        loads_layout.addWidget(self._point_selection_status)
        loads_layout.addLayout(force_form)
        loads_layout.addWidget(self._add_point_force_button)
        self._load_list = QtWidgets.QListWidget()
        self._load_list.setMaximumHeight(120)
        self._remove_load_button = QtWidgets.QPushButton("Remove selected load")
        self._remove_load_button.setEnabled(False)
        loads_layout.addWidget(self._load_list)
        loads_layout.addWidget(self._remove_load_button)
        controls_layout.addWidget(loads_group)

        self._run_button = QtWidgets.QPushButton("Run analysis...")
        self._run_button.setEnabled(False)
        controls_layout.addWidget(self._run_button)

        deformation_group = QtWidgets.QGroupBox("Deformed mesh")
        deformation_layout = QtWidgets.QFormLayout(deformation_group)
        self._deformation_scale = QtWidgets.QDoubleSpinBox()
        self._deformation_scale.setRange(0.1, 1_000_000.0)
        self._deformation_scale.setDecimals(1)
        self._deformation_scale.setValue(1.0)
        self._deformation_scale.setEnabled(False)
        deformation_layout.addRow("Display exaggeration:", self._deformation_scale)
        controls_layout.addWidget(deformation_group)

        controls_layout.addStretch(1)

        self._status = QtWidgets.QLabel("Choose an STL file to begin.")
        self._status.setWordWrap(True)
        controls_layout.addWidget(self._status)

        controls_scroll = QtWidgets.QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setWidget(controls)

        viewer_frame = QtWidgets.QFrame()
        viewer_layout = QtWidgets.QVBoxLayout(viewer_frame)
        self.plotter = QtInteractor(viewer_frame)
        self.plotter.set_background("#f4f6f8")
        viewer_layout.addWidget(self.plotter.interactor)

        root_layout.addWidget(controls_scroll)
        root_layout.addWidget(viewer_frame, stretch=1)
        self.setCentralWidget(container)

    def _connect_signals(self) -> None:
        self._browse_button.clicked.connect(self._browse_for_stl)
        self._stl_path.textChanged.connect(self._on_mesh_inputs_changed)
        self._unit.currentTextChanged.connect(self._on_mesh_inputs_changed)
        self._mesh_size.valueChanged.connect(self._on_mesh_inputs_changed)
        self._mesh_button.clicked.connect(self._generate_preview_mesh)
        self._select_surface_button.clicked.connect(self._pick_fixed_surface)
        self._select_pressure_button.clicked.connect(self._pick_pressure_surface)
        self._select_point_button.clicked.connect(self._pick_point_node)
        self._add_pressure_button.clicked.connect(self._add_pressure)
        self._add_point_force_button.clicked.connect(self._add_point_force)
        self._remove_load_button.clicked.connect(self._remove_selected_load)
        self._run_button.clicked.connect(self._run_analysis)
        self._material.currentTextChanged.connect(self._update_material_controls)
        self._deformation_scale.valueChanged.connect(self._render_deformed_mesh)
        self._update_material_controls(self._material.currentText())

    @QtCore.Slot()
    def _browse_for_stl(self) -> None:
        selected_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Select STL model",
            str(Path.home()),
            "STL files (*.stl *.STL)",
        )
        if selected_path:
            self._stl_path.setText(selected_path)
            self._status.setText("STL selected. Generate a preview mesh to continue.")

    def _on_mesh_inputs_changed(self, *_: object) -> None:
        if self._mesh is not None:
            self._clear_preview_mesh()
            self._status.setText(
                "Mesh inputs changed. Generate a new preview before continuing."
            )

    def _clear_preview_mesh(self) -> None:
        self._cancel_picking()
        self._mesh = None
        self._surface = None
        self._surface_faces = ()
        self._mesh_source_path = None
        self._mesh_source_unit = None
        self._mesh_source_size = None
        self._fixed_region = None
        self._selected_pressure_region = None
        self._selected_point_node = None
        self._load_entries.clear()
        self._load_list.clear()
        self._analysis_output = None
        self._select_surface_button.setEnabled(False)
        self._select_pressure_button.setEnabled(False)
        self._select_point_button.setEnabled(False)
        self._add_pressure_button.setEnabled(False)
        self._add_point_force_button.setEnabled(False)
        self._remove_load_button.setEnabled(False)
        self._run_button.setEnabled(False)
        self._deformation_scale.setEnabled(False)
        self._selection_status.setText("No fixed surface selected")
        self._pressure_selection_status.setText("No pressure surface picked")
        self._point_selection_status.setText("No mesh node picked")
        self.plotter.clear()

    @QtCore.Slot()
    def _generate_preview_mesh(self) -> None:
        stl_path = Path(self._stl_path.text()).expanduser()
        if not stl_path.is_file():
            self._status.setText("Select an existing STL file first.")
            return
        self._cancel_picking()
        self._mesh_button.setEnabled(False)
        self._browse_button.setEnabled(False)
        self._stl_path.setEnabled(False)
        self._unit.setEnabled(False)
        self._mesh_size.setEnabled(False)
        self._select_surface_button.setEnabled(False)
        self._select_pressure_button.setEnabled(False)
        self._select_point_button.setEnabled(False)
        self._run_button.setEnabled(False)
        self._status.setText("Generating tetrahedral mesh...")

        worker = _MeshWorker(stl_path, self._mesh_size.value())
        worker.signals.succeeded.connect(self._on_mesh_ready)
        worker.signals.failed.connect(self._on_mesh_failed)
        self._worker = worker
        self._thread_pool.start(worker)

    @QtCore.Slot(object)
    def _on_mesh_ready(self, result: object) -> None:
        worker = self._worker
        self._worker = None
        self._mesh_button.setEnabled(True)
        self._browse_button.setEnabled(True)
        self._stl_path.setEnabled(True)
        self._unit.setEnabled(True)
        self._mesh_size.setEnabled(True)
        if not isinstance(result, Mesh):
            self._status.setText("Meshing returned an unexpected result.")
            return

        try:
            surface_faces = boundary_faces(result)
            surface = surface_polydata(result, surface_faces)
        except ValueError as exc:
            self._select_surface_button.setEnabled(self._surface is not None)
            self._select_pressure_button.setEnabled(self._surface is not None)
            self._select_point_button.setEnabled(self._surface is not None)
            self._status.setText(f"Could not inspect generated mesh surface: {exc}")
            return

        self._mesh = result
        self._surface_faces = surface_faces
        self._surface = surface
        self._mesh_source_path = worker.stl_path if worker is not None else None
        self._mesh_source_unit = self._unit.currentText()
        self._mesh_source_size = self._mesh_size.value()
        self._fixed_region = None
        self._selected_pressure_region = None
        self._selected_point_node = None
        self._load_entries.clear()
        self._load_list.clear()
        self._remove_load_button.setEnabled(False)
        self._analysis_output = None
        self._select_surface_button.setEnabled(True)
        self._select_pressure_button.setEnabled(True)
        self._select_point_button.setEnabled(True)
        self._selection_status.setText("No fixed surface selected")
        self._pressure_selection_status.setText("No pressure surface picked")
        self._point_selection_status.setText("No mesh node picked")
        self._add_pressure_button.setEnabled(False)
        self._add_point_force_button.setEnabled(False)
        self._deformation_scale.setEnabled(False)
        self._render_surface(reset_camera=True)
        self._status.setText(
            f"Mesh ready: {len(result.nodes):,} nodes, "
            f"{len(result.tetrahedra):,} tetrahedra. "
            f"Mesh size is in {self._unit.currentText()}."
        )

    @QtCore.Slot(str)
    def _on_mesh_failed(self, message: str) -> None:
        self._worker = None
        self._mesh_button.setEnabled(True)
        self._browse_button.setEnabled(True)
        self._stl_path.setEnabled(True)
        self._unit.setEnabled(True)
        self._mesh_size.setEnabled(True)
        self._select_surface_button.setEnabled(self._surface is not None)
        self._select_pressure_button.setEnabled(self._surface is not None)
        self._select_point_button.setEnabled(self._surface is not None)
        self._run_button.setEnabled(self._fixed_region is not None)
        self._status.setText(f"Mesh generation failed: {message}")

    def _cancel_picking(self) -> None:
        if self._picking_enabled:
            self.plotter.disable_picking()
        self._picking_enabled = False
        self._active_pick_kind = None
        self._select_surface_button.setText("Select planar surface")
        self._select_pressure_button.setText("Pick pressure surface")
        self._select_point_button.setText("Pick point-load node")

    @QtCore.Slot()
    def _pick_fixed_surface(self) -> None:
        self._toggle_picking("fixed")

    @QtCore.Slot()
    def _pick_pressure_surface(self) -> None:
        self._toggle_picking("pressure")

    @QtCore.Slot()
    def _pick_point_node(self) -> None:
        self._toggle_picking("point")

    def _toggle_picking(self, kind: str) -> None:
        if self._surface is None:
            self._status.setText("Generate a preview mesh before selecting a boundary.")
            return
        if self._picking_enabled and self._active_pick_kind == kind:
            self._cancel_picking()
            self._render_surface()
            self._status.setText("Selection cancelled.")
            return

        self._cancel_picking()
        self._analysis_output = None
        self._deformation_scale.setEnabled(False)
        self._render_surface()
        self._active_pick_kind = kind
        self._picking_enabled = True
        button, label = {
            "fixed": (self._select_surface_button, "Cancel fixed-surface selection"),
            "pressure": (self._select_pressure_button, "Cancel pressure-surface pick"),
            "point": (self._select_point_button, "Cancel point-node pick"),
        }[kind]
        button.setText(label)
        if kind == "point":
            self._status.setText("Click a mesh node to apply the point force.")
        else:
            self._status.setText("Click a triangle to select its connected planar patch.")
        self.plotter.enable_surface_point_picking(
            callback=self._on_pick,
            show_message="Click a visible mesh node." if kind == "point" else
            "Click one surface triangle to select its connected plane.",
            show_point=False,
            left_clicking=True,
            picker="point" if kind == "point" else "cell",
        )

    def _on_pick(self, picked: np.ndarray | None) -> None:
        self.plotter.disable_picking()
        self._picking_enabled = False
        kind = self._active_pick_kind
        self._active_pick_kind = None
        self._select_surface_button.setText("Select planar surface")
        self._select_pressure_button.setText("Pick pressure surface")
        self._select_point_button.setText("Pick point-load node")

        if picked is None or self._mesh is None:
            self._status.setText("No boundary selection was made.")
            return

        if kind == "point":
            try:
                node_id = nearest_mesh_node_id(self._mesh, picked)
            except ValueError as exc:
                self._status.setText(f"Could not identify the picked mesh node: {exc}")
                return
            self._selected_point_node = node_id
            self._point_selection_status.setText(f"Point-load node: {node_id}")
            self._add_point_force_button.setEnabled(True)
            self._render_surface()
            self._status.setText("Mesh node selected for the point force.")
            return

        try:
            if self._surface is None:
                raise ValueError("boundary surface is unavailable")
            seed_cell_id = nearest_surface_cell_id(self._surface, picked)
            region = select_coplanar_region(self._mesh, seed_cell_id)
        except ValueError as exc:
            self._status.setText(f"Could not select planar surface: {exc}")
            return

        if kind == "fixed":
            self._fixed_region = region
            self._selection_status.setText(
                f"Fixed support: {len(region.node_ids):,} nodes across "
                f"{len(region.cell_ids):,} triangles; area "
                f"{region.area:.6g} {self._unit.currentText()}^2."
            )
            self._run_button.setEnabled(True)
        else:
            self._selected_pressure_region = region
            self._pressure_selection_status.setText(
                f"Pressure patch: {len(region.node_ids):,} nodes across "
                f"{len(region.cell_ids):,} triangles; area "
                f"{region.area:.6g} {self._unit.currentText()}^2."
            )
            self._add_pressure_button.setEnabled(True)

        self._render_surface()
        self._status.setText(
            "Planar surface selected. Rotate the model by dragging to inspect it."
        )

    def _render_surface(self, *, reset_camera: bool = False) -> None:
        if self._surface is None:
            return
        selected_cells = np.zeros(len(self._surface_faces), dtype=np.uint8)
        for entry in self._load_entries:
            if entry.pressure is not None:
                selected_cells[np.asarray(entry.pressure.region.cell_ids)] = 2
        if self._fixed_region is not None:
            selected_cells[np.asarray(self._fixed_region.cell_ids)] = 1
        if self._selected_pressure_region is not None:
            selected_cells[np.asarray(self._selected_pressure_region.cell_ids)] = 3
        self._surface.cell_data["selection_state"] = selected_cells
        self.plotter.clear()
        self.plotter.add_mesh(
            self._surface,
            scalars="selection_state",
            cmap=["#cbd5e1", "#25a55f", "#e98b27", "#c2410c"],
            clim=(0, 3),
            show_edges=True,
            edge_color="#3d4852",
            line_width=1,
            show_scalar_bar=False,
            pickable=True,
            name="boundary-surface",
        )
        if self._mesh is not None:
            node_ids = [
                entry.point_force.node_id
                for entry in self._load_entries
                if entry.point_force is not None
            ]
            if node_ids:
                self.plotter.add_points(
                    np.asarray(self._mesh.nodes)[node_ids],
                    color="#1d4ed8",
                    point_size=14,
                    render_points_as_spheres=True,
                    name="point-load-nodes",
                )
        if reset_camera:
            self.plotter.reset_camera()

    @QtCore.Slot(str)
    def _update_material_controls(self, material_name: str) -> None:
        self._custom_material_form.setEnabled(material_name == "custom")

    def _set_analysis_busy(self, busy: bool) -> None:
        controls = (
            self._browse_button,
            self._stl_path,
            self._unit,
            self._mesh_size,
            self._material,
            self._youngs_modulus,
            self._modulus_unit,
            self._poisson_ratio,
            self._select_surface_button,
            self._select_pressure_button,
            self._pressure_value,
            self._pressure_unit,
            self._add_pressure_button,
            self._select_point_button,
            *self._force_components.values(),
            self._force_unit,
            self._add_point_force_button,
            self._load_list,
            self._remove_load_button,
            self._mesh_button,
            self._deformation_scale,
        )
        for control in controls:
            control.setEnabled(not busy)
        self._run_button.setEnabled(
            not busy and self._fixed_region is not None
        )
        if not busy:
            self._select_surface_button.setEnabled(self._surface is not None)
            self._select_pressure_button.setEnabled(self._surface is not None)
            self._select_point_button.setEnabled(self._surface is not None)
            self._add_pressure_button.setEnabled(
                self._selected_pressure_region is not None
            )
            self._add_point_force_button.setEnabled(
                self._selected_point_node is not None
            )
            self._remove_load_button.setEnabled(bool(self._load_entries))
            self._mesh_button.setEnabled(True)
            self._deformation_scale.setEnabled(self._analysis_output is not None)
            self._update_material_controls(self._material.currentText())

    @QtCore.Slot()
    def _add_pressure(self) -> None:
        region = self._selected_pressure_region
        if region is None:
            self._status.setText("Pick a planar surface before adding pressure.")
            return
        magnitude = self._pressure_value.value()
        if magnitude == 0:
            self._status.setText("Pressure must be nonzero.")
            return
        pressure = SurfacePressureInput(
            region=region,
            magnitude=magnitude,
            unit=self._pressure_unit.currentText(),
        )
        self._load_entries.append(
            _LoadEntry(
                label=(
                    f"Normal pressure: {magnitude:g} {pressure.unit} "
                    f"on {len(region.cell_ids)} triangles"
                ),
                pressure=pressure,
            )
        )
        self._analysis_output = None
        self._deformation_scale.setEnabled(False)
        self._load_list.addItem(self._load_entries[-1].label)
        self._remove_load_button.setEnabled(True)
        self._render_surface()
        self._status.setText("Normal pressure added to the analysis loads.")

    @QtCore.Slot()
    def _add_point_force(self) -> None:
        node_id = self._selected_point_node
        if node_id is None:
            self._status.setText("Pick a mesh node before adding a point force.")
            return
        components = (
            self._force_components["x"].value(),
            self._force_components["y"].value(),
            self._force_components["z"].value(),
        )
        if not any(components):
            self._status.setText("Point force must have a nonzero component.")
            return
        point_force = PointForceInput(
            node_id=node_id,
            components=components,
            unit=self._force_unit.currentText(),
        )
        self._load_entries.append(
            _LoadEntry(
                label=(
                    f"Point force at node {node_id}: "
                    f"({components[0]:g}, {components[1]:g}, "
                    f"{components[2]:g}) {point_force.unit}"
                ),
                point_force=point_force,
            )
        )
        self._analysis_output = None
        self._deformation_scale.setEnabled(False)
        self._load_list.addItem(self._load_entries[-1].label)
        self._remove_load_button.setEnabled(True)
        self._render_surface()
        self._status.setText("Point force added to the analysis loads.")

    @QtCore.Slot()
    def _remove_selected_load(self) -> None:
        row = self._load_list.currentRow()
        if row < 0:
            return
        self._load_list.takeItem(row)
        self._load_entries.pop(row)
        self._remove_load_button.setEnabled(bool(self._load_entries))
        self._analysis_output = None
        self._deformation_scale.setEnabled(False)
        self._render_surface()
        self._status.setText("Selected load removed.")

    @QtCore.Slot()
    def _run_analysis(self) -> None:
        if self._mesh is None:
            self._status.setText("Generate a preview mesh before running analysis.")
            return
        if self._fixed_region is None:
            self._status.setText("Pick a planar fixed-support surface first.")
            return
        if not self._load_entries:
            self._status.setText("Add a pressure or point force before running analysis.")
            return
        if (
            self._mesh_source_path != Path(self._stl_path.text()).expanduser()
            or self._mesh_source_unit != self._unit.currentText()
            or self._mesh_source_size != self._mesh_size.value()
        ):
            self._status.setText(
                "Mesh inputs changed. Generate a new preview before analysis."
            )
            return

        material_name = self._material.currentText()
        try:
            material = (
                custom_material(
                    self._youngs_modulus.value(),
                    self._modulus_unit.currentText(),
                    self._poisson_ratio.value(),
                )
                if material_name == "custom"
                else get_material(material_name)
            )
            pressures = tuple(
                entry.pressure
                for entry in self._load_entries
                if entry.pressure is not None
            )
            point_forces = tuple(
                entry.point_force
                for entry in self._load_entries
                if entry.point_force is not None
            )
            boundary_conditions = build_boundary_conditions(
                self._mesh,
                self._unit.currentText(),
                self._fixed_region,
                pressures,
                point_forces,
            )
        except ValueError as exc:
            self._status.setText(f"Invalid analysis input: {exc}")
            return

        stl_path = Path(self._stl_path.text()).expanduser()
        default_output = stl_path.with_name(f"{stl_path.stem}_results.npz")
        output_path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Save FEA results",
            str(default_output),
            "NumPy result archive (*.npz)",
        )
        if not output_path:
            return
        destination = Path(output_path).expanduser()
        if destination.suffix.lower() != ".npz":
            self._status.setText("Choose an output path ending in .npz.")
            return

        worker = _AnalysisWorker(
            self._mesh,
            self._unit.currentText(),
            material,
            boundary_conditions,
            destination,
            self._mesh_size.value(),
        )
        worker.signals.succeeded.connect(self._on_analysis_ready)
        worker.signals.failed.connect(self._on_analysis_failed)
        self._analysis_worker = worker
        self._set_analysis_busy(True)
        self._status.setText("Solving the linear-static analysis...")
        self._thread_pool.start(worker)

    @QtCore.Slot(object)
    def _on_analysis_ready(self, result: object) -> None:
        self._analysis_worker = None
        if not isinstance(result, AnalysisOutput):
            self._set_analysis_busy(False)
            self._status.setText("Analysis returned an unexpected result.")
            return

        self._analysis_output = result
        nodes = np.asarray(result.mesh.nodes, dtype=np.float64)
        max_displacement = float(
            np.max(np.linalg.norm(result.result.displacements, axis=1))
        )
        model_size = float(np.linalg.norm(np.ptp(nodes, axis=0)))
        auto_scale = (
            min(0.1 * model_size / max_displacement, 1_000_000.0)
            if max_displacement > 0 and model_size > 0
            else 1.0
        )
        self._deformation_scale.blockSignals(True)
        self._deformation_scale.setValue(max(1.0, auto_scale))
        self._deformation_scale.blockSignals(False)
        self._deformation_scale.setEnabled(True)
        self._set_analysis_busy(False)
        self._render_deformed_mesh()
        self.plotter.reset_camera()
        self._status.setText(
            f"Analysis complete. Results saved to {result.output_path}."
        )

    @QtCore.Slot(str)
    def _on_analysis_failed(self, message: str) -> None:
        self._analysis_worker = None
        self._set_analysis_busy(False)
        self._status.setText(f"Analysis failed: {message}")

    @QtCore.Slot(float)
    def _render_deformed_mesh(self, scale: float | None = None) -> None:
        output = self._analysis_output
        if output is None:
            return
        display_scale = self._deformation_scale.value() if scale is None else scale
        grid = deformed_mesh_grid(
            output.mesh,
            output.result.displacements,
            display_scale,
        )
        self.plotter.clear()
        self.plotter.add_mesh(
            grid,
            scalars="displacement_magnitude_m",
            cmap="turbo",
            show_edges=True,
            edge_color="#3d4852",
            scalar_bar_args={"title": "Displacement (m)"},
            name="deformed-mesh",
        )
        self.plotter.add_text(
            f"Deformed mesh (scale {display_scale:g}x)",
            name="deformation-scale-label",
        )

    def closeEvent(self, event: QtCore.QEvent) -> None:
        self.plotter.close()
        super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    application = QtWidgets.QApplication(argv if argv is not None else sys.argv)
    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
