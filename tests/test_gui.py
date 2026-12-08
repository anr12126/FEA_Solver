import os
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PySide6 import QtCore, QtWidgets

from fea.gui import MainWindow, main
from fea.gui_viewer import _pressure_arrow, surface_polydata
from fea.meshing import Mesh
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

    def test_simple_beam_is_preselected_without_starting_meshing(self) -> None:
        window = MainWindow()
        try:
            expected_path = Path(__file__).resolve().parents[1] / "Simple_Beam.STL"
            self.assertEqual(str(expected_path), window._stl_path.text())
            self.assertIsNone(window._mesh)
            self.assertIn("Generate a preview mesh", window._status.text())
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

    def test_pressure_point_and_applied_loads_have_separate_sections(self) -> None:
        window = MainWindow()
        try:
            for section_name in (
                "pressureLoadSection",
                "pointLoadSection",
                "appliedLoadsSection",
            ):
                self.assertIsNotNone(
                    window.findChild(QtWidgets.QGroupBox, section_name)
                )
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
        window._load_entries = [
            SimpleNamespace(
                pressure=None,
                point_force=SimpleNamespace(
                    node_id=3,
                    components=(1.0, 0.0, 0.0),
                    unit="N",
                ),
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

            self.assertTrue(window._save_results_button.isEnabled())
            self.assertIn("Results saved", window._status.text())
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

            self.assertEqual([], window._load_entries)
            self.assertIn("point-load-preview-arrow", window.plotter.actors)
            self.assertGreater(
                window.plotter.actors["point-load-preview-arrow"].GetBounds()[4],
                1.0,
            )
            self.assertIn("Previewing", window._point_force_preview_status.text())

            window._add_point_force()

            self.assertEqual(1, len(window._load_entries))
            self.assertNotIn("point-load-preview-arrow", window.plotter.actors)
            self.assertIn("point-load-arrow-0", window.plotter.actors)
            self.assertGreater(
                window.plotter.actors["point-load-arrow-0"].GetBounds()[4],
                1.0,
            )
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
            self.assertEqual([], window._load_entries)
            self.assertNotIn("pressure-arrow-0-0", window.plotter.actors)
            window._add_pressure()

            self.assertEqual(1, len(window._load_entries))
            self.assertNotIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertIn("pressure-arrow-0-0", window.plotter.actors)
            self.assertLess(
                window.plotter.actors["pressure-arrow-0-0"].GetBounds()[5],
                0.0,
            )

            window._pressure_value.setValue(-2.0)
            self.assertIn("pressure-preview-arrow-0", window.plotter.actors)
            self.assertEqual(1, len(window._load_entries))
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

    def test_hover_highlights_and_clears_entire_coplanar_support_patch(self) -> None:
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
                window._set_hovered_fixed_cell(bottom_cell_id)
                self.assertEqual(region, window._hovered_fixed_region)
                self.assertTrue(
                    np.all(
                        window._surface.cell_data["selection_state"][
                            np.asarray(region.cell_ids)
                        ]
                        == 4
                    )
                )

                window._set_hovered_fixed_cell(-1)
                self.assertIsNone(window._hovered_fixed_region)
                self.assertTrue(
                    np.all(window._surface.cell_data["selection_state"] == 0)
                )
        finally:
            window.close()

    def test_fixed_surface_hover_observer_is_removed_when_picking_ends(self) -> None:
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
                window._toggle_picking("fixed")
                hover_picker = window._viewer._hover_picker
                self.assertEqual(17, hover_picker._observer_id)

                window._cancel_picking()

            remove.assert_called_once_with(17)
            self.assertIsNone(hover_picker._observer_id)
            self.assertIsNone(hover_picker._picker)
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


if __name__ == "__main__":
    unittest.main()
