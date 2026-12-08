"""Local desktop setup window for STL-based finite element analysis."""

from __future__ import annotations

import os
import signal
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from pyvistaqt import QtInteractor

from .gui_model import (
    PointForceInput,
    SurfacePressureInput,
    build_boundary_conditions,
    custom_material,
)
from .gui_theme import apply_professional_theme
from .gui_workers import _AnalysisWorker, _MeshWorker, _SaveResultsWorker
from .gui_viewer import (
    SurfaceViewer,
    SurfaceViewerState,
    deformed_mesh_grid,
    nearest_mesh_node_id,
    nearest_surface_cell_id,
    surface_polydata,
)
from .materials import get_material
from .meshing import Mesh
from .runner import AnalysisOutput
from .surface_selection import SurfaceRegion, SurfaceRegionSelector
from .units import modulus_to_pascals


@dataclass(frozen=True)
class _LoadEntry:
    label: str
    pressure: SurfacePressureInput | None = None
    point_force: PointForceInput | None = None


class _TrimmedDoubleSpinBox(QtWidgets.QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:
        text = super().textFromValue(value)
        decimal_point = self.locale().decimalPoint()
        if decimal_point in text:
            text = text.rstrip("0").rstrip(decimal_point)
        return text


class MainWindow(QtWidgets.QMainWindow):
    """Interactive STL mesh setup with connected planar surface selection."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FEA Solver | Analysis Workbench")
        self.resize(1440, 900)
        self.setMinimumSize(1080, 700)
        self._workspace_root = Path(__file__).resolve().parents[1]

        self._mesh: Mesh | None = None
        self._surface: pv.PolyData | None = None
        self._surface_faces: tuple[tuple[int, int, int], ...] = ()
        self._surface_region_selector: SurfaceRegionSelector | None = None
        self._mesh_source_path: Path | None = None
        self._mesh_source_unit: str | None = None
        self._mesh_source_size: float | None = None
        self._fixed_region: SurfaceRegion | None = None
        self._selected_pressure_region: SurfaceRegion | None = None
        self._pressure_preview_active = False
        self._selected_point_node: int | None = None
        self._load_entries: list[_LoadEntry] = []
        self._worker: _MeshWorker | None = None
        self._analysis_worker: _AnalysisWorker | None = None
        self._save_worker: _SaveResultsWorker | None = None
        self._analysis_output: AnalysisOutput | None = None
        self._active_pick_kind: str | None = None
        self._hovered_fixed_region: SurfaceRegion | None = None
        self._hover_region_cache: dict[int, SurfaceRegion] = {}
        self._thread_pool = QtCore.QThreadPool.globalInstance()
        self._picking_enabled = False
        self._updating_material_fields = False
        self._updating_point_force_fields = False
        self._dark_mode = True

        self._build_widgets()
        self._viewer = SurfaceViewer(self.plotter)
        apply_professional_theme(self, dark_mode=self._dark_mode)
        self._connect_signals()

    def _build_widgets(self) -> None:
        container = QtWidgets.QWidget()
        container.setObjectName("workspace")
        root_layout = QtWidgets.QVBoxLayout(container)
        root_layout.setContentsMargins(22, 16, 22, 18)
        root_layout.setSpacing(14)

        header = QtWidgets.QFrame()
        header.setObjectName("appHeader")
        header_layout = QtWidgets.QHBoxLayout(header)
        header_layout.setContentsMargins(16, 11, 16, 11)
        header_layout.setSpacing(13)
        brand_mark = QtWidgets.QLabel("FEA")
        brand_mark.setObjectName("brandMark")
        brand_mark.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        brand_mark.setFixedSize(48, 48)
        header_layout.addWidget(brand_mark)
        brand_copy = QtWidgets.QWidget()
        brand_copy_layout = QtWidgets.QVBoxLayout(brand_copy)
        brand_copy_layout.setContentsMargins(0, 0, 0, 0)
        brand_copy_layout.setSpacing(1)
        eyebrow = QtWidgets.QLabel("ENGINEERING WORKSPACE")
        eyebrow.setObjectName("sectionEyebrow")
        app_title = QtWidgets.QLabel("Finite Element Analysis")
        app_title.setObjectName("appTitle")
        app_subtitle = QtWidgets.QLabel(
            "Linear-static structural analysis from STL to results"
        )
        app_subtitle.setObjectName("appSubtitle")
        brand_copy_layout.addWidget(eyebrow)
        brand_copy_layout.addWidget(app_title)
        brand_copy_layout.addWidget(app_subtitle)
        header_layout.addWidget(brand_copy)
        header_layout.addStretch(1)
        self._theme_toggle = QtWidgets.QPushButton(
            "Light mode" if self._dark_mode else "Dark mode"
        )
        self._theme_toggle.setObjectName("themeToggle")
        self._theme_toggle.setCheckable(True)
        self._theme_toggle.setChecked(self._dark_mode)
        header_layout.addWidget(
            self._theme_toggle,
            alignment=QtCore.Qt.AlignmentFlag.AlignVCenter,
        )
        header_badge = QtWidgets.QLabel("LINEAR STATIC")
        header_badge.setObjectName("viewerTag")
        header_layout.addWidget(
            header_badge,
            alignment=QtCore.Qt.AlignmentFlag.AlignVCenter,
        )
        root_layout.addWidget(header)

        body_layout = QtWidgets.QHBoxLayout()
        body_layout.setSpacing(16)
        controls = QtWidgets.QWidget()
        controls.setObjectName("sidebar")
        controls.setMinimumWidth(326)
        controls.setMaximumWidth(390)
        controls_layout = QtWidgets.QVBoxLayout(controls)
        controls_layout.setContentsMargins(2, 2, 6, 2)
        controls_layout.setSpacing(12)
        setup_title = QtWidgets.QLabel("ANALYSIS SETUP")
        setup_title.setObjectName("sectionEyebrow")
        controls_layout.addWidget(setup_title)

        file_group = QtWidgets.QGroupBox("Model")
        file_layout = QtWidgets.QGridLayout(file_group)
        self._stl_path = QtWidgets.QLineEdit()
        self._stl_path.setPlaceholderText("Select an STL file")
        default_stl_path = self._workspace_root / "Simple_Beam.STL"
        if default_stl_path.is_file():
            self._stl_path.setText(str(default_stl_path))
        self._browse_button = QtWidgets.QPushButton("Browse...")
        file_layout.addWidget(self._stl_path, 0, 0)
        file_layout.addWidget(self._browse_button, 0, 1)

        self._unit = QtWidgets.QComboBox()
        self._unit.addItems(("mm", "m", "in"))
        self._mesh_size = _TrimmedDoubleSpinBox()
        self._mesh_size.setRange(0.000001, 1_000_000_000.0)
        self._mesh_size.setDecimals(6)
        self._mesh_size.setValue(100.0)
        self._mesh_size.setSuffix(" source units")
        form = QtWidgets.QFormLayout()
        form.addRow("STL length unit:", self._unit)
        form.addRow("Maximum mesh size:", self._mesh_size)
        file_layout.addLayout(form, 1, 0, 1, 2)

        mesh_button_row = QtWidgets.QHBoxLayout()
        self._mesh_button = QtWidgets.QPushButton("Generate preview mesh")
        self._mesh_button.setDefault(True)
        self._mesh_button.setObjectName("primaryAction")
        self._cancel_mesh_button = QtWidgets.QPushButton("Cancel")
        self._cancel_mesh_button.setObjectName("cancelAction")
        self._cancel_mesh_button.setEnabled(False)
        mesh_button_row.addWidget(self._mesh_button)
        mesh_button_row.addWidget(self._cancel_mesh_button)
        controls_layout.addWidget(file_group)
        controls_layout.addLayout(mesh_button_row)

        material_group = QtWidgets.QGroupBox("Material")
        material_layout = QtWidgets.QFormLayout(material_group)
        self._material = QtWidgets.QComboBox()
        self._material.addItems(("aluminum", "steel", "custom"))
        self._youngs_modulus = _TrimmedDoubleSpinBox()
        self._youngs_modulus.setRange(0.000001, 1_000_000_000_000_000.0)
        self._youngs_modulus.setDecimals(6)
        self._youngs_modulus.setValue(200.0)
        self._modulus_unit = QtWidgets.QComboBox()
        self._modulus_unit.addItems(("GPa", "MPa", "Pa", "psi", "ksi"))
        self._poisson_ratio = _TrimmedDoubleSpinBox()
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

        pressure_group = QtWidgets.QGroupBox("Pressure load")
        pressure_group.setObjectName("pressureLoadSection")
        pressure_layout = QtWidgets.QVBoxLayout(pressure_group)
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
        self._pressure_value = _TrimmedDoubleSpinBox()
        self._pressure_value.setRange(-1e15, 1e15)
        self._pressure_value.setDecimals(6)
        self._pressure_unit = QtWidgets.QComboBox()
        self._pressure_unit.addItems(("MPa", "kPa", "Pa", "psi"))
        pressure_row.addWidget(self._pressure_value)
        pressure_row.addWidget(self._pressure_unit)
        self._add_pressure_button = QtWidgets.QPushButton("Add normal pressure")
        self._add_pressure_button.setEnabled(False)
        pressure_layout.addWidget(self._select_pressure_button)
        pressure_layout.addWidget(pressure_instructions)
        pressure_layout.addWidget(self._pressure_selection_status)
        pressure_layout.addLayout(pressure_row)
        pressure_layout.addWidget(self._add_pressure_button)
        controls_layout.addWidget(pressure_group)

        point_load_group = QtWidgets.QGroupBox("Point load")
        point_load_group.setObjectName("pointLoadSection")
        point_load_layout = QtWidgets.QVBoxLayout(point_load_group)
        self._select_point_button = QtWidgets.QPushButton("Pick point-load node")
        self._select_point_button.setEnabled(False)
        self._point_selection_status = QtWidgets.QLabel("No mesh node picked")
        self._point_selection_status.setWordWrap(True)
        force_form = QtWidgets.QFormLayout()
        self._force_components: dict[str, QtWidgets.QDoubleSpinBox] = {}
        for axis in ("X", "Y", "Z"):
            component = _TrimmedDoubleSpinBox()
            component.setRange(-1e15, 1e15)
            component.setDecimals(6)
            self._force_components[axis.lower()] = component
            force_form.addRow(f"{axis} force:", component)
        self._force_unit = QtWidgets.QComboBox()
        self._force_unit.addItems(("N", "kN", "lbf"))
        force_form.addRow("Force unit:", self._force_unit)
        self._add_point_force_button = QtWidgets.QPushButton("Add point force")
        self._add_point_force_button.setEnabled(False)
        self._point_force_preview_status = QtWidgets.QLabel(
            "Pick a node and enter a nonzero force to preview it."
        )
        self._point_force_preview_status.setWordWrap(True)
        self._point_force_preview_status.setObjectName("previewStatus")
        point_load_layout.addWidget(self._select_point_button)
        point_load_layout.addWidget(self._point_selection_status)
        point_load_layout.addLayout(force_form)
        point_load_layout.addWidget(self._point_force_preview_status)
        point_load_layout.addWidget(self._add_point_force_button)
        controls_layout.addWidget(point_load_group)

        applied_loads_group = QtWidgets.QGroupBox("Applied loads")
        applied_loads_group.setObjectName("appliedLoadsSection")
        applied_loads_layout = QtWidgets.QVBoxLayout(applied_loads_group)
        self._load_list = QtWidgets.QListWidget()
        self._load_list.setMaximumHeight(120)
        self._remove_load_button = QtWidgets.QPushButton("Remove selected load")
        self._remove_load_button.setEnabled(False)
        applied_loads_layout.addWidget(self._load_list)
        applied_loads_layout.addWidget(self._remove_load_button)
        controls_layout.addWidget(applied_loads_group)

        self._run_button = QtWidgets.QPushButton("Run analysis")
        self._run_button.setObjectName("primaryAction")
        self._run_button.setEnabled(False)
        controls_layout.addWidget(self._run_button)

        deformation_group = QtWidgets.QGroupBox("Deformed mesh")
        deformation_layout = QtWidgets.QFormLayout(deformation_group)
        self._deformation_scale = _TrimmedDoubleSpinBox()
        self._deformation_scale.setRange(0.1, 1_000_000.0)
        self._deformation_scale.setDecimals(1)
        self._deformation_scale.setValue(1.0)
        self._deformation_scale.setEnabled(False)
        deformation_layout.addRow("Display exaggeration:", self._deformation_scale)
        self._save_results_button = QtWidgets.QPushButton("Save results...")
        self._save_results_button.setObjectName("saveResultsButton")
        self._save_results_button.setEnabled(False)
        deformation_layout.addRow(self._save_results_button)
        controls_layout.addWidget(deformation_group)

        controls_layout.addStretch(1)

        controls_scroll = QtWidgets.QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        controls_scroll.setMinimumWidth(326)
        controls_scroll.setMaximumWidth(406)
        controls_scroll.setWidget(controls)

        viewer_frame = QtWidgets.QFrame()
        viewer_frame.setObjectName("viewerPanel")
        viewer_layout = QtWidgets.QVBoxLayout(viewer_frame)
        viewer_layout.setContentsMargins(16, 12, 16, 16)
        viewer_layout.setSpacing(8)
        viewer_toolbar = QtWidgets.QFrame()
        viewer_toolbar.setObjectName("viewerToolbar")
        viewer_toolbar_layout = QtWidgets.QHBoxLayout(viewer_toolbar)
        viewer_toolbar_layout.setContentsMargins(2, 2, 2, 7)
        viewer_title_layout = QtWidgets.QVBoxLayout()
        viewer_title_layout.setContentsMargins(0, 0, 0, 0)
        viewer_title_layout.setSpacing(2)
        viewer_title = QtWidgets.QLabel("3D Model Viewer")
        viewer_title.setObjectName("viewerTitle")
        viewer_subtitle = QtWidgets.QLabel(
            "Inspect the mesh, select boundaries, and review deformation"
        )
        viewer_subtitle.setObjectName("viewerSubtitle")
        viewer_title_layout.addWidget(viewer_title)
        viewer_title_layout.addWidget(viewer_subtitle)
        viewer_toolbar_layout.addLayout(viewer_title_layout)
        viewer_toolbar_layout.addStretch(1)
        viewer_tag = QtWidgets.QLabel("INTERACTIVE VIEW")
        viewer_tag.setObjectName("viewerTag")
        viewer_toolbar_layout.addWidget(
            viewer_tag,
            alignment=QtCore.Qt.AlignmentFlag.AlignVCenter,
        )
        viewer_layout.addWidget(viewer_toolbar)
        self.plotter = QtInteractor(viewer_frame)
        self.plotter.set_background(
            "#151b26" if self._dark_mode else "#f5f7fb"
        )
        self._add_orientation_axes()
        viewer_layout.addWidget(self.plotter.interactor, stretch=1)
        body_layout.addWidget(controls_scroll)
        body_layout.addWidget(viewer_frame, stretch=1)
        root_layout.addLayout(body_layout, stretch=1)

        status_panel = QtWidgets.QFrame()
        status_panel.setObjectName("statusPanel")
        status_layout = QtWidgets.QHBoxLayout(status_panel)
        status_layout.setContentsMargins(14, 8, 14, 8)
        status_layout.setSpacing(12)
        status_key = QtWidgets.QLabel("STATUS")
        status_key.setObjectName("statusKey")
        status_layout.addWidget(status_key)
        initial_status = (
            f"{default_stl_path.name} selected. Generate a preview mesh to continue."
            if default_stl_path.is_file()
            else "Choose an STL file to begin."
        )
        self._status = QtWidgets.QLabel(initial_status)
        self._status.setObjectName("statusMessage")
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
            | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        status_layout.addWidget(self._status, stretch=1)
        root_layout.addWidget(status_panel)
        self.setCentralWidget(container)

    def _connect_signals(self) -> None:
        self._browse_button.clicked.connect(self._browse_for_stl)
        self._stl_path.textChanged.connect(self._on_mesh_inputs_changed)
        self._unit.currentTextChanged.connect(self._on_mesh_inputs_changed)
        self._mesh_size.valueChanged.connect(self._on_mesh_inputs_changed)
        self._mesh_button.clicked.connect(self._generate_preview_mesh)
        self._cancel_mesh_button.clicked.connect(self._cancel_mesh_generation)
        self._select_surface_button.clicked.connect(self._pick_fixed_surface)
        self._select_pressure_button.clicked.connect(self._pick_pressure_surface)
        self._select_point_button.clicked.connect(self._pick_point_node)
        self._add_pressure_button.clicked.connect(self._add_pressure)
        self._add_point_force_button.clicked.connect(self._add_point_force)
        self._save_results_button.clicked.connect(self._save_results)
        self._pressure_value.valueChanged.connect(self._on_pressure_preview_changed)
        self._pressure_unit.currentTextChanged.connect(
            self._on_pressure_preview_changed
        )
        for component in self._force_components.values():
            component.valueChanged.connect(self._on_point_force_preview_changed)
        self._force_unit.currentTextChanged.connect(
            self._on_point_force_preview_changed
        )
        self._remove_load_button.clicked.connect(self._remove_selected_load)
        self._run_button.clicked.connect(self._run_analysis)
        self._theme_toggle.toggled.connect(self._set_dark_mode)
        self._material.currentTextChanged.connect(self._update_material_controls)
        self._modulus_unit.currentTextChanged.connect(self._on_modulus_unit_changed)
        self._youngs_modulus.valueChanged.connect(self._on_material_property_edited)
        self._poisson_ratio.valueChanged.connect(self._on_material_property_edited)
        self._deformation_scale.valueChanged.connect(self._render_deformed_mesh)
        self._displayed_modulus_unit = self._modulus_unit.currentText()
        self._update_material_controls(self._material.currentText())

    @QtCore.Slot(bool)
    def _set_dark_mode(self, dark_mode: bool) -> None:
        if self._dark_mode == dark_mode:
            return
        self._dark_mode = dark_mode
        self._theme_toggle.setText("Light mode" if dark_mode else "Dark mode")
        apply_professional_theme(self, dark_mode=dark_mode)
        self.plotter.set_background(
            "#151b26" if dark_mode else "#f5f7fb"
        )
        self._style_orientation_axes()

        if self._analysis_output is not None:
            self._render_deformed_mesh()
        elif self._surface is not None:
            active_pick_kind = self._active_pick_kind
            self._cancel_picking()
            self._render_surface()
            if active_pick_kind is not None:
                self._toggle_picking(active_pick_kind)

    @QtCore.Slot()
    def _browse_for_stl(self) -> None:
        selected_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Select STL model",
            str(self._workspace_root),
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
        self._surface_region_selector = None
        self._mesh_source_path = None
        self._mesh_source_unit = None
        self._mesh_source_size = None
        self._fixed_region = None
        self._selected_pressure_region = None
        self._pressure_preview_active = False
        self._hover_region_cache.clear()
        self._selected_point_node = None
        self._load_entries.clear()
        self._load_list.clear()
        self._discard_analysis_output()
        self._select_surface_button.setEnabled(False)
        self._select_pressure_button.setEnabled(False)
        self._select_point_button.setEnabled(False)
        self._add_pressure_button.setEnabled(False)
        self._add_point_force_button.setEnabled(False)
        self._remove_load_button.setEnabled(False)
        self._run_button.setEnabled(False)
        self._selection_status.setText("No fixed surface selected")
        self._pressure_selection_status.setText("No pressure surface picked")
        self._point_selection_status.setText("No mesh node picked")
        self._point_force_preview_status.setText(
            "Pick a node and enter a nonzero force to preview it."
        )
        self._clear_viewer()

    def _discard_analysis_output(self) -> None:
        self._analysis_output = None
        self._deformation_scale.setEnabled(False)
        self._save_results_button.setEnabled(False)

    def _clear_viewer(self) -> None:
        self.plotter.clear()
        self._add_orientation_axes()

    def _add_orientation_axes(self) -> None:
        self._axes_actor = self.plotter.add_axes()
        self._style_orientation_axes()

    def _style_orientation_axes(self) -> None:
        color = (0.9, 0.93, 0.97) if self._dark_mode else (0.2, 0.25, 0.33)
        for axis in "XYZ":
            caption = getattr(
                self._axes_actor,
                f"Get{axis}AxisCaptionActor2D",
            )()
            text_property = caption.GetCaptionTextProperty()
            text_property.SetColor(*color)
            text_property.SetBold(True)
            text_property.SetFontSize(14)

    @QtCore.Slot()
    def _generate_preview_mesh(self) -> None:
        stl_path = Path(self._stl_path.text()).expanduser()
        if not stl_path.is_file():
            self._status.setText("Select an existing STL file first.")
            return
        self._cancel_picking()
        self._set_mesh_busy(True)
        self._status.setText("Generating tetrahedral mesh...")

        worker = _MeshWorker(stl_path, self._mesh_size.value())
        worker.signals.succeeded.connect(self._on_mesh_ready)
        worker.signals.failed.connect(self._on_mesh_failed)
        worker.signals.cancelled.connect(self._on_mesh_cancelled)
        self._worker = worker
        self._thread_pool.start(worker)

    def _set_mesh_busy(self, busy: bool) -> None:
        enabled = not busy
        self._mesh_button.setEnabled(enabled)
        self._cancel_mesh_button.setEnabled(busy)
        self._browse_button.setEnabled(enabled)
        self._stl_path.setEnabled(enabled)
        self._unit.setEnabled(enabled)
        self._mesh_size.setEnabled(enabled)
        self._select_surface_button.setEnabled(enabled and self._surface is not None)
        self._select_pressure_button.setEnabled(enabled and self._surface is not None)
        self._select_point_button.setEnabled(enabled and self._surface is not None)
        self._run_button.setEnabled(enabled and self._fixed_region is not None)

    @QtCore.Slot()
    def _cancel_mesh_generation(self) -> None:
        if self._worker is None:
            return
        self._cancel_mesh_button.setEnabled(False)
        self._status.setText("Cancelling mesh generation...")
        self._worker.cancel()

    @QtCore.Slot(object)
    def _on_mesh_ready(self, result: object) -> None:
        worker = self._worker
        self._worker = None
        self._set_mesh_busy(False)
        if not isinstance(result, Mesh):
            self._status.setText("Meshing returned an unexpected result.")
            return

        try:
            region_selector = SurfaceRegionSelector(result)
            surface_faces = region_selector.faces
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
        self._surface_region_selector = region_selector
        self._mesh_source_path = worker.stl_path if worker is not None else None
        self._mesh_source_unit = self._unit.currentText()
        self._mesh_source_size = self._mesh_size.value()
        self._fixed_region = None
        self._selected_pressure_region = None
        self._hover_region_cache.clear()
        self._selected_point_node = None
        self._load_entries.clear()
        self._load_list.clear()
        self._remove_load_button.setEnabled(False)
        self._discard_analysis_output()
        self._select_surface_button.setEnabled(True)
        self._select_pressure_button.setEnabled(True)
        self._select_point_button.setEnabled(True)
        self._selection_status.setText("No fixed surface selected")
        self._pressure_selection_status.setText("No pressure surface picked")
        self._point_selection_status.setText("No mesh node picked")
        self._point_force_preview_status.setText(
            "Pick a node and enter a nonzero force to preview it."
        )
        self._add_pressure_button.setEnabled(False)
        self._add_point_force_button.setEnabled(False)
        self._render_surface(reset_camera=True)
        self._status.setText(
            f"Mesh ready: {len(result.nodes):,} nodes, "
            f"{len(result.tetrahedra):,} tetrahedra. "
            f"Mesh size is in {self._unit.currentText()}."
        )

    @QtCore.Slot(str)
    def _on_mesh_failed(self, message: str) -> None:
        self._worker = None
        self._set_mesh_busy(False)
        self._status.setText(f"Mesh generation failed: {message}")

    @QtCore.Slot()
    def _on_mesh_cancelled(self) -> None:
        self._worker = None
        self._set_mesh_busy(False)
        self._status.setText("Mesh generation cancelled.")

    def _cancel_picking(self) -> None:
        if self._picking_enabled:
            self.plotter.disable_picking()
        self._picking_enabled = False
        self._active_pick_kind = None
        self._stop_fixed_surface_hover()
        self._select_surface_button.setText("Select planar surface")
        self._select_pressure_button.setText("Pick pressure surface")
        self._select_point_button.setText("Pick point-load node")

    def _start_fixed_surface_hover(self) -> None:
        self._viewer.start_fixed_surface_hover(self._set_hovered_fixed_cell)

    def _stop_fixed_surface_hover(self) -> None:
        self._viewer.stop_fixed_surface_hover()
        had_hover = self._hovered_fixed_region is not None
        self._hovered_fixed_region = None
        if had_hover and self._surface is not None:
            self._update_surface_selection_state()
            self.plotter.render()

    def _set_hovered_fixed_cell(self, cell_id: int) -> None:
        selector = self._surface_region_selector
        if selector is None or not 0 <= cell_id < len(self._surface_faces):
            region = None
        else:
            region = self._hover_region_cache.get(cell_id)
            if region is None:
                region = selector.select_coplanar_region(cell_id)
                self._hover_region_cache.update(
                    (region_cell_id, region) for region_cell_id in region.cell_ids
                )
        if (
            self._hovered_fixed_region is not None
            and region is not None
            and self._hovered_fixed_region.cell_ids == region.cell_ids
        ):
            return
        if self._hovered_fixed_region is region:
            return
        self._hovered_fixed_region = region
        self._update_surface_selection_state()
        self.plotter.render()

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
        self._discard_analysis_output()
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
            show_message=False,
            show_point=False,
            left_clicking=True,
            picker="point" if kind == "point" else "cell",
        )
        if kind == "fixed":
            self._start_fixed_surface_hover()

    def _on_pick(self, picked: np.ndarray | None) -> None:
        self.plotter.disable_picking()
        self._picking_enabled = False
        kind = self._active_pick_kind
        self._active_pick_kind = None
        self._stop_fixed_surface_hover()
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
            self._on_point_force_preview_changed()
            self._status.setText("Mesh node selected for the point force.")
            return

        try:
            selector = self._surface_region_selector
            if self._surface is None or selector is None:
                raise ValueError("boundary surface is unavailable")
            seed_cell_id = nearest_surface_cell_id(self._surface, picked)
            region = selector.select_coplanar_region(seed_cell_id)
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
            self._pressure_preview_active = True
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

    def _surface_viewer_state(self) -> SurfaceViewerState | None:
        if self._mesh is None or self._surface is None:
            return None
        point_forces = tuple(
            entry.point_force
            for entry in self._load_entries
            if entry.point_force is not None
        )
        pressures = tuple(
            entry.pressure
            for entry in self._load_entries
            if entry.pressure is not None
        )
        return SurfaceViewerState(
            mesh=self._mesh,
            surface=self._surface,
            surface_faces=self._surface_faces,
            fixed_region=self._fixed_region,
            selected_pressure_region=self._selected_pressure_region,
            hovered_fixed_region=self._hovered_fixed_region,
            point_forces=point_forces,
            pressures=pressures,
            point_force_preview=self._current_point_force_preview(),
            pressure_preview=self._current_pressure_preview(),
            dark_mode=self._dark_mode,
        )

    def _render_surface(self, *, reset_camera: bool = False) -> None:
        state = self._surface_viewer_state()
        if state is None:
            return
        self._clear_viewer()
        self._viewer.render_surface(state)
        if reset_camera:
            self.plotter.reset_camera()

    def _update_surface_selection_state(self) -> None:
        state = self._surface_viewer_state()
        if state is not None:
            self._viewer.update_selection_state(state)

    def _current_pressure_preview(self) -> SurfacePressureInput | None:
        region = self._selected_pressure_region
        magnitude = self._pressure_value.value()
        if not self._pressure_preview_active or region is None or magnitude == 0:
            return None
        return SurfacePressureInput(
            region=region,
            magnitude=magnitude,
            unit=self._pressure_unit.currentText(),
        )

    @QtCore.Slot()
    def _on_pressure_preview_changed(self, *_: object) -> None:
        if self._selected_pressure_region is None:
            return
        self._pressure_preview_active = True
        if self._analysis_output is not None:
            self._render_deformed_mesh()
        elif self._surface is not None:
            self._render_surface()

    def _current_point_force_preview(self) -> PointForceInput | None:
        if self._selected_point_node is None:
            return None
        return PointForceInput(
            node_id=self._selected_point_node,
            components=(
                self._force_components["x"].value(),
                self._force_components["y"].value(),
                self._force_components["z"].value(),
            ),
            unit=self._force_unit.currentText(),
        )

    def _on_point_force_preview_changed(self, *_: object) -> None:
        if self._updating_point_force_fields:
            return
        preview_force = self._current_point_force_preview()
        if preview_force is None:
            self._point_force_preview_status.setText(
                "Pick a node and enter a nonzero force to preview it."
            )
            return

        if any(preview_force.components):
            components = ", ".join(
                f"{component:g}" for component in preview_force.components
            )
            self._point_force_preview_status.setText(
                f"Previewing ({components}) {preview_force.unit} at node "
                f"{preview_force.node_id}. Add point force to apply it."
            )
        else:
            self._point_force_preview_status.setText(
                f"Node {preview_force.node_id} selected. Enter a nonzero "
                "force component to preview its direction."
            )

        if self._analysis_output is not None:
            self._render_deformed_mesh()
        elif self._surface is not None:
            self._render_surface()

    @QtCore.Slot(str)
    def _update_material_controls(self, material_name: str) -> None:
        self._custom_material_form.setEnabled(True)
        if material_name == "custom":
            return

        material = get_material(material_name)
        modulus_scale = modulus_to_pascals(
            1.0,
            self._modulus_unit.currentText(),
        )
        self._set_displayed_material_properties(
            material.youngs_modulus / modulus_scale,
            material.poisson_ratio,
        )

    @QtCore.Slot(str)
    def _on_modulus_unit_changed(self, unit: str) -> None:
        previous_unit = self._displayed_modulus_unit
        self._displayed_modulus_unit = unit
        if previous_unit == unit:
            return
        if self._material.currentText() != "custom":
            self._update_material_controls(self._material.currentText())
            return

        modulus_pa = modulus_to_pascals(
            self._youngs_modulus.value(),
            previous_unit,
        )
        new_scale = modulus_to_pascals(1.0, unit)
        self._set_displayed_material_properties(
            modulus_pa / new_scale,
            self._poisson_ratio.value(),
        )

    @QtCore.Slot(float)
    def _on_material_property_edited(self, _value: float) -> None:
        if (
            not self._updating_material_fields
            and self._material.currentText() != "custom"
        ):
            self._material.setCurrentText("custom")

    def _set_displayed_material_properties(
        self,
        youngs_modulus: float,
        poisson_ratio: float,
    ) -> None:
        self._updating_material_fields = True
        try:
            self._youngs_modulus.setValue(youngs_modulus)
            self._poisson_ratio.setValue(poisson_ratio)
        finally:
            self._updating_material_fields = False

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
            self._save_results_button,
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
            self._save_results_button.setEnabled(
                self._analysis_output is not None and self._save_worker is None
            )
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
        self._pressure_preview_active = False
        self._discard_analysis_output()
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
        self._updating_point_force_fields = True
        try:
            for component in self._force_components.values():
                component.setValue(0.0)
        finally:
            self._updating_point_force_fields = False
        self._point_force_preview_status.setText(
            "Force added. Enter components to preview another."
        )
        self._discard_analysis_output()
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
        self._discard_analysis_output()
        self._render_surface()
        self._status.setText("Selected load removed.")

    @QtCore.Slot()
    def _save_results(self) -> None:
        analysis = self._analysis_output
        if analysis is None:
            self._status.setText("Run an analysis before saving results.")
            return
        stl_path = Path(self._stl_path.text()).expanduser()
        default_output = stl_path.with_name(f"{stl_path.stem}_results.npz")
        selected_path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Save FEA results",
            str(default_output),
            "NumPy result archive (*.npz)",
        )
        if not selected_path:
            return
        destination = Path(selected_path).expanduser()
        if not destination.suffix:
            destination = destination.with_suffix(".npz")
        elif destination.suffix.lower() != ".npz":
            self._status.setText("Choose an output path ending in .npz.")
            return

        worker = _SaveResultsWorker(analysis, destination)
        worker.signals.succeeded.connect(self._on_results_saved)
        worker.signals.failed.connect(self._on_results_save_failed)
        self._save_worker = worker
        self._save_results_button.setEnabled(False)
        self._status.setText("Saving analysis results...")
        self._thread_pool.start(worker)

    @QtCore.Slot(str)
    def _on_results_saved(self, output_path: str) -> None:
        self._save_worker = None
        self._save_results_button.setEnabled(
            self._analysis_output is not None and self._analysis_worker is None
        )
        self._status.setText(f"Results saved to {output_path}.")

    @QtCore.Slot(str)
    def _on_results_save_failed(self, message: str) -> None:
        self._save_worker = None
        self._save_results_button.setEnabled(
            self._analysis_output is not None and self._analysis_worker is None
        )
        self._status.setText(f"Could not save results: {message}")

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

        worker = _AnalysisWorker(
            self._mesh,
            self._unit.currentText(),
            material,
            boundary_conditions,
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
        self._status.setText("Analysis complete. Click Save results... to export it.")

    @QtCore.Slot(str)
    def _on_analysis_failed(self, message: str) -> None:
        self._analysis_worker = None
        self._set_analysis_busy(False)
        self._status.setText(f"Analysis failed: {message}")

    @QtCore.Slot(float)
    def _render_deformed_mesh(self, scale: float | None = None) -> None:
        output = self._analysis_output
        state = self._surface_viewer_state()
        if output is None or state is None:
            return
        display_scale = self._deformation_scale.value() if scale is None else scale
        self._clear_viewer()
        self._viewer.render_deformed_mesh(
            output.mesh,
            output.result.displacements,
            display_scale,
            state,
        )

    def closeEvent(self, event: QtCore.QEvent) -> None:
        if self._worker is not None:
            self._worker.cancel()
        self.plotter.close()
        super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    application = QtWidgets.QApplication(argv if argv is not None else sys.argv)
    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
