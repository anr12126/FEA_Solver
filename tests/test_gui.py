import gc
import os
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from fea.boundary_conditions import BoundaryConditions, DisplacementConstraint, PointLoad
from fea.gui import MainWindow, main
from fea.gui_viewer import _pressure_arrow, surface_polydata
from fea.materials import get_material
from fea.meshing import Mesh
from fea.runner import AnalysisOutput, analyze_transient_mesh
from fea.solver import SolverResult
from fea.surface_selection import (
    SurfaceRegionSelector,
    boundary_faces,
    select_coplanar_region,
)


class GuiInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.application.processEvents()
        gc.collect()

    def test_status_text_is_selectable_by_mouse_and_keyboard(self) -> None:
        window = MainWindow()
        try:
            self.assertTrue(window._axes_actor.GetVisibility())
            window._clear_viewer()
            self.assertTrue(window._axes_actor.GetVisibility())
            flags = window._status.textInteractionFlags()
            self.assertTrue(
                flags & QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
            )
            self.assertTrue(
                flags & QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
        finally:
            window.close()

    def test_wheel_over_input_controls_does_not_change_their_values(self) -> None:
        window = MainWindow()
        try:
            window.resize(1080, 700)
            window.show()
            self.application.processEvents()
            scroll_area = window.findChild(QtWidgets.QScrollArea)
            self.assertIsNotNone(scroll_area)
            scrollbar = scroll_area.verticalScrollBar()
            self.assertGreater(scrollbar.maximum(), 0)
            scrollbar.setValue(0)

            wheel = QtGui.QWheelEvent(
                QtCore.QPointF(),
                QtCore.QPointF(),
                QtCore.QPoint(),
                QtCore.QPoint(0, -120),
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
                QtCore.Qt.ScrollPhase.ScrollUpdate,
                False,
            )
            QtWidgets.QApplication.sendEvent(window._mesh_size, wheel)
            self.assertEqual(100.0, window._mesh_size.value())
            self.assertGreater(scrollbar.value(), 0)

            scrollbar.setValue(0)
            wheel = QtGui.QWheelEvent(
                QtCore.QPointF(),
                QtCore.QPointF(),
                QtCore.QPoint(),
                QtCore.QPoint(0, -120),
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
                QtCore.Qt.ScrollPhase.ScrollUpdate,
                False,
            )
            selected_unit = window._unit.currentText()
            QtWidgets.QApplication.sendEvent(window._unit, wheel)
            self.assertEqual(selected_unit, window._unit.currentText())
            self.assertGreater(scrollbar.value(), 0)

            scrollbar.setValue(0)
            wheel = QtGui.QWheelEvent(
                QtCore.QPointF(),
                QtCore.QPointF(),
                QtCore.QPoint(),
                QtCore.QPoint(0, -120),
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
                QtCore.Qt.ScrollPhase.ScrollUpdate,
                False,
            )
            stl_path = window._stl_path.text()
            QtWidgets.QApplication.sendEvent(window._stl_path, wheel)
            self.assertEqual(stl_path, window._stl_path.text())
            self.assertGreater(scrollbar.value(), 0)
        finally:
            window.close()

    def test_simple_beam_is_preselected_without_starting_meshing(self) -> None:
        window = MainWindow()
        try:
            expected_path = Path(__file__).resolve().parents[1] / "Simple_Beam.STL"
            self.assertEqual(str(expected_path), window._stl_path.text())
            self.assertIsNone(window._mesh)
            self.assertIn("stl-preview", window.plotter.actors)
            self.assertEqual((0.0, 1.0, 0.0), window.plotter.camera.up)
            self.assertIn("Generate a preview mesh", window._status.text())
        finally:
            window.close()

    def test_measurement_uses_selected_length_unit(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (0.003, 0.004, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._unit.setCurrentText("mm")
        window._mesh = mesh
        selector = SurfaceRegionSelector(mesh)
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        window._analysis_output = AnalysisOutput(
            output_path=None,
            mesh=mesh,
            result=SolverResult(
                displacements=np.zeros((4, 3)),
                element_stresses=np.zeros((1, 6)),
                element_strains=np.zeros((1, 6)),
                nodal_stresses=np.zeros((4, 6)),
                reaction_forces=np.zeros((4, 3)),
            ),
            nodal_von_mises=np.zeros(4),
            archive_metadata={},
        )
        try:
            window._render_deformed_mesh()
            self.assertFalse(window._clear_measurement_button.isEnabled())
            with (
                patch.object(
                    window.plotter,
                    "enable_surface_point_picking",
                ) as enable,
                patch.object(window.plotter, "disable_picking"),
            ):
                window._toggle_measurement()
                self.assertEqual("cell", enable.call_args.kwargs["picker"])
                self.assertTrue(enable.call_args.kwargs["use_picker"])
                self.assertTrue(window._viewer._hover_picker._pick_points)
                window._set_hovered_point_node(1)
                self.assertIn("hovered-point-node", window.plotter.actors)
                window._on_pick(np.array((0.0, 0.0, 0.0)))
                self.assertTrue(window._clear_measurement_button.isEnabled())
                self.assertIn("Pick the second", window._measurement_status.text())
                window._on_pick(np.array((0.003, 0.004, 0.0)))

            self.assertNotIn("hovered-point-node", window.plotter.actors)
            self.assertIn("Distance: 5 mm", window._measurement_status.text())
            self.assertEqual([0, 1], window._measurement_node_ids)
            self.assertFalse(window._picking_enabled)
            self.assertIn("measurement-line", window.plotter.actors)
            self.assertIn("measurement-points", window.plotter.actors)
            self.assertTrue(window._clear_measurement_button.isEnabled())

            window._clear_measurement_button.click()
            self.assertEqual([], window._measurement_node_ids)
            self.assertNotIn("measurement-line", window.plotter.actors)
            self.assertNotIn("measurement-points", window.plotter.actors)
            self.assertFalse(window._clear_measurement_button.isEnabled())
            self.assertIn("Pick two mesh nodes", window._measurement_status.text())

            with (
                patch.object(window.plotter, "enable_surface_point_picking"),
                patch.object(window.plotter, "disable_picking"),
            ):
                window._toggle_measurement()
                window._on_pick(np.array((0.0, 0.0, 0.0)))
                self.assertIn("measurement-points", window.plotter.actors)
                self.assertTrue(window._clear_measurement_button.isEnabled())
                window._clear_measurement_button.click()

            self.assertFalse(window._picking_enabled)
            self.assertEqual([], window._measurement_node_ids)
            self.assertNotIn("measurement-points", window.plotter.actors)
            self.assertFalse(window._clear_measurement_button.isEnabled())
        finally:
            window.close()

    def test_node_and_element_probes_accumulate_unit_aware_results(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (0.01, 0.0, 0.0),
                (0.0, 0.01, 0.0),
                (0.0, 0.0, 0.01),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        displacements = np.array(
            (
                (0.0, 0.0, 0.0),
                (0.001, 0.0, 0.0),
                (0.0, 0.0, 0.0),
                (0.0, 0.0, 0.0),
            )
        )
        nodal_stresses = np.zeros((4, 6))
        nodal_stresses[1, 0] = 1_000_000.0
        element_stresses = np.array([[2_000_000.0, 0.0, 0.0, 0.0, 0.0, 0.0]])
        output = AnalysisOutput(
            output_path=None,
            mesh=mesh,
            result=SolverResult(
                displacements=displacements,
                element_stresses=element_stresses,
                element_strains=np.zeros((1, 6)),
                nodal_stresses=nodal_stresses,
                reaction_forces=np.zeros((4, 3)),
            ),
            nodal_von_mises=np.array([0.0, 1_000_000.0, 0.0, 0.0]),
            archive_metadata={},
        )
        window._unit.setCurrentText("mm")
        window._mesh = mesh
        window._analysis_output = output
        selector = SurfaceRegionSelector(mesh)
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        try:
            window.show()
            self.application.processEvents()
            self.assertGreater(window._probe_table.width(), 600)
            window._render_deformed_mesh()
            with (
                patch.object(window.plotter, "enable_surface_point_picking") as enable,
                patch.object(window.plotter, "disable_picking"),
            ):
                window._toggle_probe()
                self.assertEqual("cell", enable.call_args.kwargs["picker"])
                self.assertTrue(enable.call_args.kwargs["use_picker"])
                self.assertTrue(window._viewer._hover_picker._pick_points)
                window._set_hovered_point_node(1)
                self.assertIn("hovered-point-node", window.plotter.actors)
                expected_pos = np.asarray(mesh.nodes[1]) + displacements[1]
                hover_bounds = window.plotter.actors["hovered-point-node"].GetBounds()
                self.assertTrue(
                    np.allclose(hover_bounds[::2], expected_pos, atol=1e-6)
                )
                self.assertTrue(window._probe_hover_card.isVisible())
                self.assertEqual("NODE 1", window._probe_hover_card._header.text())
                self.assertEqual("1 MPa", window._probe_hover_card._stress_value.text())
                self.assertEqual("1 mm", window._probe_hover_card._disp_value.text())
                self.assertEqual("1, 0, 0 mm", window._probe_hover_card._vector_value.text())

                window._probe_stress_unit.setCurrentText("kPa")
                self.assertEqual("1000 kPa", window._probe_hover_card._stress_value.text())
                window._probe_stress_unit.setCurrentText("MPa")

                window._probe_entity.setCurrentIndex(1)
                self.assertEqual("cell", enable.call_args.kwargs["picker"])
                self.assertFalse(window._viewer._hover_picker._pick_points)
                self.assertNotIn("hovered-point-node", window.plotter.actors)
                self.assertFalse(window._probe_hover_card.isVisible())
                window._cancel_picking()
            window._probe_entity.setCurrentIndex(0)

            node_pick = np.asarray(mesh.nodes[1]) + displacements[1]
            window._on_probe_pick(node_pick)

            self.assertEqual(2, window._probe_table.rowCount())
            self.assertEqual("Displacement", window._probe_table.item(0, 1).text())
            self.assertEqual("Stress", window._probe_table.item(1, 1).text())
            self.assertIn("X=1", window._probe_status.text())
            self.assertIn("Magnitude=1 mm", window._probe_status.text())
            self.assertIn("Von Mises=1 MPa", window._probe_status.text())

            window._probe_entity.setCurrentIndex(1)
            element_pick = np.mean(np.asarray(mesh.nodes), axis=0)
            window._on_probe_pick(element_pick)
            self.assertEqual(4, window._probe_table.rowCount())
            self.assertEqual("Displacement", window._probe_table.item(2, 1).text())
            self.assertEqual("Stress", window._probe_table.item(3, 1).text())
            self.assertIn("Magnitude=0.25 mm", window._probe_status.text())
            self.assertIn("xx=2", window._probe_status.text())
            self.assertIn("Von Mises=2 MPa", window._probe_status.text())

            # Selecting an earlier node row in the probe table moves the 3D highlight to that node.
            window._probe_table.selectRow(0)
            self.assertEqual(("node", 1), window._probe_marker)
            self.assertIn("probe-selection-marker", window.plotter.actors)
            marker_bounds = window.plotter.actors["probe-selection-marker"].GetBounds()
            self.assertTrue(
                np.allclose(marker_bounds[::2], np.asarray(mesh.nodes[1]) + displacements[1], atol=1e-6)
            )

            window._probe_table.selectRow(3)
            self.assertEqual(("element", 0), window._probe_marker)
            elem_bounds = window.plotter.actors["probe-selection-marker"].GetBounds()
            expected_elem_center = np.mean(np.asarray(mesh.nodes) + displacements, axis=0)
            self.assertTrue(
                np.allclose(elem_bounds[::2], expected_elem_center, atol=1e-6)
            )

            window._clear_probe_table()
            self.assertEqual(0, window._probe_table.rowCount())
            self.assertFalse(window._probe_clear_button.isEnabled())
            self.assertNotIn("probe-selection-marker", window.plotter.actors)

            window._probe_entity.setCurrentIndex(0)
            window._result_field.setCurrentIndex(4)
            self.assertIn("boundary-surface", window.plotter.actors)
            self.assertNotIn("deformed-mesh", window.plotter.actors)
            with (
                patch.object(window.plotter, "enable_surface_point_picking"),
                patch.object(window.plotter, "disable_picking"),
            ):
                window._toggle_probe()
                window._viewer._hover_picker._last_qt_position = QtCore.QPoint(180, 140)
                window._set_hovered_point_node(1)
                self.assertTrue(window._probe_hover_card.isVisible())
                hover_bounds = window.plotter.actors["hovered-point-node"].GetBounds()
                self.assertTrue(
                    np.allclose(hover_bounds[::2], np.asarray(mesh.nodes[1]), atol=1e-6)
                )
                window._interactor_hover_filter.eventFilter(
                    window.plotter.interactor,
                    QtCore.QEvent(QtCore.QEvent.Type.Leave),
                )
                self.assertIsNone(window._hovered_point_node)
                self.assertFalse(window._probe_hover_card.isVisible())
                window._cancel_picking()
        finally:
            window.close()

    def test_initial_stl_preview_updates_and_returns_when_mesh_inputs_change(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        modified_stl = Path(__file__).resolve().parents[1] / "Modified_Beam.STL"
        try:
            self.assertIn("stl-preview", window.plotter.actors)

            window._stl_path.setText(str(modified_stl))
            self.assertIn("stl-preview", window.plotter.actors)
            self.assertEqual(modified_stl, window._stl_preview_path)

            window._on_mesh_ready(mesh)
            self.assertNotIn("stl-preview", window.plotter.actors)
            self.assertIn("boundary-surface", window.plotter.actors)

            window._unit.setCurrentText("m")
            self.assertIsNone(window._mesh)
            self.assertIn("stl-preview", window.plotter.actors)
            self.assertNotIn("boundary-surface", window.plotter.actors)
        finally:
            window.close()

    def test_result_viewer_switches_between_displacement_and_stress_and_scales_large_deflection(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (10.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 0.15),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        displacements = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, -15.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ],
            dtype=np.float64,
        )
        applied_forces = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, -1000.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ],
            dtype=np.float64,
        )
        reaction_forces = np.array(
            [
                [0.0, 0.0, 1000.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ],
            dtype=np.float64,
        )
        analysis = AnalysisOutput(
            output_path=None,
            mesh=mesh,
            result=SolverResult(
                displacements=displacements,
                element_stresses=np.zeros((1, 6)),
                element_strains=np.zeros((1, 6)),
                nodal_stresses=np.zeros((4, 6)),
                reaction_forces=reaction_forces,
            ),
            nodal_von_mises=np.array([1e6, 2e6, 3e6, 4e6]),
            archive_metadata={},
            applied_forces=applied_forces,
        )
        try:
            self.assertFalse(window._result_field.isEnabled())

            window._on_analysis_ready(analysis)

            self.assertTrue(window._result_field.isEnabled())
            self.assertLess(window._deformation_scale.value(), 1.0)
            self.assertAlmostEqual(
                0.1 * float(np.linalg.norm(np.ptp(np.asarray(mesh.nodes), axis=0))) / 15.0,
                window._deformation_scale.value(),
                places=4,
            )
            self.assertIn("large deflection", window._status.text())
            self.assertIn("4 MPa", window._status.text())
            deformed_dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertEqual("displacement_magnitude_m", deformed_dataset.active_scalars_name)

            window._result_field.setCurrentIndex(1)
            deformed_dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertEqual("von_mises_stress_mpa", deformed_dataset.active_scalars_name)

            window._result_field.setCurrentIndex(2)
            deformed_dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertEqual("shear_force_n", deformed_dataset.active_scalars_name)

            window._result_field.setCurrentIndex(3)
            deformed_dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertEqual("bending_moment_nm", deformed_dataset.active_scalars_name)

            window._result_field.setCurrentIndex(4)
            self.assertEqual("none", window._result_field.currentData())
            self.assertFalse(window._deformation_scale.isEnabled())
            self.assertNotIn("deformed-mesh", window.plotter.actors)
            self.assertNotIn("deformation-scale-label", window.plotter.actors)
            self.assertIn("boundary-surface", window.plotter.actors)
            self.assertTrue(np.allclose(np.asarray(mesh.nodes), window._displayed_model_nodes()))

            window._mesh = Mesh(
                nodes=tuple((x * 1000.0, y * 1000.0, z * 1000.0) for x, y, z in mesh.nodes),
                tetrahedra=mesh.tetrahedra,
            )
            window._surface_faces = selector.faces
            window._surface = surface_polydata(window._mesh, selector.faces)
            window._render_deformed_mesh()
            none_bounds = window.plotter.actors["boundary-surface"].GetBounds()
            self.assertAlmostEqual(10.0, none_bounds[1], places=5)
            window._mesh = mesh
            window._surface = surface_polydata(mesh, selector.faces)

            window._result_field.setCurrentIndex(0)
            self.assertTrue(window._deformation_scale.isEnabled())
            deformed_dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertEqual("displacement_magnitude_m", deformed_dataset.active_scalars_name)

            window._discard_analysis_output()
            self.assertFalse(window._result_field.isEnabled())
        finally:
            window.close()

    def test_stl_picker_opens_at_workspace_root(self) -> None:
        window = MainWindow()
        workspace_root = Path(__file__).resolve().parents[1]
        try:
            with patch(
                "fea.gui.QtWidgets.QFileDialog.getOpenFileName",
                return_value=("", ""),
            ) as get_open_file_name:
                window._browse_for_stl()

            self.assertEqual(
                str(workspace_root),
                get_open_file_name.call_args.args[2],
            )
        finally:
            window.close()

    def test_professional_workspace_shell_keeps_actions_and_status_visible(self) -> None:
        window = MainWindow()
        try:
            self.assertIsNotNone(window.findChild(QtWidgets.QFrame, "appHeader"))
            self.assertIsNotNone(window.findChild(QtWidgets.QFrame, "viewerPanel"))
            self.assertEqual("statusPanel", window._status.parentWidget().objectName())
            self.assertEqual("primaryAction", window._mesh_button.objectName())
            self.assertEqual("primaryAction", window._run_button.objectName())
            self.assertTrue(
                all(
                    isinstance(
                        group.graphicsEffect(),
                        QtWidgets.QGraphicsDropShadowEffect,
                    )
                    for group in window.findChildren(QtWidgets.QGroupBox)
                )
            )
        finally:
            window.close()

    def test_pressure_and_point_sections_contain_their_own_entry_lists(self) -> None:
        window = MainWindow()
        try:
            fixed_group = window.findChild(QtWidgets.QGroupBox, "fixedSupportSection")
            pressure_group = window.findChild(QtWidgets.QGroupBox, "pressureLoadSection")
            point_group = window.findChild(QtWidgets.QGroupBox, "pointLoadSection")
            self.assertIsNotNone(fixed_group)
            self.assertIsNotNone(pressure_group)
            self.assertIsNotNone(point_group)
            self.assertIsNone(
                window.findChild(QtWidgets.QGroupBox, "appliedLoadsSection")
            )
            for fixed_widget in (
                window._select_surface_button,
                *window._fix_axes.values(),
                window._selection_status,
                window._save_fixture_button,
                window._cancel_fixture_edit_button,
                window._fixed_list,
                window._edit_fixture_button,
                window._remove_fixture_button,
                window._selection_instructions,
            ):
                self.assertIs(fixed_widget.parentWidget(), fixed_group)
                self.assertIsNotNone(fixed_group.layout())
            window.show()
            self.application.processEvents()
            self.assertTrue(window._select_surface_button.isVisibleTo(window))
            self.assertTrue(window._selection_status.isVisibleTo(window))
            self.assertTrue(all(cb.isVisibleTo(window) for cb in window._fix_axes.values()))
            self.assertIs(window._pressure_list.parentWidget(), pressure_group)
            self.assertIs(window._edit_pressure_button.parentWidget(), pressure_group)
            self.assertIs(window._remove_pressure_button.parentWidget(), pressure_group)
            self.assertIs(window._point_force_list.parentWidget(), point_group)
            self.assertIs(window._edit_point_force_button.parentWidget(), point_group)
            self.assertIs(window._remove_point_force_button.parentWidget(), point_group)
        finally:
            window.close()

    def test_running_analysis_does_not_prompt_to_save_results(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._mesh_source_path = Path(window._stl_path.text()).expanduser()
        window._mesh_source_unit = window._unit.currentText()
        window._mesh_source_size = window._mesh_size.value()
        window._fixed_region = select_coplanar_region(mesh, 0)
        window._point_force_entries = [
            SimpleNamespace(
                node_id=3,
                components=(1.0, 0.0, 0.0),
                unit="N",
            )
        ]
        worker = Mock()
        try:
            with (
                patch("fea.gui.build_boundary_conditions", return_value=object()),
                patch("fea.gui._AnalysisWorker", return_value=worker) as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
                patch(
                    "fea.gui.QtWidgets.QFileDialog.getSaveFileName"
                ) as save_dialog,
            ):
                window._run_analysis()

            save_dialog.assert_not_called()
            worker_type.assert_called_once()
            start_worker.assert_called_once_with(worker)
            self.assertFalse(window._save_results_button.isEnabled())
        finally:
            window.close()

    def test_transient_custom_material_requires_and_passes_density(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._mesh_source_path = Path(window._stl_path.text()).expanduser()
        window._mesh_source_unit = window._unit.currentText()
        window._mesh_source_size = window._mesh_size.value()
        window._fixed_entries = [
            SimpleNamespace(support=SimpleNamespace(region=object()))
        ]
        window._point_force_entries = [
            SimpleNamespace(node_id=3, components=(1.0, 0.0, 0.0), unit="N")
        ]
        window._material.setCurrentText("custom")
        window._analysis_method.setCurrentIndex(1)
        try:
            self.assertFalse(window._density.isHidden())
            with (
                patch("fea.gui.build_boundary_conditions", return_value=object()),
                patch("fea.gui._AnalysisWorker") as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
            ):
                window._run_analysis()

            worker_type.assert_not_called()
            start_worker.assert_not_called()
            self.assertIn("density", window._status.text())

            window._density.setValue(2700.0)
            worker = Mock()
            with (
                patch("fea.gui.build_boundary_conditions", return_value=object()),
                patch("fea.gui._AnalysisWorker", return_value=worker) as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
            ):
                window._run_analysis()

            self.assertEqual(
                2700.0,
                worker_type.call_args.args[2].density,
            )
            self.assertEqual("transient", worker_type.call_args.kwargs["analysis_method"])
            start_worker.assert_called_once_with(worker)
        finally:
            window.close()

    def test_transient_analysis_can_be_played_and_scrubbed_in_gui(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        faces = boundary_faces(mesh)
        window._mesh = mesh
        window._surface_faces = faces
        window._surface = surface_polydata(mesh, faces)
        conditions = BoundaryConditions(
            forces=(PointLoad((3,), (10.0, 0.0, 0.0)),),
            displacements=(
                DisplacementConstraint((0, 1, 2), (0.0, 0.0, 0.0)),
            ),
        )
        analysis = analyze_transient_mesh(
            mesh,
            "m",
            get_material("steel"),
            conditions,
        )
        try:
            window._on_analysis_ready(analysis)

            self.assertTrue(window._animation_button.isEnabled())
            self.assertTrue(window._animation_slider.isEnabled())
            self.assertFalse(window._result_field.isEnabled())
            self.assertFalse(window._probe_button.isEnabled())
            self.assertTrue(window._animation_timer.isActive())
            self.assertIn("static result", window._status.text())
            self.assertEqual(
                len(analysis.transient.times) - 1,
                window._animation_slider.maximum(),
            )

            window._animation_button.click()
            self.assertFalse(window._animation_timer.isActive())
            window._animation_slider.setValue(window._animation_slider.maximum())
            dataset = window.plotter.actors["deformed-mesh"].mapper.dataset
            self.assertGreater(
                float(np.linalg.norm(dataset.points - np.asarray(mesh.nodes))),
                0.0,
            )
            self.assertIn(" / ", window._animation_time.text())
        finally:
            window.close()

    def test_analysis_requires_fixed_support_and_at_least_one_load(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        window._mesh_source_path = Path(window._stl_path.text()).expanduser()
        window._mesh_source_unit = window._unit.currentText()
        window._mesh_source_size = window._mesh_size.value()
        try:
            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()
            self.assertFalse(window._run_button.isEnabled())

            window._selected_pressure_region = selector.select_coplanar_region(0)
            window._pressure_value.setValue(2.0)
            window._add_pressure()
            self.assertFalse(window._run_button.isEnabled())

            with (
                patch("fea.gui._AnalysisWorker") as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
            ):
                window._run_analysis()

            worker_type.assert_not_called()
            start_worker.assert_not_called()
            self.assertIn("fixed-support", window._status.text())

            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=0):
                window._on_pick(np.array((0.2, 0.2, 0.0)))
            self.assertTrue(window._run_button.isEnabled())
            self.assertIn("fixture-symbol-0", window.plotter.actors)

            window._pressure_list.setCurrentRow(0)
            window._remove_selected_pressure()
            self.assertTrue(window._run_button.isEnabled())
            window._point_force_list.setCurrentRow(0)
            window._remove_selected_point_force()
            self.assertFalse(window._run_button.isEnabled())

            with (
                patch("fea.gui._AnalysisWorker") as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
            ):
                window._run_analysis()

            worker_type.assert_not_called()
            start_worker.assert_not_called()
            self.assertIn("Add a pressure or point force", window._status.text())

            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()
            self.assertTrue(window._run_button.isEnabled())

            window._on_mesh_ready(mesh)
            self.assertFalse(window._run_button.isEnabled())
        finally:
            window.close()

    def test_save_results_button_opens_dialog_and_starts_save_worker(self) -> None:
        window = MainWindow()
        analysis = object()
        selected_path = Path(tempfile.gettempdir()) / "fea-results"
        worker = Mock()
        try:
            window._analysis_output = analysis
            window._save_results_button.setEnabled(True)
            with (
                patch(
                    "fea.gui.QtWidgets.QFileDialog.getSaveFileName",
                    return_value=(str(selected_path), ""),
                ) as save_dialog,
                patch("fea.gui._SaveResultsWorker", return_value=worker) as worker_type,
                patch.object(window._thread_pool, "start") as start_worker,
            ):
                window._save_results_button.click()

            save_dialog.assert_called_once()
            worker_type.assert_called_once_with(
                analysis,
                selected_path.with_suffix(".npz"),
            )
            start_worker.assert_called_once_with(worker)
            self.assertFalse(window._save_results_button.isEnabled())

            window._on_results_saved(str(selected_path.with_suffix(".npz")))

            self.assertEqual("Save raw data...", window._save_results_button.text())
            self.assertEqual("Save PNG...", window._save_png_button.text())
            self.assertTrue(window._save_results_button.isEnabled())
            self.assertIn("Results saved", window._status.text())
        finally:
            window.close()

    def test_save_png_button_exports_viewport_png_and_validates_extension(self) -> None:
        window = MainWindow()
        try:
            window.show()
            self.application.processEvents()
            self.assertFalse(window._save_png_button.isEnabled())

            window._analysis_output = object()
            window._update_result_controls()
            self.assertTrue(window._save_png_button.isEnabled())

            with tempfile.TemporaryDirectory() as tmpdir:
                target_without_ext = Path(tmpdir) / "viewport_capture"
                with patch(
                    "fea.gui.QtWidgets.QFileDialog.getSaveFileName",
                    return_value=(str(target_without_ext), "PNG image (*.png)"),
                ):
                    window._save_png_button.click()

                expected_png = target_without_ext.with_suffix(".png")
                self.assertTrue(expected_png.is_file())
                self.assertTrue(expected_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertIn("Viewport PNG saved", window._status.text())

                bad_path = Path(tmpdir) / "viewport_capture.jpg"
                with patch(
                    "fea.gui.QtWidgets.QFileDialog.getSaveFileName",
                    return_value=(str(bad_path), ""),
                ):
                    window._save_png_button.click()
                self.assertFalse(bad_path.exists())
                self.assertIn(".png", window._status.text())

            window._discard_analysis_output()
            self.assertFalse(window._save_png_button.isEnabled())
        finally:
            window.close()

    def test_point_force_is_previewed_before_it_is_added(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        window._selected_point_node = 3
        try:
            window._force_components["z"].setValue(-50.0)

            self.assertEqual([], window._point_force_entries)
            self.assertIn("point-load-preview-arrow", window.plotter.actors)
            self.assertGreater(
                window.plotter.actors["point-load-preview-arrow"].GetBounds()[4],
                1.0,
            )
            self.assertIn("Previewing", window._point_force_preview_status.text())

            window._add_point_force()

            self.assertEqual(1, len(window._point_force_entries))
            self.assertNotIn("point-load-preview-arrow", window.plotter.actors)
            self.assertIn("point-load-arrow-0", window.plotter.actors)
            self.assertGreater(
                window.plotter.actors["point-load-arrow-0"].GetBounds()[4],
                1.0,
            )
        finally:
            window.close()

    def test_load_previews_disappear_when_another_selection_tool_starts(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        window._selected_pressure_region = select_coplanar_region(mesh, 0)
        try:
            window._pressure_value.setValue(2.0)
            self.assertTrue(
                any(name.startswith("pressure-preview-arrow") for name in window.plotter.actors)
            )

            window._toggle_picking("point")
            self.assertFalse(
                any(name.startswith("pressure-preview-arrow") for name in window.plotter.actors)
            )

            window._cancel_picking()
            window._selected_point_node = 3
            window._force_components["z"].setValue(-50.0)
            self.assertIn("point-load-preview-arrow", window.plotter.actors)

            window._toggle_picking("pressure")
            self.assertNotIn("point-load-preview-arrow", window.plotter.actors)
        finally:
            window.close()

    def test_load_preview_hides_when_editor_loses_focus_but_committed_arrows_remain(
        self,
    ) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        region = select_coplanar_region(mesh, 0)
        window._selected_pressure_region = region
        try:
            window._pressure_value.setValue(2.0)
            window._add_pressure()
            window._selected_pressure_region = region
            window._pressure_preview_active = True
            window._pressure_value.setValue(3.0)
            self.assertIn("pressure-preview-arrow-0", window.plotter.actors)

            window._on_load_editor_focus_changed(
                window._pressure_value,
                window._run_button,
            )

            self.assertNotIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertIn("pressure-arrow-0-0", window.plotter.actors)

            window._active_load_preview = "pressure"
            window._picking_enabled = True
            window._active_pick_kind = "pressure"
            with patch.object(window, "_render_current_model") as render_model:
                window._on_load_editor_focus_changed(
                    window._pressure_value,
                    window._run_button,
                )

            render_model.assert_not_called()
            self.assertTrue(window._picking_enabled)
            self.assertEqual("pressure", window._active_pick_kind)
            self.assertIsNone(window._active_load_preview)
        finally:
            window.close()

    def test_pressure_arrow_reverses_for_negative_pressure(self) -> None:
        surface_normal = np.array((0.0, 0.0, 1.0))
        positive = _pressure_arrow(
            np.zeros(3),
            surface_normal,
            1.0,
            1.0,
        )
        negative = _pressure_arrow(
            np.zeros(3),
            surface_normal,
            -1.0,
            1.0,
        )

        self.assertTrue(np.array_equal(surface_normal, (0.0, 0.0, 1.0)))
        self.assertAlmostEqual(0.0, positive.bounds[4], places=6)
        self.assertAlmostEqual(1.0, positive.bounds[5], places=6)
        self.assertAlmostEqual(-1.0, negative.bounds[4], places=6)
        self.assertAlmostEqual(0.0, negative.bounds[5], places=6)

    def test_added_pressure_renders_arrows_on_its_surface_patch(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        base_seed = next(
            cell_id
            for cell_id, face in enumerate(window._surface_faces)
            if all(mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        window._selected_pressure_region = select_coplanar_region(mesh, base_seed)
        try:
            window._pressure_value.setValue(2.0)
            self.assertIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertEqual([], window._pressure_entries)
            self.assertNotIn("pressure-arrow-0-0", window.plotter.actors)
            window._add_pressure()

            self.assertEqual(1, len(window._pressure_entries))
            self.assertNotIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertIn("pressure-arrow-0-0", window.plotter.actors)
            self.assertLess(
                window.plotter.actors["pressure-arrow-0-0"].GetBounds()[5],
                0.0,
            )

            window._pressure_value.setValue(-2.0)
            self.assertIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertEqual(1, len(window._pressure_entries))
            self.assertLess(
                window.plotter.actors["pressure-preview-arrow-0"].GetBounds()[5],
                0.0,
            )
            window._add_pressure()
            self.assertNotIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertIn("pressure-arrow-1-0", window.plotter.actors)
            self.assertLess(
                window.plotter.actors["pressure-arrow-1-0"].GetBounds()[5],
                0.0,
            )
        finally:
            window.close()

    def test_removed_loads_clear_highlights_after_the_last_matching_load(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        region = selector.select_coplanar_region(0)
        window._selected_pressure_region = region
        try:
            window._pressure_value.setValue(2.0)
            window._add_pressure()
            window._add_pressure()

            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()
            window._force_components["x"].setValue(10.0)
            window._add_point_force()
            self.assertIn("point-load-nodes", window.plotter.actors)

            window._pressure_list.setCurrentRow(0)
            window._remove_selected_pressure()
            self.assertEqual(region, window._selected_pressure_region)
            self.assertTrue(
                np.all(
                    window._surface.cell_data["selection_state"][
                        np.asarray(region.cell_ids)
                    ]
                    == 3
                )
            )
            self.assertTrue(
                any(
                    name.startswith("pressure-arrow-")
                    for name in window.plotter.actors
                )
            )

            window._pressure_list.setCurrentRow(0)
            window._remove_selected_pressure()
            self.assertIsNone(window._selected_pressure_region)
            self.assertEqual(
                "No pressure surface picked",
                window._pressure_selection_status.text(),
            )
            self.assertTrue(
                np.all(window._surface.cell_data["selection_state"] == 0)
            )
            self.assertFalse(
                any(
                    name.startswith("pressure-arrow-")
                    for name in window.plotter.actors
                )
            )

            window._point_force_list.setCurrentRow(0)
            window._remove_selected_point_force()
            self.assertEqual(3, window._selected_point_node)
            self.assertIn("point-load-nodes", window.plotter.actors)

            window._point_force_list.setCurrentRow(0)
            window._remove_selected_point_force()
            self.assertIsNone(window._selected_point_node)
            self.assertEqual(
                "No mesh node picked",
                window._point_selection_status.text(),
            )
            self.assertNotIn("point-load-nodes", window.plotter.actors)
            self.assertNotIn("point-load-preview-node", window.plotter.actors)
            self.assertNotIn("point-load-preview-arrow", window.plotter.actors)
        finally:
            window.close()

    def test_picking_guidance_uses_status_instead_of_viewport_overlay(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        try:
            with (
                patch.object(window.plotter, "enable_surface_point_picking") as enable,
                patch.object(window.plotter, "disable_picking"),
            ):
                window._toggle_picking("fixed")
                self.assertFalse(enable.call_args.kwargs["show_message"])
                self.assertIn("planar patch", window._status.text())

                window._toggle_picking("point")
                self.assertFalse(enable.call_args.kwargs["show_message"])
                self.assertIn("point force", window._status.text())
        finally:
            window.close()

    def test_pressure_and_point_picks_start_their_hover_modes(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        try:
            with (
                patch.object(window.plotter, "enable_surface_point_picking"),
                patch.object(window.plotter, "disable_picking"),
                patch.object(window._viewer, "start_surface_hover") as surface_hover,
                patch.object(window._viewer, "start_point_hover") as point_hover,
            ):
                window._toggle_picking("pressure")
                surface_hover.assert_called_once_with(
                    window._set_hovered_surface_cell
                )

                window._toggle_picking("point")
                point_hover.assert_called_once_with(
                    window._set_hovered_point_node
                )
        finally:
            window.close()

    def test_surface_and_point_picking_restrict_picker_to_boundary_surface(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_region_selector = SurfaceRegionSelector(mesh)
        window._surface_faces = window._surface_region_selector.faces
        window._surface = surface_polydata(mesh, window._surface_faces)
        window._fixed_region = window._surface_region_selector.select_coplanar_region(0)
        try:
            window._render_surface()
            window._toggle_picking("point")

            picker = window.plotter.iren.picker
            self.assertEqual(1, picker.GetPickFromList())
            self.assertEqual(1, picker.GetPickList().GetNumberOfItems())
            self.assertIs(
                window.plotter.actors["boundary-surface"],
                picker.GetPickList().GetItemAsObject(0),
            )
            self.assertFalse(window.plotter.actors["fixture-symbol-0"].GetPickable())

            occluded_picker = Mock()
            occluded_picker.GetCellId.return_value = -1
            occluded_picker.GetPointId.return_value = 3
            window._on_pick(np.array((0.0, 0.0, 1.0)), occluded_picker)
            self.assertIn("Could not identify the picked mesh node", window._status.text())
            self.assertIsNone(window._selected_point_node)

            window._toggle_picking("point")
            front_picker = Mock()
            front_picker.GetCellId.return_value = 0
            front_picker.GetPointId.return_value = 2
            window._on_pick(np.array((0.2, 0.5, 0.0)), front_picker)
            self.assertEqual(2, window._selected_point_node)

            # Verify surface selection honors the exact intersected triangle from
            # picker.GetCellId() even when picked coordinates sit closer to another face.
            window._toggle_picking("pressure")
            window._set_hovered_surface_cell(2)
            hovered_cells = window._hovered_surface_region.cell_ids
            edge_picker = Mock()
            edge_picker.GetCellId.return_value = 2
            window._on_pick(np.array((0.2, 0.2, 0.0)), edge_picker)
            self.assertEqual(hovered_cells, window._selected_pressure_region.cell_ids)
        finally:
            window.close()

    def test_editing_pressure_and_point_force_updates_entries_in_place(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        window._selected_pressure_region = selector.select_coplanar_region(0)
        try:
            window._pressure_value.setValue(2.0)
            window._pressure_unit.setCurrentText("MPa")
            window._add_pressure()
            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()

            window._pressure_list.setCurrentRow(0)
            window._edit_selected_pressure()
            self.assertEqual("Save pressure", window._add_pressure_button.text())
            self.assertEqual(2.0, window._pressure_value.value())
            window._pressure_value.setValue(-50.0)
            window._pressure_unit.setCurrentText("kPa")
            window._pressure_direction.setCurrentText("Y axis")
            self.assertEqual("Save pressure", window._add_pressure_button.text())
            window._add_pressure()
            self.assertEqual(1, len(window._pressure_entries))
            self.assertEqual(-50.0, window._pressure_entries[0].magnitude)
            self.assertEqual("kPa", window._pressure_entries[0].unit)
            self.assertEqual("y", window._pressure_entries[0].direction_mode)
            self.assertIn("Y-axis pressure", window._pressure_list.item(0).text())
            self.assertIn("-50 kPa", window._pressure_list.item(0).text())
            self.assertEqual("Add Y-axis pressure", window._add_pressure_button.text())

            window._pressure_list.setCurrentRow(0)
            window._edit_selected_pressure()
            self.assertEqual("y", window._selected_pressure_direction())
            window._pressure_direction.setCurrentText("Normal to surface")
            window._add_pressure()
            self.assertEqual("normal", window._pressure_entries[0].direction_mode)
            self.assertEqual("Add normal pressure", window._add_pressure_button.text())
            self.assertIn("pressure-arrow-0-0", window.plotter.actors)

            window._point_force_list.setCurrentRow(0)
            window._edit_selected_point_force()
            self.assertEqual("Save point force", window._add_point_force_button.text())
            self.assertEqual(10.0, window._force_components["x"].value())
            window._force_components["y"].setValue(-25.0)
            window._force_unit.setCurrentText("kN")
            window._add_point_force()
            self.assertEqual(1, len(window._point_force_entries))
            self.assertEqual((10.0, -25.0, 0.0), window._point_force_entries[0].components)
            self.assertEqual("kN", window._point_force_entries[0].unit)
            self.assertIn("(10, -25, 0) kN", window._point_force_list.item(0).text())
            self.assertEqual("Add point force", window._add_point_force_button.text())

            window._pressure_list.setCurrentRow(0)
            window._edit_selected_pressure()
            window._cancel_pressure_edit()
            self.assertIsNone(window._editing_pressure_index)
            self.assertEqual("Add normal pressure", window._add_pressure_button.text())

            window._point_force_list.setCurrentRow(0)
            window._edit_selected_point_force()
            window._cancel_point_edit()
            self.assertIsNone(window._editing_point_force_index)
            self.assertEqual("Add point force", window._add_point_force_button.text())
        finally:
            window.close()

    def test_editing_and_removing_multiple_fixed_supports(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        window._selected_point_node = 3
        window._force_components["x"].setValue(10.0)
        window._add_point_force()
        try:
            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=0):
                window._on_pick(np.array((0.2, 0.2, 0.0)))
            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=1):
                window._on_pick(np.array((0.2, 0.0, 0.2)))

            self.assertEqual(2, len(window._fixed_entries))
            self.assertIn("fixture-symbol-0", window.plotter.actors)
            self.assertIn("fixture-1-symbol-0", window.plotter.actors)
            self.assertTrue(window._run_button.isEnabled())

            window._fixed_list.setCurrentRow(0)
            window._edit_selected_fixture()
            window._fix_axes["y"].setChecked(False)
            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=2):
                window._on_pick(np.array((0.0, 0.2, 0.2)))
            window._save_edited_fixture()

            self.assertEqual((True, False, True), window._fixed_entries[0].support.axes)
            self.assertEqual(
                selector.select_coplanar_region(2),
                window._fixed_entries[0].support.region,
            )
            self.assertIn("(X, Z)", window._fixed_list.item(0).text())

            window._fixed_list.setCurrentRow(1)
            window._remove_selected_fixture()
            self.assertEqual(1, len(window._fixed_entries))
            self.assertTrue(window._run_button.isEnabled())

            window._fixed_list.setCurrentRow(0)
            window._remove_selected_fixture()
            self.assertEqual(0, len(window._fixed_entries))
            self.assertFalse(window._run_button.isEnabled())
        finally:
            window.close()

    def test_reset_all_loads_and_fixtures_clears_boundary_state_and_overlays(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        try:
            self.assertFalse(window._reset_boundaries_button.isEnabled())

            window._fix_axes["y"].setChecked(False)
            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=0):
                window._on_pick(np.array((0.2, 0.2, 0.0)))
            window._selected_pressure_region = selector.select_coplanar_region(1)
            window._pressure_value.setValue(2.0)
            window._add_pressure()
            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()

            self.assertTrue(window._reset_boundaries_button.isEnabled())
            self.assertTrue(window._run_button.isEnabled())

            window._reset_boundaries_button.click()

            self.assertEqual([], window._fixed_entries)
            self.assertEqual([], window._pressure_entries)
            self.assertEqual([], window._point_force_entries)
            self.assertEqual(0, window._fixed_list.count())
            self.assertEqual(0, window._pressure_list.count())
            self.assertEqual(0, window._point_force_list.count())
            self.assertIsNone(window._selected_pressure_region)
            self.assertIsNone(window._selected_point_node)
            self.assertEqual(0.0, window._pressure_value.value())
            self.assertTrue(all(cb.isChecked() for cb in window._fix_axes.values()))
            self.assertFalse(window._reset_boundaries_button.isEnabled())
            self.assertFalse(window._run_button.isEnabled())
            self.assertTrue(np.all(window._surface.cell_data["selection_state"] == 0))
            self.assertNotIn("fixture-symbol-0", window.plotter.actors)
            self.assertNotIn("point-load-nodes", window.plotter.actors)
            self.assertIn("reset", window._status.text().lower())
        finally:
            window.close()

    def test_surface_hover_highlights_and_clears_entire_coplanar_patch(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (1.0, 1.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.5, 0.5, 1.0),
            ),
            tetrahedra=((0, 1, 2, 4), (0, 2, 3, 4)),
        )
        window._mesh = mesh
        window._surface_region_selector = SurfaceRegionSelector(mesh)
        window._surface_faces = window._surface_region_selector.faces
        window._surface = surface_polydata(mesh, window._surface_faces)
        bottom_cell_id = next(
            cell_id
            for cell_id, face in enumerate(window._surface_faces)
            if all(mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        region = select_coplanar_region(mesh, bottom_cell_id)
        try:
            window._render_surface()
            with patch.object(window.plotter, "render"):
                window._set_hovered_surface_cell(bottom_cell_id)
                self.assertEqual(region, window._hovered_surface_region)
                self.assertTrue(
                    np.all(
                        window._surface.cell_data["selection_state"][
                            np.asarray(region.cell_ids)
                        ]
                        == 4
                    )
                )

                window._set_hovered_surface_cell(-1)
                self.assertIsNone(window._hovered_surface_region)
                self.assertTrue(
                    np.all(window._surface.cell_data["selection_state"] == 0)
                )
        finally:
            window.close()

    def test_point_hover_highlights_and_clears_candidate_node(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_faces = boundary_faces(mesh)
        window._surface = surface_polydata(mesh, window._surface_faces)
        try:
            window._render_surface()
            with patch.object(window.plotter, "render"):
                window._set_hovered_point_node(3)
                self.assertEqual(3, window._hovered_point_node)
                self.assertIn("hovered-point-node", window.plotter.actors)

                window._set_hovered_point_node(-1)
                self.assertIsNone(window._hovered_point_node)
                self.assertNotIn("hovered-point-node", window.plotter.actors)

                window._set_hovered_point_node(3)
                window._active_pick_kind = "point"
                window._picking_enabled = True
                with patch.object(window.plotter, "disable_picking"):
                    window._cancel_picking()
                self.assertIsNone(window._hovered_point_node)
                self.assertNotIn("hovered-point-node", window.plotter.actors)
        finally:
            window.close()

    def test_surface_hover_observer_is_removed_when_picking_ends(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        window._mesh = mesh
        window._surface_region_selector = SurfaceRegionSelector(mesh)
        window._surface_faces = window._surface_region_selector.faces
        window._surface = surface_polydata(mesh, window._surface_faces)
        try:
            window._render_surface()
            with (
                patch.object(window.plotter, "enable_surface_point_picking"),
                patch.object(window.plotter, "disable_picking"),
                patch.object(window.plotter.iren, "add_observer", return_value=17),
                patch.object(window.plotter.iren, "remove_observer") as remove,
            ):
                window._toggle_picking("pressure")
                hover_picker = window._viewer._hover_picker
                self.assertEqual(17, hover_picker._observer_id)

                window._cancel_picking()

            remove.assert_called_once_with(17)
            self.assertIsNone(hover_picker._observer_id)
            self.assertIsNone(hover_picker._picker)
        finally:
            window.close()

    def test_sidebar_controls_fit_text_including_fixture_edit(self) -> None:
        window = MainWindow()
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        selector = SurfaceRegionSelector(mesh)
        window._mesh = mesh
        window._surface_region_selector = selector
        window._surface_faces = selector.faces
        window._surface = surface_polydata(mesh, selector.faces)
        window._select_surface_button.setEnabled(True)
        window._select_pressure_button.setEnabled(True)
        window._select_point_button.setEnabled(True)

        def assert_visible_sidebar_controls_fit(context: str) -> None:
            self.application.processEvents()
            for widget_type in (
                QtWidgets.QPushButton,
                QtWidgets.QComboBox,
                QtWidgets.QDoubleSpinBox,
                QtWidgets.QLineEdit,
                QtWidgets.QCheckBox,
            ):
                for widget in window.findChildren(widget_type):
                    if not widget.isVisibleTo(window):
                        continue
                    hint = widget.minimumSizeHint()
                    geom = widget.geometry()
                    if isinstance(widget, QtWidgets.QDoubleSpinBox):
                        line_edit = widget.lineEdit()
                        text_width = line_edit.fontMetrics().horizontalAdvance(
                            line_edit.text()
                        )
                        self.assertGreaterEqual(
                            line_edit.contentsRect().width(),
                            text_width,
                            f"{context}: {type(widget).__name__} text clipped horizontally",
                        )
                    else:
                        self.assertGreaterEqual(
                            geom.width(),
                            hint.width(),
                            f"{context}: {type(widget).__name__} clipped horizontally",
                        )
                    self.assertGreaterEqual(
                        geom.height(),
                        hint.height(),
                        f"{context}: {type(widget).__name__} clipped vertically",
                    )

        try:
            window.show()
            window._material.setCurrentText("custom")
            window._result_field.setEnabled(True)
            window._result_field.setCurrentIndex(1)

            window._active_pick_kind = "fixed"
            with patch("fea.gui.nearest_surface_cell_id", return_value=0):
                window._on_pick(np.array((0.2, 0.2, 0.0)))
            window._fixed_list.setCurrentRow(0)
            window._edit_selected_fixture()
            assert_visible_sidebar_controls_fit("editing fixture")

            with patch.object(window.plotter, "enable_surface_point_picking"):
                window._toggle_picking("fixed")
                assert_visible_sidebar_controls_fit("editing fixture while picking")
            with patch.object(window.plotter, "disable_picking"):
                window._cancel_picking()
            window._cancel_fixture_edit()

            window._active_pick_kind = "pressure"
            with patch("fea.gui.nearest_surface_cell_id", return_value=1):
                window._on_pick(np.array((0.2, 0.0, 0.2)))
            window._pressure_value.setValue(100.0)
            window._add_pressure()
            window._pressure_list.setCurrentRow(0)
            window._edit_selected_pressure()
            assert_visible_sidebar_controls_fit("editing pressure")

            window._selected_point_node = 3
            window._force_components["x"].setValue(10.0)
            window._add_point_force()
            window._point_force_list.setCurrentRow(0)
            window._edit_selected_point_force()
            assert_visible_sidebar_controls_fit("editing point force")

            window.resize(1080, 700)
            window._edit_selected_fixture()
            assert_visible_sidebar_controls_fit("minimum window size editing fixture")

            self.assertTrue(window._fixed_list.wordWrap())
            self.assertEqual(
                QtCore.Qt.TextElideMode.ElideNone,
                window._fixed_list.textElideMode(),
            )
            self.assertTrue(window._pressure_list.wordWrap())
            self.assertEqual(
                QtCore.Qt.TextElideMode.ElideNone,
                window._pressure_list.textElideMode(),
            )
            self.assertTrue(window._point_force_list.wordWrap())
            self.assertEqual(
                QtCore.Qt.TextElideMode.ElideNone,
                window._point_force_list.textElideMode(),
            )
        finally:
            window.close()

    def test_main_keeps_sigint_as_a_process_interrupt(self) -> None:
        original_handler = signal.getsignal(signal.SIGINT)
        try:
            with (
                patch("fea.gui.QtWidgets.QApplication") as application_type,
                patch("fea.gui.MainWindow") as window_type,
            ):
                application_type.return_value.exec.return_value = 0

                self.assertEqual(0, main([]))
                window_type.return_value.show.assert_called_once_with()
                self.assertIs(signal.getsignal(signal.SIGINT), signal.SIG_DFL)
        finally:
            signal.signal(signal.SIGINT, original_handler)

    def test_view_cube_aligns_planes_isometric_views_and_rotates_via_drag(self) -> None:
        window = MainWindow()
        try:
            window.show()
            self.application.processEvents()
            cube = window._view_cube
            self.assertIsNotNone(cube)
            self.assertEqual(26, len(cube.targets))
            self.assertIs(cube.axes_actor, window._axes_actor)
            self.assertTrue(window._axes_actor.GetVisibility())

            # Align to Top (+Y) plane.
            cube.align_to_target("face_top")
            camera = window.plotter.camera
            top_dir = np.asarray(camera.position) - np.asarray(camera.focal_point)
            top_dir /= np.linalg.norm(top_dir)
            self.assertTrue(np.allclose(top_dir, (0.0, 1.0, 0.0), atol=1e-5))
            self.assertIn("Top", window._status.text())

            # Home (Iso) aligns to canonical isometric corner (+1, +1, +1).
            window._home_view_button.click()
            iso_dir = np.asarray(camera.position) - np.asarray(camera.focal_point)
            iso_dir /= np.linalg.norm(iso_dir)
            expected_iso = np.array((1.0, 1.0, 1.0)) / np.sqrt(3.0)
            self.assertTrue(np.allclose(iso_dir, expected_iso, atol=1e-5))
            self.assertIn("Isometric", window._status.text())

            # Mouse click on cube upper bevel from Front aligns to Top-Front.
            interactor = window.plotter.interactor
            cx = int(0.875 * interactor.width())
            cy = int((1.0 - 0.855) * interactor.height())
            cube.align_to_target("face_front")
            window._status.setText("reset")
            edge_pt = QtCore.QPointF(cx, cy - int(0.054 * interactor.height()))
            self.application.sendEvent(
                interactor,
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseButtonPress,
                    edge_pt,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.KeyboardModifier.NoModifier,
                ),
            )
            self.application.sendEvent(
                interactor,
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseButtonRelease,
                    edge_pt,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.MouseButton.NoButton,
                    QtCore.Qt.KeyboardModifier.NoModifier,
                ),
            )
            self.assertEqual("View aligned: Top-Front.", window._status.text())

            # Dragging on cube orbits the model camera smoothly.
            center_pt = QtCore.QPointF(cx, cy)
            before_drag = np.asarray(camera.position, dtype=np.float64).copy()
            self.application.sendEvent(
                interactor,
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseButtonPress,
                    center_pt,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.KeyboardModifier.NoModifier,
                ),
            )
            self.application.sendEvent(
                interactor,
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseMove,
                    QtCore.QPointF(cx + 28, cy + 14),
                    QtCore.Qt.MouseButton.NoButton,
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.KeyboardModifier.NoModifier,
                ),
            )
            self.application.sendEvent(
                interactor,
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseButtonRelease,
                    QtCore.QPointF(cx + 28, cy + 14),
                    QtCore.Qt.MouseButton.LeftButton,
                    QtCore.Qt.MouseButton.NoButton,
                    QtCore.Qt.KeyboardModifier.NoModifier,
                ),
            )
            after_drag = np.asarray(camera.position, dtype=np.float64)
            self.assertFalse(np.allclose(before_drag, after_drag))
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
