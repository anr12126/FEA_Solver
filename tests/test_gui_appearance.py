import gc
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

    @classmethod
    def tearDownClass(cls) -> None:
        cls.application.processEvents()
        gc.collect()

    def test_orientation_axis_labels_contrast_in_both_themes(self) -> None:
        window = MainWindow()
        try:
            for axis in "XYZ":
                caption = getattr(window._axes_actor, f"Get{axis}AxisCaptionActor2D")()
                color = caption.GetCaptionTextProperty().GetColor()
                self.assertGreater(min(color), 0.8)

            window._clear_viewer()
            window._theme_selector.setCurrentText("Light mode")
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
            self.assertFalse(kwargs["shadow"])

            with patch.object(window.plotter, "add_text") as add_text:
                window._theme_selector.setCurrentText("Light mode")

            self.assertEqual("#25334a", add_text.call_args.kwargs["color"])
        finally:
            window.close()

    def test_scalar_bar_text_contrasts_in_both_themes(self) -> None:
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
            nodal_von_mises=np.array([1e6, 2e6, 3e6, 4e6]),
        )
        try:
            window._render_deformed_mesh()
            scalar_bar = window.plotter.scalar_bar
            self.assertGreater(min(scalar_bar.GetTitleTextProperty().GetColor()), 0.8)
            self.assertGreater(min(scalar_bar.GetLabelTextProperty().GetColor()), 0.8)

            window._theme_selector.setCurrentText("Light mode")
            scalar_bar = window.plotter.scalar_bar
            self.assertLess(max(scalar_bar.GetTitleTextProperty().GetColor()), 0.4)
            self.assertLess(max(scalar_bar.GetLabelTextProperty().GetColor()), 0.4)
        finally:
            window.close()

    def test_theme_selector_defaults_to_dark_and_supports_light_and_color_variants(self) -> None:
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
            self.assertEqual("Dark mode", window._theme_selector.currentText())
            options = [
                window._theme_selector.itemText(i)
                for i in range(window._theme_selector.count())
            ]
            self.assertIn("Dark mode", options)
            self.assertIn("Light mode", options)
            self.assertFalse(any(name.startswith("Pastel ") for name in options))
            light_variants = ("Light mode", "Sage", "Lavender", "Sky")
            dark_variants = ("Midnight Plum", "Forest Moss", "Deep Ocean")
            for name in (*light_variants, *dark_variants):
                self.assertIn(name, options)
            self.assertIn("#151b26", window.styleSheet())
            self.assertIn("boundary-surface", window.plotter.actors)

            seen_backgrounds = {dark_background}
            for option in light_variants:
                window._theme_selector.setCurrentText(option)
                self.assertFalse(window._dark_mode)
                self.assertIn("boundary-surface", window.plotter.actors)
                self.assertNotEqual(dark_background, window.plotter.background_color)
                seen_backgrounds.add(window.plotter.background_color)

            for option in dark_variants:
                window._theme_selector.setCurrentText(option)
                self.assertTrue(window._dark_mode)
                self.assertIn("boundary-surface", window.plotter.actors)
                self.assertNotEqual(dark_background, window.plotter.background_color)
                seen_backgrounds.add(window.plotter.background_color)

            self.assertEqual(
                1 + len(light_variants) + len(dark_variants),
                len(seen_backgrounds),
            )

            window._theme_selector.setCurrentText("Dark mode")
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

    def test_dropdowns_update_palettes_and_render_visible_arrow_in_all_themes(self) -> None:
        window = MainWindow()
        try:
            for index in range(window._theme_selector.count()):
                window._theme_selector.setCurrentIndex(index)
                self.application.processEvents()
                dark_expected = window._dark_mode

                unit_palette = window._unit.view().palette()
                background = unit_palette.color(QtGui.QPalette.ColorRole.Base)
                text = unit_palette.color(QtGui.QPalette.ColorRole.Text)
                highlight = unit_palette.color(QtGui.QPalette.ColorRole.Highlight)
                highlighted_text = unit_palette.color(
                    QtGui.QPalette.ColorRole.HighlightedText
                )
                disabled_text = window._result_field.palette().color(
                    QtGui.QPalette.ColorGroup.Disabled,
                    QtGui.QPalette.ColorRole.Text,
                )
                if dark_expected:
                    self.assertLess(background.lightness(), 60)
                    self.assertGreater(text.lightness(), 180)
                    self.assertLess(highlight.lightness(), 100)
                    self.assertGreater(highlighted_text.lightness(), 180)
                    self.assertLess(disabled_text.lightness(), text.lightness())
                else:
                    self.assertGreater(background.lightness(), 220)
                    self.assertLess(text.lightness(), 80)
                    self.assertGreater(highlight.lightness(), 195)
                    self.assertLess(highlighted_text.lightness(), 145)
                    self.assertGreater(disabled_text.lightness(), text.lightness())

                table_palette = window._probe_table.viewport().palette()
                self.assertEqual(
                    background.name(),
                    table_palette.color(QtGui.QPalette.ColorRole.Base).name(),
                )
                self.assertEqual(
                    text.name(),
                    table_palette.color(QtGui.QPalette.ColorRole.Text).name(),
                )

                dropdown_image = window._unit.grab().toImage()
                arrow_region_colors = {
                    dropdown_image.pixelColor(x, y).name()
                    for x in range(
                        max(0, dropdown_image.width() - 24),
                        dropdown_image.width() - 4,
                    )
                    for y in range(4, max(5, dropdown_image.height() - 4))
                }
                self.assertGreater(len(arrow_region_colors), 1)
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
