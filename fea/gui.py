"""Local desktop setup window for STL-based finite element analysis."""

from __future__ import annotations

import os
import signal
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
from pyvistaqt import QtInteractor

from .gui_model import (
    FixedSupportInput,
    PointForceInput,
    SurfacePressureInput,
    build_boundary_conditions,
    custom_material,
)
from .gui_theme import (
    DEFAULT_THEME_ID,
    THEME_PALETTES,
    apply_professional_theme,
    get_theme_palette,
)
from .gui_workers import _AnalysisWorker, _MeshWorker, _SaveResultsWorker
from .gui_viewer import (
    SurfaceViewer,
    SurfaceViewerState,
    deformed_mesh_grid,
    load_stl_polydata,
    nearest_mesh_node_id,
    nearest_surface_cell_id,
    reset_camera_y_up,
    surface_polydata,
)
from .materials import get_material
from .meshing import Mesh
from .runner import AnalysisOutput, nodal_shear_and_bending_moment, source_unit_scale
from .solver import nodal_von_mises as calculate_von_mises
from .surface_selection import SurfaceRegion, SurfaceRegionSelector
from .units import modulus_to_pascals, pressure_to_pascals


@dataclass(frozen=True)
class _FixtureEntry:
    label: str
    support: FixedSupportInput


