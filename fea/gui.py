"""Local desktop setup window for STL-based finite element analysis."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from pyvistaqt import QtInteractor

from .meshing import Mesh, MeshGenerationError, generate_mesh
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


class MainWindow(QtWidgets.QMainWindow):
    """Interactive STL mesh setup with connected planar surface selection."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FEA Solver")
        self.resize(1280, 800)

        self._mesh: Mesh | None = None
        self._surface: pv.PolyData | None = None
        self._surface_faces: tuple[tuple[int, int, int], ...] = ()
        self._fixed_region: SurfaceRegion | None = None
        self._worker: _MeshWorker | None = None
        self._thread_pool = QtCore.QThreadPool.globalInstance()
        self._picking_enabled = False

        self._build_widgets()
        self._connect_signals()

    def _build_widgets(self) -> None:
        container = QtWidgets.QWidget()
        root_layout = QtWidgets.QHBoxLayout(container)
        controls = QtWidgets.QWidget()
        controls.setMaximumWidth(360)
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

        selection_group = QtWidgets.QGroupBox("Fixed support")
        selection_layout = QtWidgets.QVBoxLayout(selection_group)
        self._select_surface_button = QtWidgets.QPushButton("Select planar surface")
        self._select_surface_button.setEnabled(False)
        self._selection_status = QtWidgets.QLabel("No fixed surface selected")
        self._selection_status.setWordWrap(True)
        self._selection_instructions = QtWidgets.QLabel(
            "Generate a mesh, then click Select and click one triangle on the "
            "surface. Connected coplanar triangles are highlighted together; "
            "all translations will be fixed there."
        )
        self._selection_instructions.setWordWrap(True)
        selection_layout.addWidget(self._select_surface_button)
        selection_layout.addWidget(self._selection_status)
        selection_layout.addWidget(self._selection_instructions)
        controls_layout.addWidget(selection_group)
        controls_layout.addStretch(1)

        self._status = QtWidgets.QLabel("Choose an STL file to begin.")
        self._status.setWordWrap(True)
        controls_layout.addWidget(self._status)

        viewer_frame = QtWidgets.QFrame()
        viewer_layout = QtWidgets.QVBoxLayout(viewer_frame)
        self.plotter = QtInteractor(viewer_frame)
        self.plotter.set_background("#f4f6f8")
        viewer_layout.addWidget(self.plotter.interactor)

        root_layout.addWidget(controls)
        root_layout.addWidget(viewer_frame, stretch=1)
        self.setCentralWidget(container)

    def _connect_signals(self) -> None:
        self._browse_button.clicked.connect(self._browse_for_stl)
        self._mesh_button.clicked.connect(self._generate_preview_mesh)
        self._select_surface_button.clicked.connect(self._toggle_surface_picking)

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

    @QtCore.Slot()
    def _generate_preview_mesh(self) -> None:
        stl_path = Path(self._stl_path.text()).expanduser()
        if not stl_path.is_file():
            self._status.setText("Select an existing STL file first.")
            return
        if self._picking_enabled:
            self.plotter.disable_picking()
            self._picking_enabled = False
            self._select_surface_button.setText("Select planar surface")
        self._mesh_button.setEnabled(False)
        self._select_surface_button.setEnabled(False)
        self._status.setText("Generating tetrahedral mesh...")

        worker = _MeshWorker(stl_path, self._mesh_size.value())
        worker.signals.succeeded.connect(self._on_mesh_ready)
        worker.signals.failed.connect(self._on_mesh_failed)
        self._worker = worker
        self._thread_pool.start(worker)

    @QtCore.Slot(object)
    def _on_mesh_ready(self, result: object) -> None:
        self._worker = None
        self._mesh_button.setEnabled(True)
        if not isinstance(result, Mesh):
            self._status.setText("Meshing returned an unexpected result.")
            return

        try:
            surface_faces = boundary_faces(result)
            surface = surface_polydata(result, surface_faces)
        except ValueError as exc:
            self._select_surface_button.setEnabled(self._surface is not None)
            self._status.setText(f"Could not inspect generated mesh surface: {exc}")
            return

        self._mesh = result
        self._surface_faces = surface_faces
        self._surface = surface
        self._fixed_region = None
        self._select_surface_button.setEnabled(True)
        self._selection_status.setText("No fixed surface selected")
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
        self._select_surface_button.setEnabled(self._surface is not None)
        self._status.setText(f"Mesh generation failed: {message}")

    @QtCore.Slot()
    def _toggle_surface_picking(self) -> None:
        if self._surface is None:
            self._status.setText("Generate a preview mesh before selecting a surface.")
            return
        if self._picking_enabled:
            self.plotter.disable_picking()
            self._picking_enabled = False
            self._select_surface_button.setText("Select planar surface")
            self._status.setText("Surface selection cancelled.")
            return

        self._picking_enabled = True
        self._select_surface_button.setText("Cancel surface selection")
        self._status.setText("Click a triangle on the surface to select its plane.")
        self.plotter.enable_surface_point_picking(
            callback=self._on_surface_pick,
            show_message="Click one surface triangle to select its connected plane.",
            show_point=False,
            left_clicking=True,
            picker="cell",
        )

    def _on_surface_pick(self, picked: pv.DataSet | None) -> None:
        self.plotter.disable_picking()
        self._picking_enabled = False
        self._select_surface_button.setText("Select planar surface")
        self._select_surface_button.setEnabled(True)

        if picked is None or self._mesh is None:
            self._status.setText("No surface triangle was selected.")
            return
        original_cell_ids = picked.cell_data.get("vtkOriginalCellIds")
        if original_cell_ids is None or len(original_cell_ids) != 1:
            self._status.setText("Could not identify the selected surface triangle.")
            return

        try:
            self._fixed_region = select_coplanar_region(
                self._mesh,
                int(original_cell_ids[0]),
            )
        except ValueError as exc:
            self._status.setText(f"Could not select planar surface: {exc}")
            return

        self._render_surface()
        region = self._fixed_region
        self._selection_status.setText(
            f"Fixed support: {len(region.node_ids):,} mesh nodes across "
            f"{len(region.cell_ids):,} triangles; area "
            f"{region.area:.6g} {self._unit.currentText()}^2."
        )
        self._status.setText(
            "Planar surface selected. Rotate the model by dragging to inspect it."
        )

    def _render_surface(self, *, reset_camera: bool = False) -> None:
        if self._surface is None:
            return
        selected_cells = np.zeros(len(self._surface_faces), dtype=np.uint8)
        if self._fixed_region is not None:
            selected_cells[np.asarray(self._fixed_region.cell_ids)] = 1
        self._surface.cell_data["fixed_region"] = selected_cells
        self.plotter.remove_actor("boundary-surface", render=False)
        self.plotter.add_mesh(
            self._surface,
            scalars="fixed_region",
            cmap=("#cbd5e1", "#25a55f"),
            clim=(0, 1),
            show_edges=True,
            edge_color="#3d4852",
            line_width=1,
            show_scalar_bar=False,
            pickable=True,
            name="boundary-surface",
        )
        if reset_camera:
            self.plotter.reset_camera()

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
