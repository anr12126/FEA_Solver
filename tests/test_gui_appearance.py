import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PySide6 import QtGui, QtWidgets

from fea.gui import MainWindow, _TrimmedDoubleSpinBox
from fea.gui_viewer import surface_polydata
from fea.materials import get_material
from fea.meshing import Mesh
from fea.surface_selection import boundary_faces


class GuiAppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_orientation_axis_labels_contrast_in_both_themes(self) -> None:
        window = MainWindow()
        try:
            for axis in "XYZ":
                caption = getattr(window._axes_actor, f"Get{axis}AxisCaptionActor2D")()
                color = caption.GetCaptionTextProperty().GetColor()
                self.assertGreater(min(color), 0.8)

            window._clear_viewer()
            window._theme_toggle.click()
            for axis in "XYZ":
                caption = getattr(window._axes_actor, f"Get{axis}AxisCaptionActor2D")()
                color = caption.GetCaptionTextProperty().GetColor()
                self.assertLess(max(color), 0.4)
        finally:
            window.close()

    def test_deformed_scale_label_has_clean_theme_aware_styling(self) -> None:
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
        window._analysis_output = SimpleNamespace(
            mesh=mesh,
            result=SimpleNamespace(
                displacements=np.zeros((len(mesh.nodes), 3)),
            ),
        )
        try:
            with patch.object(window.plotter, "add_text") as add_text:
                window._render_deformed_mesh(scale=4.0)

            args, kwargs = add_text.call_args
            self.assertEqual("Deformed mesh  |  Scale 4x", args[0])
            self.assertEqual("upper_left", kwargs["position"])
            self.assertEqual(13, kwargs["font_size"])
            self.assertEqual("#e6edf7", kwargs["color"])
            self.assertEqual("arial", kwargs["font"])
            self.assertTrue(kwargs["shadow"])

            with patch.object(window.plotter, "add_text") as add_text:
                window._theme_toggle.click()

            self.assertEqual("#25334a", add_text.call_args.kwargs["color"])
        finally:
            window.close()

    def test_dark_mode_toggle_updates_workspace_and_viewport(self) -> None:
        window = MainWindow()
        try:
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
            window._render_surface()
            dark_background = window.plotter.background_color

            self.assertTrue(window._dark_mode)
            self.assertTrue(window._theme_toggle.isChecked())
            self.assertEqual("Light mode", window._theme_toggle.text())
            self.assertIn("#151b26", window.styleSheet())
            self.assertIn("boundary-surface", window.plotter.actors)

            window._theme_toggle.click()
            self.assertFalse(window._dark_mode)
            self.assertEqual("Dark mode", window._theme_toggle.text())
            light_background = window.plotter.background_color
            self.assertNotEqual(dark_background, light_background)
            self.assertIn("boundary-surface", window.plotter.actors)

            window._theme_toggle.click()
            self.assertTrue(window._dark_mode)
            self.assertEqual(dark_background, window.plotter.background_color)
        finally:
            window.close()

    def test_dark_mode_dropdown_options_have_contrasting_colors(self) -> None:
        window = MainWindow()
        try:
            self.assertTrue(window._dark_mode)

            palette = window._unit.view().palette()
            popup_background = palette.color(QtGui.QPalette.ColorRole.Base)
            popup_text = palette.color(QtGui.QPalette.ColorRole.Text)
            self.assertLess(popup_background.lightness(), 80)
            self.assertGreater(popup_text.lightness(), 180)
        finally:
            window.close()

    def test_preset_materials_update_editable_custom_properties(self) -> None:
        window = MainWindow()
        try:
            aluminum = get_material("aluminum")
            steel = get_material("steel")
            self.assertTrue(window._custom_material_form.isEnabled())
            self.assertAlmostEqual(
                aluminum.youngs_modulus / 1e9,
                window._youngs_modulus.value(),
            )
            self.assertEqual(aluminum.poisson_ratio, window._poisson_ratio.value())

            window._material.setCurrentText("steel")
            self.assertAlmostEqual(
                steel.youngs_modulus / 1e9,
                window._youngs_modulus.value(),
            )
            self.assertEqual(steel.poisson_ratio, window._poisson_ratio.value())

            window._modulus_unit.setCurrentText("MPa")
            self.assertAlmostEqual(
                steel.youngs_modulus / 1e6,
                window._youngs_modulus.value(),
            )
            self.assertEqual("steel", window._material.currentText())
        finally:
            window.close()

    def test_changing_custom_modulus_unit_preserves_physical_value(self) -> None:
        window = MainWindow()
        try:
            window._material.setCurrentText("custom")
            window._youngs_modulus.setValue(125.0)

            window._modulus_unit.setCurrentText("MPa")
            self.assertAlmostEqual(125_000.0, window._youngs_modulus.value())
            self.assertEqual("custom", window._material.currentText())

            window._modulus_unit.setCurrentText("GPa")
            self.assertAlmostEqual(125.0, window._youngs_modulus.value())
        finally:
            window.close()

    def test_editing_preset_properties_switches_material_to_custom(self) -> None:
        window = MainWindow()
        try:
            window._material.setCurrentText("steel")
            window._youngs_modulus.setValue(210.0)
            self.assertEqual("custom", window._material.currentText())

            window._material.setCurrentText("aluminum")
            window._poisson_ratio.setValue(0.28)
            self.assertEqual("custom", window._material.currentText())
            self.assertAlmostEqual(69.0, window._youngs_modulus.value())
        finally:
            window.close()

    def test_numeric_entries_trim_only_insignificant_trailing_zeros(self) -> None:
        spin_box = _TrimmedDoubleSpinBox()
        spin_box.setDecimals(6)

        self.assertEqual("100", spin_box.textFromValue(100.0))
        self.assertEqual("0.125", spin_box.textFromValue(0.125))
        self.assertEqual("0", spin_box.textFromValue(0.0))


if __name__ == "__main__":
    unittest.main()