class _TrimmedDoubleSpinBox(QtWidgets.QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:
        text = super().textFromValue(value)
        decimal_point = self.locale().decimalPoint()
        if decimal_point in text:
            text = text.rstrip("0").rstrip(decimal_point)
        return text


class _PanelWheelEventFilter(QtCore.QObject):
    def __init__(
        self,
        scroll_area: QtWidgets.QScrollArea,
    ) -> None:
        super().__init__(scroll_area)
        self._scroll_area = scroll_area

    def eventFilter(
        self,
        watched: QtCore.QObject,
        event: QtCore.QEvent,
    ) -> bool:
        if (
            event.type() == QtCore.QEvent.Type.Wheel
            and isinstance(event, QtGui.QWheelEvent)
        ):
            self._scroll_area.wheelEvent(event)
            return True
        return super().eventFilter(watched, event)


class MainWindow(QtWidgets.QMainWindow):
    """Interactive STL mesh setup with connected planar surface selection."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FEA Solver | Analysis Workbench")
        self.resize(1440, 900)
        self.setMinimumSize(1080, 700)
        self._workspace_root = Path(__file__).resolve().parents[1]

        self._mesh: Mesh | None = None
        self._stl_surface: pv.PolyData | None = None
        self._stl_preview_path: Path | None = None
        self._surface: pv.PolyData | None = None
        self._surface_faces: tuple[tuple[int, int, int], ...] = ()
        self._surface_region_selector: SurfaceRegionSelector | None = None
        self._mesh_source_path: Path | None = None
        self._mesh_source_unit: str | None = None
        self._mesh_source_size: float | None = None
        self._fixed_entries: list[_FixtureEntry] = []
        self._editing_fixture_index: int | None = None
        self._editing_fixture_region: SurfaceRegion | None = None
        self._selected_pressure_region: SurfaceRegion | None = None
        self._pressure_preview_active = False
        self._active_load_preview: str | None = None
        self._pressure_entries: list[SurfacePressureInput] = []
        self._editing_pressure_index: int | None = None
        self._selected_point_node: int | None = None
        self._point_force_entries: list[PointForceInput] = []
        self._editing_point_force_index: int | None = None
        self._measurement_node_ids: list[int] = []
        self._probe_marker: tuple[str, int] | None = None
        self._worker: _MeshWorker | None = None
        self._analysis_worker: _AnalysisWorker | None = None
        self._save_worker: _SaveResultsWorker | None = None
        self._analysis_output: AnalysisOutput | None = None
        self._displayed_result_grid: pv.UnstructuredGrid | None = None
        self._active_pick_kind: str | None = None
        self._hovered_surface_region: SurfaceRegion | None = None
        self._hovered_point_node: int | None = None
        self._hover_region_cache: dict[int, SurfaceRegion] = {}
        self._thread_pool = QtCore.QThreadPool.globalInstance()
        self._picking_enabled = False
        self._updating_material_fields = False
        self._updating_point_force_fields = False
        self._theme_id = DEFAULT_THEME_ID
        self._animation_frame_index = 0
        self._transient_displacement_clim = 0.0
        self._animation_timer = QtCore.QTimer(self)
        self._animation_timer.setInterval(50)

        self._build_widgets()
        self._viewer = SurfaceViewer(self.plotter)
        apply_professional_theme(self, self._theme_id)
        self._connect_signals()
        self._refresh_stl_preview(update_status=False)

    @property
    def _dark_mode(self) -> bool:
        return get_theme_palette(self._theme_id).is_dark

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
            "Linear-elastic static and transient analysis from STL to results"
        )
        app_subtitle.setObjectName("appSubtitle")
        brand_copy_layout.addWidget(eyebrow)
        brand_copy_layout.addWidget(app_title)
        brand_copy_layout.addWidget(app_subtitle)
        header_layout.addWidget(brand_copy)
        header_layout.addStretch(1)
        theme_label = QtWidgets.QLabel("Theme:")
        theme_label.setObjectName("themeLabel")
        header_layout.addWidget(
            theme_label,
            alignment=QtCore.Qt.AlignmentFlag.AlignVCenter,
        )
        self._theme_selector = QtWidgets.QComboBox()
        self._theme_selector.setObjectName("themeSelector")
        for palette in THEME_PALETTES:
            self._theme_selector.addItem(palette.label, palette.theme_id)
        self._theme_selector.setCurrentIndex(
            self._theme_selector.findData(self._theme_id)
        )
        header_layout.addWidget(
            self._theme_selector,
            alignment=QtCore.Qt.AlignmentFlag.AlignVCenter,
        )
        header_badge = QtWidgets.QLabel("STATIC / TRANSIENT")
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
        controls.setMinimumWidth(440)
        controls.setMaximumWidth(488)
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
        mesh_button_row.addWidget(self._mesh_button, stretch=2)
        mesh_button_row.addWidget(self._cancel_mesh_button, stretch=1)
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
        self._modulus_unit.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Minimum,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self._poisson_ratio = _TrimmedDoubleSpinBox()
        self._poisson_ratio.setRange(-0.999999, 0.499999)
        self._poisson_ratio.setDecimals(6)
        self._poisson_ratio.setValue(0.3)
        self._density = _TrimmedDoubleSpinBox()
        self._density.setRange(0.0, 1_000_000_000.0)
        self._density.setDecimals(3)
        self._density.setValue(0.0)
        self._density.setSuffix(" kg/m^3")
        self._density.setToolTip(
            "Required when time-stepping uses a custom material"
        )
        self._density_label = QtWidgets.QLabel("Density:")
        modulus_row = QtWidgets.QHBoxLayout()
        modulus_row.addWidget(self._youngs_modulus, stretch=1)
        modulus_row.addWidget(self._modulus_unit)
        self._custom_material_form = QtWidgets.QWidget()
        custom_form_layout = QtWidgets.QFormLayout(self._custom_material_form)
        custom_form_layout.setContentsMargins(0, 0, 0, 0)
        custom_form_layout.addRow("Young's modulus:", modulus_row)
        custom_form_layout.addRow("Poisson's ratio:", self._poisson_ratio)
        custom_form_layout.addRow(self._density_label, self._density)
        material_layout.addRow("Preset:", self._material)
        material_layout.addRow(self._custom_material_form)
        controls_layout.addWidget(material_group)

        analysis_method_layout = QtWidgets.QFormLayout()
        self._analysis_method = QtWidgets.QComboBox()
        self._analysis_method.addItem("Linear static", "static")
        self._analysis_method.addItem("Time-stepping", "transient")
        analysis_method_layout.addRow("Method:", self._analysis_method)
        controls_layout.addLayout(analysis_method_layout)

        selection_group = QtWidgets.QGroupBox("Fixed support")
        selection_group.setObjectName("fixedSupportSection")
        selection_layout = QtWidgets.QVBoxLayout(selection_group)
        self._select_surface_button = QtWidgets.QPushButton("Add fixed surface")
        self._select_surface_button.setEnabled(False)

        axes_row = QtWidgets.QHBoxLayout()
        axes_label = QtWidgets.QLabel("Fixed axes:")
        self._fix_axes: dict[str, QtWidgets.QCheckBox] = {}
        axes_row.addWidget(axes_label)
        for axis in ("X", "Y", "Z"):
            checkbox = QtWidgets.QCheckBox(axis)
            checkbox.setChecked(True)
            self._fix_axes[axis.lower()] = checkbox
            axes_row.addWidget(checkbox)
        axes_row.addStretch(1)

        self._selection_status = QtWidgets.QLabel("No fixed surface selected")
        self._selection_status.setWordWrap(True)
        fixture_edit_row = QtWidgets.QHBoxLayout()
        self._save_fixture_button = QtWidgets.QPushButton("Save fixture")
        self._save_fixture_button.setVisible(False)
        self._cancel_fixture_edit_button = QtWidgets.QPushButton("Cancel edit")
        self._cancel_fixture_edit_button.setVisible(False)
        fixture_edit_row.addWidget(self._save_fixture_button, stretch=2)
        fixture_edit_row.addWidget(self._cancel_fixture_edit_button, stretch=1)

        selection_layout.addWidget(self._select_surface_button)
        selection_layout.addLayout(axes_row)
        selection_layout.addWidget(self._selection_status)
        selection_layout.addLayout(fixture_edit_row)
        self._fixed_list, self._edit_fixture_button, self._remove_fixture_button = (
            self._build_entry_list_controls(selection_layout, max_height=84)
        )
        self._selection_instructions = QtWidgets.QLabel(
            "Pick a planar surface to constrain the checked axes (X, Y, Z). "
            "Select an entry to edit its surface or axes."
        )
        self._selection_instructions.setWordWrap(True)
        selection_layout.addWidget(self._selection_instructions)
        controls_layout.addWidget(selection_group)

        pressure_group = QtWidgets.QGroupBox("Pressure load")
        pressure_group.setObjectName("pressureLoadSection")
        self._pressure_group = pressure_group
        pressure_layout = QtWidgets.QVBoxLayout(pressure_group)
        self._select_pressure_button = QtWidgets.QPushButton("Pick pressure surface")
        self._select_pressure_button.setEnabled(False)
        pressure_instructions = QtWidgets.QLabel(
            "Positive magnitude follows the outward normal or positive axis; "
            "negative magnitude reverses it."
        )
        pressure_instructions.setWordWrap(True)
        self._pressure_selection_status = QtWidgets.QLabel("No pressure surface picked")
        self._pressure_selection_status.setWordWrap(True)
        pressure_direction_row = QtWidgets.QHBoxLayout()
        pressure_direction_label = QtWidgets.QLabel("Direction:")
        self._pressure_direction = QtWidgets.QComboBox()
        self._pressure_direction.addItem("Normal to surface", "normal")
        self._pressure_direction.addItem("X axis", "x")
        self._pressure_direction.addItem("Y axis", "y")
        self._pressure_direction.addItem("Z axis", "z")
        pressure_direction_row.addWidget(pressure_direction_label)
        pressure_direction_row.addWidget(self._pressure_direction, stretch=1)
        pressure_row = QtWidgets.QHBoxLayout()
        self._pressure_value = _TrimmedDoubleSpinBox()
        self._pressure_value.setRange(-1e15, 1e15)
        self._pressure_value.setDecimals(6)
        self._pressure_unit = QtWidgets.QComboBox()
        self._pressure_unit.addItems(("MPa", "kPa", "Pa", "psi"))
        pressure_row.addWidget(self._pressure_value, stretch=1)
        pressure_row.addWidget(self._pressure_unit)
        pressure_action_row = QtWidgets.QHBoxLayout()
        self._add_pressure_button = QtWidgets.QPushButton("Add normal pressure")
        self._add_pressure_button.setEnabled(False)
        self._cancel_pressure_edit_button = QtWidgets.QPushButton("Cancel edit")
        self._cancel_pressure_edit_button.setVisible(False)
        pressure_action_row.addWidget(self._add_pressure_button, stretch=2)
        pressure_action_row.addWidget(self._cancel_pressure_edit_button, stretch=1)
        pressure_layout.addWidget(self._select_pressure_button)
        pressure_layout.addWidget(pressure_instructions)
        pressure_layout.addWidget(self._pressure_selection_status)
        pressure_layout.addLayout(pressure_direction_row)
        pressure_layout.addLayout(pressure_row)
        pressure_layout.addLayout(pressure_action_row)
        (
            self._pressure_list,
            self._edit_pressure_button,
            self._remove_pressure_button,
        ) = self._build_entry_list_controls(pressure_layout, max_height=96)
        controls_layout.addWidget(pressure_group)

        point_load_group = QtWidgets.QGroupBox("Point load")
        point_load_group.setObjectName("pointLoadSection")
        self._point_load_group = point_load_group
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
        point_action_row = QtWidgets.QHBoxLayout()
        self._add_point_force_button = QtWidgets.QPushButton("Add point force")
        self._add_point_force_button.setEnabled(False)
        self._cancel_point_edit_button = QtWidgets.QPushButton("Cancel edit")
        self._cancel_point_edit_button.setVisible(False)
        point_action_row.addWidget(self._add_point_force_button, stretch=2)
        point_action_row.addWidget(self._cancel_point_edit_button, stretch=1)
        self._point_force_preview_status = QtWidgets.QLabel(
            "Pick a node and enter a nonzero force to preview it."
        )
        self._point_force_preview_status.setWordWrap(True)
        self._point_force_preview_status.setObjectName("previewStatus")
        point_load_layout.addWidget(self._select_point_button)
        point_load_layout.addWidget(self._point_selection_status)
        point_load_layout.addLayout(force_form)
        point_load_layout.addWidget(self._point_force_preview_status)
        point_load_layout.addLayout(point_action_row)
        (
            self._point_force_list,
            self._edit_point_force_button,
            self._remove_point_force_button,
        ) = self._build_entry_list_controls(point_load_layout, max_height=96)
        controls_layout.addWidget(point_load_group)

        measurement_group = QtWidgets.QGroupBox("Measure distance")
        measurement_layout = QtWidgets.QVBoxLayout(measurement_group)
        self._measure_button = QtWidgets.QPushButton("Measure distance")
        self._measure_button.setEnabled(False)
        self._measurement_status = QtWidgets.QLabel(
            "Pick two mesh nodes; distance uses the selected STL length unit."
        )
        self._measurement_status.setWordWrap(True)
        measurement_layout.addWidget(self._measure_button)
        measurement_layout.addWidget(self._measurement_status)
        controls_layout.addWidget(measurement_group)

        probe_group = QtWidgets.QGroupBox("Probe results")
        probe_layout = QtWidgets.QVBoxLayout(probe_group)
        probe_form = QtWidgets.QFormLayout()
        self._probe_entity = QtWidgets.QComboBox()
        self._probe_entity.addItem("Node", "node")
        self._probe_entity.addItem("Element", "element")
        self._probe_quantity = QtWidgets.QComboBox()
        self._probe_quantity.addItem("Displacement", "displacement")
        self._probe_quantity.addItem("Stress", "stress")
        self._probe_stress_unit = QtWidgets.QComboBox()
        self._probe_stress_unit.addItems(("MPa", "kPa", "Pa", "psi"))
        self._probe_stress_unit_label = QtWidgets.QLabel("Stress unit:")
        probe_form.addRow("Probe:", self._probe_entity)
        probe_form.addRow("Result:", self._probe_quantity)
        probe_form.addRow(self._probe_stress_unit_label, self._probe_stress_unit)
        self._probe_button = QtWidgets.QPushButton("Probe results")
        self._probe_button.setEnabled(False)
        self._probe_status = QtWidgets.QLabel(
            "Run an analysis to probe node or element results."
        )
        self._probe_status.setWordWrap(True)
        self._probe_table = QtWidgets.QTableWidget(0, 5)
        self._probe_table.setHorizontalHeaderLabels(
            ("Entity", "Result", "Components", "Magnitude / Von Mises", "Unit")
        )
        self._probe_table.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._probe_table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows
        )
        self._probe_table.setMaximumHeight(160)
        self._probe_clear_button = QtWidgets.QPushButton("Clear probe table")
        self._probe_clear_button.setEnabled(False)
        probe_layout.addLayout(probe_form)
        probe_layout.addWidget(self._probe_button)
        probe_layout.addWidget(self._probe_status)
        probe_layout.addWidget(self._probe_table)
        probe_layout.addWidget(self._probe_clear_button)

        self._reset_boundaries_button = QtWidgets.QPushButton(
            "Reset all loads && fixtures"
        )
        self._reset_boundaries_button.setObjectName("cancelAction")
        self._reset_boundaries_button.setEnabled(False)
        controls_layout.addWidget(self._reset_boundaries_button)

        self._run_button = QtWidgets.QPushButton("Run analysis")
        self._run_button.setObjectName("primaryAction")
        self._run_button.setEnabled(False)
        controls_layout.addWidget(self._run_button)

        deformation_group = QtWidgets.QGroupBox("Results")
        deformation_layout = QtWidgets.QFormLayout(deformation_group)
        self._result_field = QtWidgets.QComboBox()
        self._result_field.addItem("Displacement (m)", "displacement")
        self._result_field.addItem("Von Mises stress (MPa)", "stress")
        self._result_field.addItem("Shear force (N)", "shear_force")
        self._result_field.addItem("Bending moment (N*m)", "bending_moment")
        self._result_field.setEnabled(False)
        deformation_layout.addRow("Color field:", self._result_field)
        self._animation_button = QtWidgets.QPushButton("Play")
        self._animation_button.setEnabled(False)
        self._animation_slider = QtWidgets.QSlider(
            QtCore.Qt.Orientation.Horizontal
        )
        self._animation_slider.setRange(0, 0)
        self._animation_slider.setEnabled(False)
        self._animation_time = QtWidgets.QLabel("Time: --")
        deformation_layout.addRow(self._animation_button)
        deformation_layout.addRow("Time step:", self._animation_slider)
        deformation_layout.addRow(self._animation_time)
        self._deformation_scale = _TrimmedDoubleSpinBox()
        self._deformation_scale.setRange(1e-6, 1_000_000.0)
        self._deformation_scale.setDecimals(6)
        self._deformation_scale.setValue(1.0)
        self._deformation_scale.setEnabled(False)
        deformation_layout.addRow("Display exaggeration:", self._deformation_scale)
        self._save_results_button = QtWidgets.QPushButton("Save results...")
        self._save_results_button.setObjectName("saveResultsButton")
        self._save_results_button.setEnabled(False)
        deformation_layout.addRow(self._save_results_button)
        controls_layout.addWidget(deformation_group)
        controls_layout.addWidget(probe_group)

        controls_layout.addStretch(1)

        controls_scroll = QtWidgets.QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        controls_scroll.setMinimumWidth(458)
        controls_scroll.setMaximumWidth(506)
        controls_scroll.setWidget(controls)
        self._panel_wheel_filter = _PanelWheelEventFilter(controls_scroll)
        for input_widget in (
            *controls.findChildren(QtWidgets.QComboBox),
            *controls.findChildren(QtWidgets.QAbstractSpinBox),
            *controls.findChildren(QtWidgets.QLineEdit),
        ):
            input_widget.installEventFilter(self._panel_wheel_filter)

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
        self.plotter.set_background(get_theme_palette(self._theme_id).viewer_bg)
        self.plotter.camera.up = (0.0, 1.0, 0.0)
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
        self._save_fixture_button.clicked.connect(self._save_edited_fixture)
        self._cancel_fixture_edit_button.clicked.connect(self._cancel_fixture_edit)
        for checkbox in self._fix_axes.values():
            checkbox.toggled.connect(lambda _checked: self._update_fixture_controls())
        self._edit_fixture_button.clicked.connect(self._edit_selected_fixture)
        self._remove_fixture_button.clicked.connect(self._remove_selected_fixture)
        self._fixed_list.itemDoubleClicked.connect(
            lambda _item: self._edit_selected_fixture()
        )
        self._select_pressure_button.clicked.connect(self._pick_pressure_surface)
        self._select_point_button.clicked.connect(self._pick_point_node)
        self._measure_button.clicked.connect(self._toggle_measurement)
        self._probe_button.clicked.connect(self._toggle_probe)
        self._probe_clear_button.clicked.connect(self._clear_probe_table)
        self._probe_entity.currentIndexChanged.connect(
            self._on_probe_entity_changed
        )
        self._probe_quantity.currentIndexChanged.connect(
            self._update_probe_quantity_controls
        )
        self._add_pressure_button.clicked.connect(self._add_pressure)
        self._cancel_pressure_edit_button.clicked.connect(self._cancel_pressure_edit)
        self._edit_pressure_button.clicked.connect(self._edit_selected_pressure)
        self._remove_pressure_button.clicked.connect(self._remove_selected_pressure)
        self._pressure_list.itemDoubleClicked.connect(
            lambda _item: self._edit_selected_pressure()
        )
        self._add_point_force_button.clicked.connect(self._add_point_force)
        self._cancel_point_edit_button.clicked.connect(self._cancel_point_edit)
        self._edit_point_force_button.clicked.connect(self._edit_selected_point_force)
        self._remove_point_force_button.clicked.connect(self._remove_selected_point_force)
        self._point_force_list.itemDoubleClicked.connect(
            lambda _item: self._edit_selected_point_force()
        )
        self._save_results_button.clicked.connect(self._save_results)
        self._pressure_direction.currentIndexChanged.connect(
            self._on_pressure_direction_changed
        )
        self._pressure_value.valueChanged.connect(self._on_pressure_preview_changed)
        self._pressure_unit.currentTextChanged.connect(
            self._on_pressure_preview_changed
        )
        for component in self._force_components.values():
            component.valueChanged.connect(self._on_point_force_preview_changed)
        self._force_unit.currentTextChanged.connect(
            self._on_point_force_preview_changed
        )
        self._reset_boundaries_button.clicked.connect(
            self._reset_all_loads_and_fixtures
        )
        self._run_button.clicked.connect(self._run_analysis)
        self._analysis_method.currentIndexChanged.connect(
            self._update_transient_material_controls
        )
        self._animation_button.clicked.connect(self._toggle_transient_animation)
        self._animation_slider.valueChanged.connect(
            self._on_animation_frame_changed
        )
        self._animation_timer.timeout.connect(self._advance_transient_animation)
        self._theme_selector.currentIndexChanged.connect(self._on_theme_changed)
        self._material.currentTextChanged.connect(self._update_material_controls)
        self._modulus_unit.currentTextChanged.connect(self._on_modulus_unit_changed)
        self._youngs_modulus.valueChanged.connect(self._on_material_property_edited)
        self._poisson_ratio.valueChanged.connect(self._on_material_property_edited)
        self._result_field.currentIndexChanged.connect(self._on_result_field_changed)
        self._deformation_scale.valueChanged.connect(self._render_deformed_mesh)
        self._displayed_modulus_unit = self._modulus_unit.currentText()
        self._update_material_controls(self._material.currentText())
        self._update_transient_material_controls()
        self._update_probe_quantity_controls()
        application = QtWidgets.QApplication.instance()
        if application is not None:
            application.focusChanged.connect(self._on_load_editor_focus_changed)

    @QtCore.Slot(int)
    def _on_theme_changed(self, _index: int) -> None:
        theme_id = self._theme_selector.currentData()
        if isinstance(theme_id, str):
            self._set_theme(theme_id)

    def _set_theme(self, theme_id: str) -> None:
        if self._theme_id == theme_id:
            return
        palette = apply_professional_theme(self, theme_id)
        self._theme_id = palette.theme_id
        selector_index = self._theme_selector.findData(palette.theme_id)
        if selector_index >= 0 and self._theme_selector.currentIndex() != selector_index:
            self._theme_selector.blockSignals(True)
            self._theme_selector.setCurrentIndex(selector_index)
            self._theme_selector.blockSignals(False)
        self.plotter.set_background(palette.viewer_bg)
        self._style_orientation_axes()

        if self._analysis_output is not None:
            self._render_deformed_mesh()
        elif self._surface is not None:
            active_pick_kind = self._active_pick_kind
            self._cancel_picking()
            self._render_surface()
            if active_pick_kind == "measure":
                self._start_model_picking("measure")
            elif active_pick_kind is not None:
                self._toggle_picking(active_pick_kind)
        elif self._stl_surface is not None:
            self._render_stl_preview()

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
            if self._stl_surface is not None:
                self._status.setText("STL selected. Generate a preview mesh to continue.")

    def _on_mesh_inputs_changed(self, *_: object) -> None:
        if self._mesh is not None:
            self._clear_preview_mesh()
            self._status.setText(
                "Mesh inputs changed. Generate a new preview before continuing."
            )
            return
        self._refresh_stl_preview(update_status=False)

    def _refresh_stl_preview(self, *, update_status: bool = True) -> None:
        raw_path = self._stl_path.text().strip()
        if not raw_path:
            if self._stl_surface is not None or self._stl_preview_path is not None:
                self._stl_surface = None
                self._stl_preview_path = None
                self._clear_viewer()
            return

        stl_path = Path(raw_path).expanduser()
        if self._stl_preview_path == stl_path and self._stl_surface is not None:
            return
        if not stl_path.is_file():
            if self._stl_surface is not None or self._stl_preview_path is not None:
                self._stl_surface = None
                self._stl_preview_path = None
                self._clear_viewer()
            return

        try:
            stl_surface = load_stl_polydata(stl_path)
        except ValueError as exc:
            self._stl_surface = None
            self._stl_preview_path = None
            self._clear_viewer()
            if update_status:
                self._status.setText(f"Could not preview STL: {exc}")
            return

        self._stl_surface = stl_surface
        self._stl_preview_path = stl_path
        if self._surface is None and self._analysis_output is None:
            self._render_stl_preview(reset_camera=True)

    def _render_stl_preview(self, *, reset_camera: bool = False) -> None:
        if self._stl_surface is None:
            return
        self._clear_viewer()
        self._viewer.render_stl(self._stl_surface, dark_mode=self._dark_mode)
        if reset_camera:
            reset_camera_y_up(self.plotter)

    def _selected_fixed_axes(self) -> tuple[bool, bool, bool]:
        return (
            self._fix_axes["x"].isChecked(),
            self._fix_axes["y"].isChecked(),
            self._fix_axes["z"].isChecked(),
        )

    @staticmethod
    def _format_axes(axes: tuple[bool, bool, bool]) -> str:
        labels = [name for name, fixed in zip(("X", "Y", "Z"), axes) if fixed]
        return ", ".join(labels) if labels else "none"

    def _format_fixture_label(self, support: FixedSupportInput) -> str:
        return (
            f"Fixed ({self._format_axes(support.axes)}): "
            f"{len(support.region.node_ids):,} nodes"
        )

    @property
    def _fixed_region(self) -> SurfaceRegion | None:
        return self._fixed_entries[0].support.region if self._fixed_entries else None

    @_fixed_region.setter
    def _fixed_region(self, value: SurfaceRegion | None) -> None:
        self._fixed_entries.clear()
        self._fixed_list.clear()
        self._editing_fixture_index = None
        self._editing_fixture_region = None
        if value is not None:
            support = FixedSupportInput(
                region=value,
                axes=self._selected_fixed_axes(),
            )
            entry = _FixtureEntry(
                label=self._format_fixture_label(support),
                support=support,
            )
            self._fixed_entries.append(entry)
            self._fixed_list.addItem(entry.label)
        self._update_fixture_controls()

    def _update_fixture_controls(self) -> None:
        has_fixtures = bool(self._fixed_entries)
        editing = self._editing_fixture_index is not None
        self._edit_fixture_button.setEnabled(has_fixtures and not editing)
        self._remove_fixture_button.setEnabled(has_fixtures)
        self._save_fixture_button.setVisible(editing)
        self._save_fixture_button.setEnabled(
            editing and self._editing_fixture_region is not None
        )
        self._cancel_fixture_edit_button.setVisible(editing)
        self._cancel_fixture_edit_button.setEnabled(editing)
        if not self._picking_enabled or self._active_pick_kind != "fixed":
            self._select_surface_button.setText(
                "Re-pick fixture surface" if editing else "Add fixed surface"
            )
        if editing and self._editing_fixture_region is not None:
            region = self._editing_fixture_region
            self._selection_status.setText(
                f"Editing fixture: {len(region.node_ids):,} nodes "
                f"({self._format_axes(self._selected_fixed_axes())})."
            )
        elif has_fixtures:
            total_nodes = len(
                {
                    node_id
                    for entry in self._fixed_entries
                    for node_id in entry.support.region.node_ids
                }
            )
            self._selection_status.setText(
                f"{len(self._fixed_entries)} fixed support(s), "
                f"{total_nodes:,} unique node(s)."
            )
        else:
            self._selection_status.setText("No fixed surface selected")

    @staticmethod
    def _build_entry_list_controls(
        parent_layout: QtWidgets.QVBoxLayout,
        *,
        max_height: int,
    ) -> tuple[QtWidgets.QListWidget, QtWidgets.QPushButton, QtWidgets.QPushButton]:
        list_widget = QtWidgets.QListWidget()
        list_widget.setMaximumHeight(max_height)
        list_widget.setWordWrap(True)
        list_widget.setTextElideMode(QtCore.Qt.TextElideMode.ElideNone)
        action_row = QtWidgets.QHBoxLayout()
        edit_button = QtWidgets.QPushButton("Edit selected")
        edit_button.setEnabled(False)
        remove_button = QtWidgets.QPushButton("Remove selected")
        remove_button.setEnabled(False)
        action_row.addWidget(edit_button)
        action_row.addWidget(remove_button)
        parent_layout.addWidget(list_widget)
        parent_layout.addLayout(action_row)
        return list_widget, edit_button, remove_button

    @staticmethod
    def _pop_selected_entry(
        list_widget: QtWidgets.QListWidget,
        entries: list[Any],
        editing_index: int | None,
    ) -> tuple[Any, int | None] | None:
        if not entries:
            return None
        row = list_widget.currentRow()
        if row < 0:
            row = 0
        list_widget.takeItem(row)
        removed = entries.pop(row)
        if editing_index == row:
            next_editing_index = None
        elif editing_index is not None and row < editing_index:
            next_editing_index = editing_index - 1
        else:
            next_editing_index = editing_index
        return removed, next_editing_index

    def _selected_pressure_direction(self) -> str:
        direction = self._pressure_direction.currentData()
        return direction if isinstance(direction, str) else "normal"

    @staticmethod
    def _format_pressure_label(pressure: SurfacePressureInput) -> str:
        prefix = (
            "Normal pressure"
            if pressure.direction_mode == "normal"
            else f"{pressure.direction_mode.upper()}-axis pressure"
        )
        return (
            f"{prefix}: {pressure.magnitude:g} {pressure.unit} "
            f"on {len(pressure.region.cell_ids)} triangles"
        )

    @staticmethod
    def _format_point_force_label(point_force: PointForceInput) -> str:
        components = point_force.components
        return (
            f"Point force at node {point_force.node_id}: "
            f"({components[0]:g}, {components[1]:g}, "
            f"{components[2]:g}) {point_force.unit}"
        )

    def _update_pressure_controls(self) -> None:
        has_pressures = bool(self._pressure_entries)
        editing = self._editing_pressure_index is not None
        direction = self._selected_pressure_direction()
        add_label = (
            "Add normal pressure"
            if direction == "normal"
            else f"Add {direction.upper()}-axis pressure"
        )
        self._edit_pressure_button.setEnabled(has_pressures and not editing)
        self._remove_pressure_button.setEnabled(has_pressures)
        self._add_pressure_button.setText(
            "Save pressure changes" if editing else add_label
        )
        self._add_pressure_button.setEnabled(
            self._selected_pressure_region is not None
        )
        self._cancel_pressure_edit_button.setVisible(editing)
        self._cancel_pressure_edit_button.setEnabled(editing)

    def _update_point_force_controls(self) -> None:
        has_point_forces = bool(self._point_force_entries)
        editing = self._editing_point_force_index is not None
        self._edit_point_force_button.setEnabled(has_point_forces and not editing)
        self._remove_point_force_button.setEnabled(has_point_forces)
        self._add_point_force_button.setText(
            "Save point force changes" if editing else "Add point force"
        )
        self._add_point_force_button.setEnabled(
            self._selected_point_node is not None
        )
        self._cancel_point_edit_button.setVisible(editing)
        self._cancel_point_edit_button.setEnabled(editing)

    def _has_any_loads(self) -> bool:
        return bool(self._pressure_entries or self._point_force_entries)

    def _has_any_boundary_state(self) -> bool:
        return (
            bool(self._fixed_entries)
            or self._has_any_loads()
            or self._selected_pressure_region is not None
            or self._selected_point_node is not None
        )

    def _clear_boundaries_and_loads(self) -> bool:
        self._cancel_picking()
        for checkbox in self._fix_axes.values():
            checkbox.setChecked(True)
        self._fixed_region = None
        self._selected_pressure_region = None
        self._pressure_preview_active = False
        self._active_load_preview = None
        self._selected_point_node = None
        self._pressure_entries.clear()
        self._pressure_list.clear()
        self._editing_pressure_index = None
        self._point_force_entries.clear()
        self._point_force_list.clear()
        self._editing_point_force_index = None
        self._pressure_value.blockSignals(True)
        self._pressure_value.setValue(0.0)
        self._pressure_value.blockSignals(False)
        self._pressure_direction.blockSignals(True)
        self._pressure_direction.setCurrentIndex(0)
        self._pressure_direction.blockSignals(False)
        self._updating_point_force_fields = True
        try:
            for component in self._force_components.values():
                component.setValue(0.0)
        finally:
            self._updating_point_force_fields = False
        self._update_pressure_controls()
        self._update_point_force_controls()
        self._pressure_selection_status.setText("No pressure surface picked")
        self._point_selection_status.setText("No mesh node picked")
        self._point_force_preview_status.setText(
            "Pick a node and enter a nonzero force to preview it."
        )
        return self._discard_analysis_output()

    @QtCore.Slot()
    def _reset_all_loads_and_fixtures(self) -> None:
        if self._mesh is None:
            return
        had_analysis = self._clear_boundaries_and_loads()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText("All simulation loads and fixtures reset.")

    def _clear_preview_mesh(self) -> None:
        self._clear_boundaries_and_loads()
        self._mesh = None
        self._measurement_node_ids.clear()
        self._measurement_status.setText(
            "Pick two mesh nodes; distance uses the selected STL length unit."
        )
        self._surface = None
        self._surface_faces = ()
        self._surface_region_selector = None
        self._mesh_source_path = None
        self._mesh_source_unit = None
        self._mesh_source_size = None
        self._hover_region_cache.clear()
        self._select_surface_button.setEnabled(False)
        self._select_pressure_button.setEnabled(False)
        self._select_point_button.setEnabled(False)
        self._measure_button.setEnabled(False)
        self._run_button.setEnabled(False)
        self._reset_boundaries_button.setEnabled(False)
        self._stl_preview_path = None
        self._clear_viewer()
        self._refresh_stl_preview(update_status=False)

    def _discard_analysis_output(self) -> bool:
        had_output = self._analysis_output is not None
        self._animation_timer.stop()
        self._animation_frame_index = 0
        self._transient_displacement_clim = 0.0
        self._animation_button.setText("Play")
        self._animation_button.setEnabled(False)
        self._animation_slider.blockSignals(True)
        self._animation_slider.setRange(0, 0)
        self._animation_slider.setValue(0)
        self._animation_slider.blockSignals(False)
        self._animation_slider.setEnabled(False)
        self._animation_time.setText("Time: --")
        if self._picking_enabled and self._active_pick_kind in ("measure", "probe"):
            self._cancel_picking()
        self._analysis_output = None
        self._displayed_result_grid = None
        self._result_field.setEnabled(False)
        self._deformation_scale.setEnabled(False)
        self._save_results_button.setEnabled(False)
        self._probe_button.setEnabled(False)
        self._probe_status.setText(
            "Run an analysis to probe node or element results."
        )
        self._clear_probe_table()
        return had_output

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
        self._measure_button.setEnabled(enabled and self._mesh is not None)
        self._probe_button.setEnabled(enabled and self._analysis_output is not None)
        self._update_run_button(busy=busy)

    def _update_run_button(self, *, busy: bool) -> None:
        can_run = (
            self._mesh is not None
            and bool(self._fixed_entries)
            and self._has_any_loads()
        )
        self._run_button.setEnabled(not busy and can_run)
        self._reset_boundaries_button.setEnabled(
            not busy and self._mesh is not None and self._has_any_boundary_state()
        )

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
            self._measure_button.setEnabled(self._mesh is not None)
            self._status.setText(f"Could not inspect generated mesh surface: {exc}")
            return

        self._mesh = result
        self._surface_faces = surface_faces
        self._surface = surface
        self._surface_region_selector = region_selector
        self._mesh_source_path = worker.stl_path if worker is not None else None
        self._mesh_source_unit = self._unit.currentText()
        self._mesh_source_size = self._mesh_size.value()
        self._hovered_surface_region = None
        self._hovered_point_node = None
        self._hover_region_cache.clear()
        self._measurement_node_ids.clear()
        self._measurement_status.setText(
            "Pick two mesh nodes; distance uses the selected STL length unit."
        )
        self._clear_boundaries_and_loads()
        self._select_surface_button.setEnabled(True)
        self._select_pressure_button.setEnabled(True)
        self._select_point_button.setEnabled(True)
        self._measure_button.setEnabled(True)
        self._update_run_button(busy=False)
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
        self._stop_hover()
        self._select_surface_button.setText(
            "Re-pick fixture surface"
            if self._editing_fixture_index is not None
            else "Add fixed surface"
        )
        self._select_pressure_button.setText("Pick pressure surface")
        self._select_point_button.setText("Pick point-load node")
        self._measure_button.setText("Measure distance")
        self._probe_button.setText("Probe results")

    def _start_surface_hover(self) -> None:
        self._viewer.start_surface_hover(self._set_hovered_surface_cell)

    def _start_point_hover(self) -> None:
        self._viewer.start_point_hover(self._set_hovered_point_node)

    def _stop_hover(self) -> None:
        self._viewer.stop_hover()
        had_surface_hover = self._hovered_surface_region is not None
        had_point_hover = self._hovered_point_node is not None
        self._hovered_surface_region = None
        self._hovered_point_node = None
        if had_surface_hover and self._surface is not None:
            self._update_surface_selection_state()
        if had_point_hover and self._mesh is not None:
            self._viewer.update_hovered_point_node(
                np.asarray(self._mesh.nodes, dtype=np.float64),
                None,
                self._dark_mode,
            )
        if (had_surface_hover or had_point_hover) and self._surface is not None:
            self.plotter.render()

    def _set_hovered_surface_cell(self, cell_id: int) -> None:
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
            self._hovered_surface_region is not None
            and region is not None
            and self._hovered_surface_region.cell_ids == region.cell_ids
        ):
            return
        if self._hovered_surface_region is region:
            return
        self._hovered_surface_region = region
        self._update_surface_selection_state()
        self.plotter.render()

    def _set_hovered_point_node(self, node_id: int) -> None:
        mesh = self._mesh
        if (
            mesh is None
            or self._surface is None
            or not 0 <= node_id < self._surface.n_points
        ):
            node_id = -1
        hovered_node = None if node_id < 0 else node_id
        if self._hovered_point_node == hovered_node:
            return
        self._hovered_point_node = hovered_node
        if mesh is None:
            return
        self._viewer.update_hovered_point_node(
            np.asarray(mesh.nodes, dtype=np.float64),
            hovered_node,
            self._dark_mode,
        )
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

    @QtCore.Slot()
    def _toggle_measurement(self) -> None:
        if self._mesh is None or self._surface is None:
            self._status.setText("Generate a preview mesh before measuring.")
            return
        if self._active_pick_kind == "measure":
            self._cancel_picking()
            self._measurement_node_ids.clear()
            self._render_current_model()
            self._measurement_status.setText(
                "Measurement cancelled. Pick two mesh nodes to measure a distance."
            )
            self._status.setText("Measurement cancelled.")
            return

        self._cancel_picking()
        self._active_load_preview = None
        self._measurement_node_ids.clear()
        self._render_current_model()
        self._measurement_status.setText("Pick the first mesh node.")
        self._status.setText("Pick two mesh nodes to measure their distance.")
        self._start_model_picking("measure")

    def _start_model_picking(self, kind: str) -> None:
        self._active_pick_kind = kind
        self._picking_enabled = True
        picker_mode = "point"
        if kind == "probe":
            picker_mode = (
                "point" if self._probe_entity.currentData() == "node" else "cell"
            )
            self._probe_button.setText("Cancel probing")
        else:
            self._measure_button.setText("Cancel measurement")
        self.plotter.enable_surface_point_picking(
            callback=self._on_pick,
            show_message=False,
            show_point=False,
            left_clicking=True,
            picker=picker_mode,
        )
        actor_name = (
            "deformed-mesh" if self._analysis_output is not None else "boundary-surface"
        )
        actor = self.plotter.actors.get(actor_name)
        picker = getattr(self.plotter.iren, "picker", None)
        if (
            actor is not None
            and picker is not None
            and hasattr(picker, "PickFromListOn")
            and hasattr(picker, "AddPickList")
        ):
            picker.PickFromListOn()
            picker.AddPickList(actor)

    def _displayed_model_nodes(self) -> np.ndarray:
        output = self._analysis_output
        if output is None:
            if self._mesh is None:
                return np.empty((0, 3), dtype=np.float64)
            return np.asarray(self._mesh.nodes, dtype=np.float64)
        return (
            np.asarray(output.mesh.nodes, dtype=np.float64)
            + np.asarray(output.result.displacements, dtype=np.float64)
            * self._deformation_scale.value()
        )

    def _nearest_displayed_node_id(self, picked: np.ndarray) -> int:
        point = np.asarray(picked, dtype=np.float64)
        node_positions = self._displayed_model_nodes()
        if (
            point.shape != (3,)
            or not np.all(np.isfinite(point))
            or node_positions.ndim != 2
            or node_positions.shape[1] != 3
            or len(node_positions) == 0
        ):
            raise ValueError("picked point and displayed mesh nodes must be valid")
        return int(np.argmin(np.linalg.norm(node_positions - point, axis=1)))

    def _measurement_distance(self, first_node: int, second_node: int) -> float:
        output = self._analysis_output
        if output is None:
            if self._mesh is None:
                raise ValueError("mesh is unavailable")
            node_positions = np.asarray(self._mesh.nodes, dtype=np.float64)
        else:
            node_positions = np.asarray(output.mesh.nodes, dtype=np.float64)
        distance = float(
            np.linalg.norm(node_positions[second_node] - node_positions[first_node])
        )
        if output is not None:
            distance /= source_unit_scale(self._unit.currentText())
        return distance

    def _render_current_model(self) -> None:
        if self._analysis_output is not None:
            self._render_deformed_mesh()
        else:
            self._render_surface()

    def _render_measurement_overlay(self) -> None:
        node_positions = self._displayed_model_nodes()
        if len(node_positions) == 0:
            self._viewer.render_measurement((), dark_mode=self._dark_mode)
            return
        points = tuple(
            node_positions[node_id] for node_id in self._measurement_node_ids
        )
        self._viewer.render_measurement(points, dark_mode=self._dark_mode)

    def _on_measure_pick(self, picked: np.ndarray | None) -> None:
        if picked is None:
            self._measurement_status.setText("No mesh node was picked. Try again.")
            return
        try:
            node_id = self._nearest_displayed_node_id(picked)
        except ValueError as exc:
            self._measurement_status.setText(f"Could not measure this point: {exc}")
            return

        self._measurement_node_ids.append(node_id)
        if len(self._measurement_node_ids) == 1:
            self._measurement_status.setText(
                f"First point: node {node_id}. Pick the second mesh node."
            )
            self._render_measurement_overlay()
            return

        first_node, second_node = self._measurement_node_ids[-2:]
        distance = self._measurement_distance(first_node, second_node)
        unit = self._unit.currentText()
        self._measurement_status.setText(
            f"Distance: {distance:.6g} {unit} "
            f"(nodes {first_node} to {second_node})."
        )
        self._status.setText(
            f"Measured {distance:.6g} {unit} between nodes {first_node} and {second_node}."
        )
        self.plotter.disable_picking()
        self._picking_enabled = False
        self._active_pick_kind = None
        self._measure_button.setText("Measure distance")
        self._render_measurement_overlay()

    @QtCore.Slot()
    def _toggle_probe(self) -> None:
        if self._analysis_output is None:
            self._probe_status.setText("Run an analysis before probing results.")
            return
        if self._active_pick_kind == "probe":
            self._cancel_picking()
            self._render_deformed_mesh()
            self._probe_status.setText("Probing cancelled.")
            return
        if self._active_pick_kind == "measure":
            self._measurement_node_ids.clear()
        self._cancel_picking()
        self._active_load_preview = None
        self._render_deformed_mesh()
        self._probe_status.setText(
            f"Click a {self._probe_entity.currentText().lower()} to inspect results."
        )
        self._start_model_picking("probe")

    @QtCore.Slot(int)
    def _on_probe_entity_changed(self, _index: int) -> None:
        if self._active_pick_kind != "probe":
            return
        self._cancel_picking()
        self._render_deformed_mesh()
        self._probe_status.setText(
            f"Click a {self._probe_entity.currentText().lower()} to inspect results."
        )
        self._start_model_picking("probe")

    def _probe_values(
        self,
        entity: str,
        entity_id: int,
        quantity: str,
    ) -> tuple[tuple[str, ...], np.ndarray, str, float, str]:
        output = self._analysis_output
        if output is None:
            raise ValueError("analysis results are unavailable")
        if entity == "node":
            entity_count = len(output.mesh.nodes)
        elif entity == "element":
            entity_count = len(output.mesh.tetrahedra)
        else:
            raise ValueError("probe entity must be 'node' or 'element'")
        if entity_id < 0 or entity_id >= entity_count:
            raise ValueError(f"{entity} ID is out of range")

        if quantity == "displacement":
            displacements = np.asarray(output.result.displacements, dtype=np.float64)
            if entity == "node":
                vector_m = displacements[entity_id]
            else:
                node_ids = np.asarray(output.mesh.tetrahedra[entity_id], dtype=np.int64)
                vector_m = np.mean(displacements[node_ids], axis=0)
            unit = self._unit.currentText()
            vector = vector_m / source_unit_scale(unit)
            return (
                ("X", "Y", "Z"),
                vector,
                "Magnitude",
                float(np.linalg.norm(vector)),
                unit,
            )

        if quantity == "stress":
            stresses = (
                output.result.nodal_stresses
                if entity == "node"
                else output.result.element_stresses
            )
            stress_pa = np.asarray(stresses[entity_id], dtype=np.float64)
            unit = self._probe_stress_unit.currentText()
            unit_scale = pressure_to_pascals(1.0, unit)
            if entity == "node":
                von_mises_pa = float(output.nodal_von_mises[entity_id])
            else:
                von_mises_pa = float(
                    calculate_von_mises(stress_pa.reshape((1, 6)))[0]
                )
            return (
                ("xx", "yy", "zz", "xy", "yz", "zx"),
                stress_pa / unit_scale,
                "Von Mises",
                von_mises_pa / unit_scale,
                unit,
            )

        raise ValueError("probe result must be 'displacement' or 'stress'")

    def _on_probe_pick(self, picked: np.ndarray | None) -> None:
        output = self._analysis_output
        if output is None or picked is None:
            self._probe_status.setText("No result location was picked. Try again.")
            return
        entity = str(self._probe_entity.currentData())
        try:
            if entity == "node":
                entity_id = self._nearest_displayed_node_id(picked)
            else:
                grid = self._displayed_result_grid
                if grid is None:
                    raise ValueError("deformed mesh is unavailable")
                entity_id = int(grid.find_closest_cell(picked))
                if entity_id < 0 or entity_id >= len(output.mesh.tetrahedra):
                    raise ValueError("picked location does not match an element")
            (
                component_names,
                component_values,
                scalar_name,
                scalar_value,
                unit,
            ) = self._probe_values(
                entity,
                entity_id,
                str(self._probe_quantity.currentData()),
            )
        except (IndexError, ValueError) as exc:
            self._probe_status.setText(f"Could not probe this location: {exc}")
            return

        components_text = ", ".join(
            f"{name}={value:.6g}"
            for name, value in zip(component_names, component_values)
        )
        summary = (
            f"{entity.title()} {entity_id} | {self._probe_quantity.currentText()}: "
            f"{components_text}; {scalar_name}={scalar_value:.6g} {unit}"
        )
        self._probe_status.setText(summary)
        row = self._probe_table.rowCount()
        self._probe_table.insertRow(row)
        values = (
            f"{entity.title()} {entity_id}",
            self._probe_quantity.currentText(),
            components_text,
            f"{scalar_name}={scalar_value:.6g}",
            unit,
        )
        for column, value in enumerate(values):
            self._probe_table.setItem(
                row,
                column,
                QtWidgets.QTableWidgetItem(value),
            )
        self._probe_table.scrollToBottom()
        self._probe_clear_button.setEnabled(True)
        self._probe_marker = (entity, entity_id)
        self._render_probe_marker()

    def _render_probe_marker(self) -> None:
        if "probe-selection-marker" in self.plotter.actors:
            self.plotter.remove_actor("probe-selection-marker", render=False)
        output = self._analysis_output
        if output is None or self._probe_marker is None:
            return
        entity, entity_id = self._probe_marker
        node_positions = self._displayed_model_nodes()
        if entity == "node":
            points = node_positions[entity_id : entity_id + 1]
        else:
            node_ids = np.asarray(output.mesh.tetrahedra[entity_id], dtype=np.int64)
            points = np.mean(node_positions[node_ids], axis=0).reshape((1, 3))
        self.plotter.add_points(
            points,
            color="#facc15" if self._dark_mode else "#d97706",
            point_size=20,
            render_points_as_spheres=True,
            pickable=False,
            name="probe-selection-marker",
        )

    @QtCore.Slot()
    def _clear_probe_table(self) -> None:
        self._probe_table.setRowCount(0)
        self._probe_clear_button.setEnabled(False)
        self._probe_marker = None
        if "probe-selection-marker" in self.plotter.actors:
            self.plotter.remove_actor("probe-selection-marker", render=False)
            self.plotter.render()
        self._probe_status.setText(
            "Click a node or element to inspect results."
            if self._analysis_output is not None
            else "Run an analysis to probe node or element results."
        )

    @QtCore.Slot()
    def _update_probe_quantity_controls(self, *_: object) -> None:
        show_stress_unit = self._probe_quantity.currentData() == "stress"
        self._probe_stress_unit.setVisible(show_stress_unit)
        self._probe_stress_unit_label.setVisible(show_stress_unit)

    def _toggle_picking(self, kind: str) -> None:
        if self._surface is None:
            self._status.setText("Generate a preview mesh before selecting a boundary.")
            return
        if self._picking_enabled and self._active_pick_kind == kind:
            self._cancel_picking()
            self._active_load_preview = None
            self._render_surface()
            self._status.setText("Selection cancelled.")
            return

        if self._active_pick_kind == "measure":
            self._measurement_node_ids.clear()
        self._cancel_picking()
        self._active_load_preview = None
        had_analysis = self._discard_analysis_output()
        self._render_surface(reset_camera=had_analysis)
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
        surface_actor = self.plotter.actors.get("boundary-surface")
        picker = getattr(self.plotter.iren, "picker", None)
        if (
            surface_actor is not None
            and picker is not None
            and hasattr(picker, "PickFromListOn")
            and hasattr(picker, "AddPickList")
        ):
            picker.PickFromListOn()
            picker.AddPickList(surface_actor)
        if kind in ("fixed", "pressure"):
            self._start_surface_hover()
        else:
            self._start_point_hover()

    def _on_pick(self, picked: np.ndarray | None) -> None:
        if self._active_pick_kind == "measure":
            self._on_measure_pick(picked)
            return
        if self._active_pick_kind == "probe":
            self._on_probe_pick(picked)
            return
        self.plotter.disable_picking()
        self._picking_enabled = False
        kind = self._active_pick_kind
        self._active_pick_kind = None
        self._stop_hover()
        self._select_surface_button.setText(
            "Re-pick fixture surface"
            if self._editing_fixture_index is not None
            else "Add fixed surface"
        )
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
            self._active_load_preview = "point"
            self._point_selection_status.setText(f"Point-load node: {node_id}")
            self._add_point_force_button.setEnabled(True)
            self._update_run_button(busy=False)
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
            if self._editing_fixture_index is not None:
                self._editing_fixture_region = region
                self._update_fixture_controls()
                self._render_surface()
                self._status.setText(
                    "Updated fixture surface. Click Save fixture to apply."
                )
                return
            axes = self._selected_fixed_axes()
            if not any(axes):
                self._status.setText(
                    "Select at least one fixed axis (X, Y, or Z) first."
                )
                return
            support = FixedSupportInput(region=region, axes=axes)
            entry = _FixtureEntry(
                label=self._format_fixture_label(support),
                support=support,
            )
            self._fixed_entries.append(entry)
            self._fixed_list.addItem(entry.label)
            self._update_fixture_controls()
        else:
            self._selected_pressure_region = region
            self._pressure_preview_active = True
            self._active_load_preview = "pressure"
            self._pressure_selection_status.setText(
                f"Pressure patch: {len(region.node_ids):,} nodes across "
                f"{len(region.cell_ids):,} triangles; area "
                f"{region.area:.6g} {self._unit.currentText()}^2."
            )
            self._add_pressure_button.setEnabled(True)

        self._update_run_button(busy=False)
        self._render_surface()
        self._status.setText(
            "Planar surface selected. Rotate the model by dragging to inspect it."
        )

    def _surface_viewer_state(self) -> SurfaceViewerState | None:
        if self._mesh is None or self._surface is None:
            return None
        point_forces = tuple(self._point_force_entries)
        pressures = tuple(self._pressure_entries)
        fixed_regions = tuple(
            self._editing_fixture_region
            if index == self._editing_fixture_index
            and self._editing_fixture_region is not None
            else entry.support.region
            for index, entry in enumerate(self._fixed_entries)
        )
        return SurfaceViewerState(
            mesh=self._mesh,
            surface=self._surface,
            surface_faces=self._surface_faces,
            fixed_region=fixed_regions[0] if fixed_regions else None,
            selected_pressure_region=self._selected_pressure_region,
            hovered_surface_region=self._hovered_surface_region,
            hovered_point_node=self._hovered_point_node,
            point_forces=point_forces,
            pressures=pressures,
            point_force_preview=self._current_point_force_preview(),
            pressure_preview=self._current_pressure_preview(),
            dark_mode=self._dark_mode,
            fixed_regions=fixed_regions,
        )

    def _render_surface(self, *, reset_camera: bool = False) -> None:
        state = self._surface_viewer_state()
        if state is None:
            return
        restart_measurement = (
            self._picking_enabled and self._active_pick_kind == "measure"
        )
        if restart_measurement:
            self.plotter.disable_picking()
            self._picking_enabled = False
        self._clear_viewer()
        self._viewer.render_surface(state)
        self._render_measurement_overlay()
        if restart_measurement:
            self._start_model_picking("measure")
        if reset_camera:
            reset_camera_y_up(self.plotter)

    def _update_surface_selection_state(self) -> None:
        state = self._surface_viewer_state()
        if state is not None:
            self._viewer.update_selection_state(state)

    def _current_pressure_preview(self) -> SurfacePressureInput | None:
        region = self._selected_pressure_region
        magnitude = self._pressure_value.value()
        if (
            self._active_load_preview != "pressure"
            or not self._pressure_preview_active
            or region is None
            or magnitude == 0
        ):
            return None
        return SurfacePressureInput(
            region=region,
            magnitude=magnitude,
            unit=self._pressure_unit.currentText(),
            direction_mode=self._selected_pressure_direction(),
        )

    @QtCore.Slot()
    def _on_pressure_direction_changed(self, *_: object) -> None:
        self._update_pressure_controls()
        self._on_pressure_preview_changed()

    @QtCore.Slot()
    def _on_pressure_preview_changed(self, *_: object) -> None:
        if (
            self._selected_pressure_region is None
            or self._active_pick_kind is not None
        ):
            return
        self._active_load_preview = "pressure"
        self._pressure_preview_active = True
        if self._analysis_output is not None:
            self._render_deformed_mesh()
        elif self._surface is not None:
            self._render_surface()

    def _current_point_force_preview(self) -> PointForceInput | None:
        if (
            self._active_load_preview != "point"
            or self._selected_point_node is None
        ):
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
            if self._selected_point_node is None or self._active_pick_kind is not None:
                return
            self._active_load_preview = "point"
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

    def _on_load_editor_focus_changed(
        self,
        _old_widget: QtWidgets.QWidget | None,
        new_widget: QtWidgets.QWidget | None,
    ) -> None:
        owner = None
        if new_widget is not None and self._pressure_group.isAncestorOf(new_widget):
            owner = "pressure"
        elif new_widget is not None and self._point_load_group.isAncestorOf(new_widget):
            owner = "point"
        if owner == "pressure" and self._selected_pressure_region is None:
            owner = None
        if owner == "point" and self._selected_point_node is None:
            owner = None
        if owner == self._active_load_preview:
            return
        self._active_load_preview = owner
        if self._picking_enabled:
            return
        if self._surface is not None:
            self._render_current_model()

    @QtCore.Slot(str)
    def _update_material_controls(self, material_name: str) -> None:
        self._custom_material_form.setEnabled(True)
        if material_name == "custom":
            self._update_transient_material_controls(
                self._analysis_method.currentIndex()
            )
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
        self._update_transient_material_controls(
            self._analysis_method.currentIndex()
        )

    @QtCore.Slot(int)
    def _update_transient_material_controls(self, _index: int | None = None) -> None:
        show_density = (
            self._analysis_method.currentData() == "transient"
            and self._material.currentText() == "custom"
        )
        self._density_label.setVisible(show_density)
        self._density.setVisible(show_density)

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
            self._density,
            self._analysis_method,
            self._select_surface_button,
            self._save_fixture_button,
            self._cancel_fixture_edit_button,
            *self._fix_axes.values(),
            self._fixed_list,
            self._edit_fixture_button,
            self._remove_fixture_button,
            self._select_pressure_button,
            self._pressure_direction,
            self._pressure_value,
            self._pressure_unit,
            self._add_pressure_button,
            self._cancel_pressure_edit_button,
            self._pressure_list,
            self._edit_pressure_button,
            self._remove_pressure_button,
            self._select_point_button,
            self._measure_button,
            self._probe_entity,
            self._probe_quantity,
            self._probe_stress_unit,
            self._probe_button,
            self._probe_table,
            self._probe_clear_button,
            *self._force_components.values(),
            self._force_unit,
            self._add_point_force_button,
            self._cancel_point_edit_button,
            self._point_force_list,
            self._edit_point_force_button,
            self._remove_point_force_button,
            self._reset_boundaries_button,
            self._mesh_button,
            self._result_field,
            self._animation_button,
            self._animation_slider,
            self._deformation_scale,
            self._save_results_button,
        )
        for control in controls:
            control.setEnabled(not busy)
        self._update_run_button(busy=busy)
        if not busy:
            self._select_surface_button.setEnabled(self._surface is not None)
            self._select_pressure_button.setEnabled(self._surface is not None)
            self._select_point_button.setEnabled(self._surface is not None)
            self._measure_button.setEnabled(self._mesh is not None)
            self._probe_button.setEnabled(
                self._analysis_output is not None
                and getattr(self._analysis_output, "transient", None) is None
            )
            self._update_fixture_controls()
            self._update_pressure_controls()
            self._update_point_force_controls()
            self._mesh_button.setEnabled(True)
            self._result_field.setEnabled(
                self._analysis_output is not None
                and getattr(self._analysis_output, "transient", None) is None
            )
            has_time_history = (
                self._analysis_output is not None
                and getattr(self._analysis_output, "transient", None) is not None
            )
            self._animation_button.setEnabled(has_time_history)
            self._animation_slider.setEnabled(has_time_history)
            self._deformation_scale.setEnabled(self._analysis_output is not None)
            self._save_results_button.setEnabled(
                self._analysis_output is not None and self._save_worker is None
            )
            self._update_material_controls(self._material.currentText())

    @QtCore.Slot()
    def _edit_selected_fixture(self) -> None:
        if not self._fixed_entries:
            return
        row = self._fixed_list.currentRow()
        if row < 0:
            row = 0
            self._fixed_list.setCurrentRow(row)
        support = self._fixed_entries[row].support
        self._editing_fixture_index = row
        self._editing_fixture_region = support.region
        for axis_name, checked in zip(("x", "y", "z"), support.axes):
            self._fix_axes[axis_name].setChecked(checked)
        self._update_fixture_controls()
        self._status.setText(
            "Editing fixed support. Adjust axes or re-pick surface, then click Save fixture."
        )

    @QtCore.Slot()
    def _save_edited_fixture(self) -> None:
        row = self._editing_fixture_index
        region = self._editing_fixture_region
        if row is None or region is None or not 0 <= row < len(self._fixed_entries):
            return
        axes = self._selected_fixed_axes()
        if not any(axes):
            self._status.setText(
                "Select at least one fixed axis (X, Y, or Z) before saving."
            )
            return
        support = FixedSupportInput(region=region, axes=axes)
        entry = _FixtureEntry(
            label=self._format_fixture_label(support),
            support=support,
        )
        self._fixed_entries[row] = entry
        item = self._fixed_list.item(row)
        if item is not None:
            item.setText(entry.label)
        self._editing_fixture_index = None
        self._editing_fixture_region = None
        had_analysis = self._discard_analysis_output()
        self._update_fixture_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText("Fixed support updated.")

    @QtCore.Slot()
    def _cancel_fixture_edit(self) -> None:
        if self._editing_fixture_index is None:
            return
        self._cancel_picking()
        self._editing_fixture_index = None
        self._editing_fixture_region = None
        self._update_fixture_controls()
        self._render_surface()
        self._status.setText("Fixed-support edit cancelled.")

    @QtCore.Slot()
    def _remove_selected_fixture(self) -> None:
        popped = self._pop_selected_entry(
            self._fixed_list,
            self._fixed_entries,
            self._editing_fixture_index,
        )
        if popped is None:
            return
        _removed, next_editing_index = popped
        if next_editing_index is None and self._editing_fixture_index is not None:
            self._editing_fixture_region = None
        self._editing_fixture_index = next_editing_index
        had_analysis = self._discard_analysis_output()
        self._update_fixture_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText("Selected fixed support removed.")

    @QtCore.Slot()
    def _edit_selected_pressure(self) -> None:
        if not self._pressure_entries:
            return
        row = self._pressure_list.currentRow()
        if row < 0:
            row = 0
            self._pressure_list.setCurrentRow(row)
        pressure = self._pressure_entries[row]
        self._cancel_picking()
        self._editing_pressure_index = row
        self._selected_pressure_region = pressure.region
        self._pressure_preview_active = True
        self._active_load_preview = "pressure"
        self._pressure_value.setValue(pressure.magnitude)
        self._pressure_unit.setCurrentText(pressure.unit)
        direction_index = self._pressure_direction.findData(pressure.direction_mode)
        self._pressure_direction.setCurrentIndex(
            direction_index if direction_index >= 0 else 0
        )
        self._pressure_selection_status.setText(
            f"Editing pressure patch: {len(pressure.region.node_ids):,} nodes "
            f"across {len(pressure.region.cell_ids):,} triangles."
        )
        self._update_pressure_controls()
        self._render_surface()
        self._status.setText(
            "Editing pressure load. Adjust value, unit, or surface, then click Save pressure changes."
        )

    @QtCore.Slot()
    def _cancel_pressure_edit(self) -> None:
        if self._editing_pressure_index is None:
            return
        self._cancel_picking()
        self._editing_pressure_index = None
        self._pressure_preview_active = False
        self._active_load_preview = None
        self._update_pressure_controls()
        self._render_surface()
        self._status.setText("Pressure edit cancelled.")

    @QtCore.Slot()
    def _edit_selected_point_force(self) -> None:
        if not self._point_force_entries:
            return
        row = self._point_force_list.currentRow()
        if row < 0:
            row = 0
            self._point_force_list.setCurrentRow(row)
        point_force = self._point_force_entries[row]
        self._cancel_picking()
        self._editing_point_force_index = row
        self._selected_point_node = point_force.node_id
        self._active_load_preview = "point"
        self._point_selection_status.setText(
            f"Point-load node: {point_force.node_id}"
        )
        self._updating_point_force_fields = True
        try:
            self._force_unit.setCurrentText(point_force.unit)
            for axis_name, value in zip(("x", "y", "z"), point_force.components):
                self._force_components[axis_name].setValue(value)
        finally:
            self._updating_point_force_fields = False
        self._update_point_force_controls()
        self._on_point_force_preview_changed()
        self._status.setText(
            "Editing point force. Adjust components, unit, or node, then click Save point force changes."
        )

    @QtCore.Slot()
    def _cancel_point_edit(self) -> None:
        if self._editing_point_force_index is None:
            return
        self._cancel_picking()
        self._editing_point_force_index = None
        self._active_load_preview = None
        self._update_point_force_controls()
        self._render_surface()
        self._status.setText("Point-force edit cancelled.")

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
        direction_mode = self._selected_pressure_direction()
        pressure = SurfacePressureInput(
            region=region,
            magnitude=magnitude,
            unit=self._pressure_unit.currentText(),
            direction_mode=direction_mode,
        )
        label = self._format_pressure_label(pressure)
        editing_index = self._editing_pressure_index
        if editing_index is not None and 0 <= editing_index < len(self._pressure_entries):
            self._pressure_entries[editing_index] = pressure
            item = self._pressure_list.item(editing_index)
            if item is not None:
                item.setText(label)
            self._editing_pressure_index = None
            status_message = "Distributed pressure load updated."
        else:
            self._editing_pressure_index = None
            self._pressure_entries.append(pressure)
            self._pressure_list.addItem(label)
            status_message = "Distributed pressure load added to the analysis."

        self._pressure_preview_active = False
        self._active_load_preview = None
        had_analysis = self._discard_analysis_output()
        self._update_pressure_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText(status_message)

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
        label = self._format_point_force_label(point_force)
        editing_index = self._editing_point_force_index
        editing_point = (
            editing_index is not None
            and 0 <= editing_index < len(self._point_force_entries)
        )
        if editing_point and editing_index is not None:
            self._point_force_entries[editing_index] = point_force
            item = self._point_force_list.item(editing_index)
            if item is not None:
                item.setText(label)
            self._editing_point_force_index = None
            status_message = "Point force updated."
        else:
            self._editing_point_force_index = None
            self._point_force_entries.append(point_force)
            self._point_force_list.addItem(label)
            status_message = "Point force added to the analysis loads."

        self._updating_point_force_fields = True
        try:
            for component in self._force_components.values():
                component.setValue(0.0)
        finally:
            self._updating_point_force_fields = False
        self._active_load_preview = None
        self._point_force_preview_status.setText(
            "Force saved. Enter components to preview another."
            if editing_point
            else "Force added. Enter components to preview another."
        )
        had_analysis = self._discard_analysis_output()
        self._update_point_force_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText(status_message)

    @QtCore.Slot()
    def _remove_selected_pressure(self) -> None:
        popped = self._pop_selected_entry(
            self._pressure_list,
            self._pressure_entries,
            self._editing_pressure_index,
        )
        if popped is None:
            return
        removed_pressure, self._editing_pressure_index = popped
        removed_region = removed_pressure.region
        region_is_still_loaded = any(
            pressure.region.cell_ids == removed_region.cell_ids
            for pressure in self._pressure_entries
        )
        if (
            self._selected_pressure_region is not None
            and self._selected_pressure_region.cell_ids == removed_region.cell_ids
            and not region_is_still_loaded
        ):
            self._selected_pressure_region = None
            self._pressure_preview_active = False
            self._active_load_preview = None
            self._pressure_selection_status.setText("No pressure surface picked")
        had_analysis = self._discard_analysis_output()
        self._update_pressure_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText("Selected pressure load removed.")

    @QtCore.Slot()
    def _remove_selected_point_force(self) -> None:
        popped = self._pop_selected_entry(
            self._point_force_list,
            self._point_force_entries,
            self._editing_point_force_index,
        )
        if popped is None:
            return
        removed_force, self._editing_point_force_index = popped
        removed_node_id = removed_force.node_id
        node_is_still_loaded = any(
            point_force.node_id == removed_node_id
            for point_force in self._point_force_entries
        )
        if self._selected_point_node == removed_node_id and not node_is_still_loaded:
            self._selected_point_node = None
            self._point_selection_status.setText("No mesh node picked")
            self._point_force_preview_status.setText(
                "Pick a node and enter a nonzero force to preview it."
            )
        had_analysis = self._discard_analysis_output()
        self._update_point_force_controls()
        self._update_run_button(busy=False)
        self._render_surface(reset_camera=had_analysis)
        self._status.setText("Selected point force removed.")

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
        if not self._fixed_entries:
            self._status.setText("Pick a planar fixed-support surface first.")
            return
        if not self._has_any_loads():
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
        analysis_method = str(self._analysis_method.currentData() or "static")
        try:
            density = self._density.value()
            if (
                material_name == "custom"
                and analysis_method == "transient"
                and density <= 0
            ):
                raise ValueError(
                    "enter a positive custom-material density for time-stepping"
                )
            material = (
                custom_material(
                    self._youngs_modulus.value(),
                    self._modulus_unit.currentText(),
                    self._poisson_ratio.value(),
                    density=density if density > 0 else None,
                )
                if material_name == "custom"
                else get_material(material_name)
            )
            pressures = tuple(self._pressure_entries)
            point_forces = tuple(self._point_force_entries)
            fixed_supports = tuple(entry.support for entry in self._fixed_entries)
            boundary_conditions = build_boundary_conditions(
                self._mesh,
                self._unit.currentText(),
                self._fixed_region,
                pressures,
                point_forces,
                fixed_supports=fixed_supports,
            )
        except ValueError as exc:
            self._status.setText(f"Invalid analysis input: {exc}")
            return

        self._animation_timer.stop()
        self._animation_button.setText("Play")
        worker = _AnalysisWorker(
            self._mesh,
            self._unit.currentText(),
            material,
            boundary_conditions,
            self._mesh_size.value(),
            analysis_method=analysis_method,
        )
        worker.signals.succeeded.connect(self._on_analysis_ready)
        worker.signals.failed.connect(self._on_analysis_failed)
        self._analysis_worker = worker
        self._set_analysis_busy(True)
        self._status.setText(
            "Solving the damped time-stepping analysis..."
            if analysis_method == "transient"
            else "Solving the linear-static analysis..."
        )
        self._thread_pool.start(worker)

    @QtCore.Slot(object)
    def _on_analysis_ready(self, result: object) -> None:
        self._analysis_worker = None
        if not isinstance(result, AnalysisOutput):
            self._set_analysis_busy(False)
            self._status.setText("Analysis returned an unexpected result.")
            return

        self._analysis_output = result
        self._displayed_result_grid = None
        self._animation_frame_index = 0
        if result.transient is not None:
            self._transient_displacement_clim = float(
                np.max(
                    np.linalg.norm(
                        result.transient.displacement_history,
                        axis=2,
                    )
                )
            )
            self._animation_slider.blockSignals(True)
            self._animation_slider.setRange(
                0,
                len(result.transient.times) - 1,
            )
            self._animation_slider.setValue(0)
            self._animation_slider.blockSignals(False)
            self._update_animation_time_label()
            self._result_field.setCurrentIndex(
                self._result_field.findData("displacement")
            )
        else:
            self._animation_slider.setRange(0, 0)
            self._animation_time.setText("Time: --")
        self._clear_probe_table()
        self._probe_button.setEnabled(result.transient is None)
        if result.transient is None:
            self._probe_status.setText(
                "Run an analysis to probe node or element results."
            )
        else:
            self._probe_status.setText(
                "Transient frames currently support displacement animation only."
            )
        nodes = np.asarray(result.mesh.nodes, dtype=np.float64)
        max_displacement = float(
            np.max(np.linalg.norm(result.result.displacements, axis=1))
        )
        max_von_mises_mpa = float(np.max(result.nodal_von_mises)) / 1_000_000.0
        model_size = float(np.linalg.norm(np.ptp(nodes, axis=0)))
        raw_scale = (
            0.1 * model_size / max_displacement
            if max_displacement > 0 and model_size > 0
            else 1.0
        )
        applied_scale = min(
            max(raw_scale, self._deformation_scale.minimum()),
            self._deformation_scale.maximum(),
        )
        self._deformation_scale.blockSignals(True)
        self._deformation_scale.setValue(applied_scale)
        self._deformation_scale.blockSignals(False)
        self._result_field.setEnabled(result.transient is None)
        self._deformation_scale.setEnabled(True)
        self._set_analysis_busy(False)
        self._render_deformed_mesh()
        self.plotter.reset_camera()
        if result.transient is not None:
            comparison = (
                "matches the static result within 2%"
                if result.transient.relative_static_error <= 0.02
                else "differs from the static result by more than 2%"
            )
            self._status.setText(
                "Time-stepping complete: settled displacement "
                f"{comparison} "
                f"({result.transient.relative_static_error:.2%} relative error). "
                "Playing computed time steps."
            )
            self._animation_timer.start()
            self._animation_button.setText("Pause")
            return
        if model_size > 0 and max_displacement > 0.1 * model_size:
            self._status.setText(
                f"Analysis complete (max displacement {max_displacement:.3g} m, "
                f"max Von Mises {max_von_mises_mpa:.3g} MPa; large deflection for "
                f"linear elasticity, display scaled to {applied_scale:g}x). "
                "Click Save results... to export it."
            )
        else:
            self._status.setText(
                f"Analysis complete (max displacement {max_displacement:.3g} m, "
                f"max Von Mises {max_von_mises_mpa:.3g} MPa). "
                "Click Save results... to export it."
            )

    @QtCore.Slot(str)
    def _on_analysis_failed(self, message: str) -> None:
        self._animation_timer.stop()
        self._animation_button.setText("Play")
        self._analysis_worker = None
        self._set_analysis_busy(False)
        self._status.setText(f"Analysis failed: {message}")

    @QtCore.Slot(int)
    def _on_result_field_changed(self, _index: int) -> None:
        self._render_deformed_mesh()

    @QtCore.Slot()
    def _toggle_transient_animation(self) -> None:
        output = self._analysis_output
        transient = getattr(output, "transient", None)
        if output is None or transient is None:
            return
        if self._animation_timer.isActive():
            self._animation_timer.stop()
            self._animation_button.setText("Play")
            return
        if self._animation_frame_index >= len(output.transient.times) - 1:
            self._animation_frame_index = 0
            self._animation_slider.setValue(0)
        self._animation_button.setText("Pause")
        self._animation_timer.start()

    @QtCore.Slot(int)
    def _on_animation_frame_changed(self, frame_index: int) -> None:
        output = self._analysis_output
        if output is None or getattr(output, "transient", None) is None:
            return
        self._animation_frame_index = frame_index
        self._update_animation_time_label()
        self._render_deformed_mesh()

    @QtCore.Slot()
    def _advance_transient_animation(self) -> None:
        output = self._analysis_output
        transient = getattr(output, "transient", None)
        if output is None or transient is None:
            self._animation_timer.stop()
            self._animation_button.setText("Play")
            return
        last_frame = len(transient.times) - 1
        if self._animation_frame_index >= last_frame:
            self._animation_timer.stop()
            self._animation_button.setText("Play")
            return
        self._animation_frame_index += 1
        self._animation_slider.blockSignals(True)
        self._animation_slider.setValue(self._animation_frame_index)
        self._animation_slider.blockSignals(False)
        self._update_animation_time_label()
        self._render_deformed_mesh()
        if self._animation_frame_index == last_frame:
            self._animation_timer.stop()
            self._animation_button.setText("Play")

    def _update_animation_time_label(self) -> None:
        output = self._analysis_output
        transient = getattr(output, "transient", None)
        if output is None or transient is None:
            self._animation_time.setText("Time-step animation unavailable")
            return
        times = transient.times
        frame_index = min(self._animation_frame_index, len(times) - 1)
        self._animation_time.setText(
            f"Time: {times[frame_index]:.4g} / {times[-1]:.4g} s"
        )

    @QtCore.Slot(float)
    def _render_deformed_mesh(self, scale: float | None = None) -> None:
        output = self._analysis_output
        transient = getattr(output, "transient", None)
        state = self._surface_viewer_state()
        if output is None or state is None:
            return
        restart_pick_kind = (
            self._active_pick_kind
            if self._picking_enabled
            and self._active_pick_kind in ("measure", "probe")
            else None
        )
        if restart_pick_kind is not None:
            self.plotter.disable_picking()
            self._picking_enabled = False
        display_scale = self._deformation_scale.value() if scale is None else scale
        display_field = str(self._result_field.currentData() or "displacement")
        if transient is not None:
            frame_index = min(
                self._animation_frame_index,
                len(transient.times) - 1,
            )
            displacements = transient.displacement_history[frame_index]
            display_field = "displacement"
            if (
                scale is None
                and restart_pick_kind is None
                and self._displayed_result_grid is not None
            ):
                self._viewer.update_deformed_mesh(
                    self._displayed_result_grid,
                    output.mesh,
                    displacements,
                    display_scale,
                )
                self._update_animation_time_label()
                return
            display_range = (
                0.0,
                max(
                    self._transient_displacement_clim,
                    np.finfo(np.float64).eps,
                ),
            )
        else:
            displacements = output.result.displacements
            display_range = None
        applied_forces = getattr(output, "applied_forces", None)
        shear_force, bending_moment = (
            nodal_shear_and_bending_moment(
                np.asarray(output.mesh.nodes, dtype=np.float64),
                applied_forces,
                output.result.reaction_forces,
            )
            if applied_forces is not None
            else (None, None)
        )
        self._clear_viewer()
        self._displayed_result_grid = self._viewer.render_deformed_mesh(
            output.mesh,
            displacements,
            display_scale,
            state,
            nodal_von_mises=getattr(output, "nodal_von_mises", None),
            nodal_shear_force=shear_force,
            nodal_bending_moment=bending_moment,
            display_field=display_field,
            display_range=display_range,
        )
        self._render_measurement_overlay()
        self._render_probe_marker()
        if restart_pick_kind is not None:
            self._start_model_picking(restart_pick_kind)

    def closeEvent(self, event: QtCore.QEvent) -> None:
        self._animation_timer.stop()
        if self._worker is not None:
            self._worker.cancel()
        application = QtWidgets.QApplication.instance()
        if application is not None:
            application.focusChanged.disconnect(self._on_load_editor_focus_changed)
        self.plotter.deep_clean()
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
