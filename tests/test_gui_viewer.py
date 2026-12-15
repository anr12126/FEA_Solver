import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pyvista as pv

from fea.gui_viewer import (
    SurfaceHoverPicker,
    SurfaceViewer,
    SurfaceViewerState,
    _fixture_symbol,
    _point_force_arrow,
    _surface_node_normal,
    _surface_point_force_arrow,
    deformed_mesh_grid,
    load_stl_polydata,
    nearest_mesh_node_id,
    nearest_surface_cell_id,
    surface_polydata,
)
from fea.meshing import Mesh
from fea.surface_selection import boundary_faces, select_coplanar_region


class GuiViewerTests(unittest.TestCase):
    def test_surface_polydata_preserves_mesh_nodes_and_triangles(self) -> None:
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
        surface = surface_polydata(mesh, faces)

        self.assertEqual(4, surface.n_points)
        self.assertEqual(len(faces), surface.n_cells)
        self.assertTrue(
            np.array_equal(
                surface.faces.reshape((-1, 4))[:, 1:],
                np.asarray(faces),
            )
        )

    def test_surface_polydata_rejects_invalid_connectivity(self) -> None:
        mesh = Mesh(
            nodes=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            tetrahedra=(),
        )
        with self.assertRaisesRegex(ValueError, "out-of-range"):
            surface_polydata(mesh, ((0, 1, 3),))

    def test_deformed_mesh_grid_applies_display_scale(self) -> None:
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        displacements = np.array(
            (
                (0.0, 0.0, 0.0),
                (0.01, 0.0, 0.0),
                (0.0, 0.0, 0.0),
                (0.0, 0.0, 0.0),
            )
        )

        grid = deformed_mesh_grid(mesh, displacements, 2.0)

        self.assertTrue(np.allclose(grid.points[1], (1.02, 0.0, 0.0)))
        self.assertEqual(0.01, grid.point_data["displacement_magnitude_m"][1])

    def test_update_deformed_mesh_changes_geometry_and_displacement_field(self) -> None:
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        grid = deformed_mesh_grid(mesh, np.zeros((4, 3)), 1.0)
        plotter = Mock()
        viewer = SurfaceViewer(plotter)
        displacements = np.zeros((4, 3))
        displacements[1, 0] = 0.25

        viewer.update_deformed_mesh(grid, mesh, displacements, 2.0)

        self.assertTrue(np.allclose(grid.points[1], (1.5, 0.0, 0.0)))
        self.assertEqual(0.25, grid.point_data["displacement_magnitude_m"][1])
        plotter.render.assert_called_once_with()

    def test_deformed_mesh_grid_stores_von_mises_stress_when_provided(self) -> None:
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        displacements = np.zeros((4, 3))
        stresses = np.array([10_000_000.0, 20_000_000.0, 30_000_000.0, 40_000_000.0])

        grid = deformed_mesh_grid(
            mesh,
            displacements,
            1.0,
            nodal_von_mises=stresses,
            nodal_shear_force=np.array([1.0, 2.0, 3.0, 4.0]),
            nodal_bending_moment=np.array([5.0, 6.0, 7.0, 8.0]),
        )

        self.assertTrue(np.allclose(grid.point_data["von_mises_stress_mpa"], [10.0, 20.0, 30.0, 40.0]))
        self.assertTrue(np.allclose(grid.point_data["shear_force_n"], [1.0, 2.0, 3.0, 4.0]))
        self.assertTrue(np.allclose(grid.point_data["bending_moment_nm"], [5.0, 6.0, 7.0, 8.0]))
        with self.assertRaisesRegex(ValueError, "nodal_von_mises"):
            deformed_mesh_grid(mesh, displacements, 1.0, nodal_von_mises=np.array([1.0]))

    def test_load_stl_polydata_reads_real_stl_and_rejects_missing_file(self) -> None:
        stl_path = Path(__file__).resolve().parents[1] / "Simple_Beam.STL"
        surface = load_stl_polydata(stl_path)

        self.assertGreater(surface.n_points, 0)
        self.assertGreater(surface.n_cells, 0)
        with self.assertRaisesRegex(ValueError, "STL file not found"):
            load_stl_polydata("does-not-exist.stl")

    def test_render_deformed_mesh_switches_between_displacement_and_stress(self) -> None:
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
        state = SurfaceViewerState(
            mesh=mesh,
            surface=surface_polydata(mesh, faces),
            surface_faces=faces,
            fixed_region=None,
            selected_pressure_region=None,
            hovered_surface_region=None,
            hovered_point_node=None,
            point_forces=(),
            pressures=(),
            point_force_preview=None,
            pressure_preview=None,
            dark_mode=True,
        )
        plotter = Mock()
        plotter.actors = {}
        viewer = SurfaceViewer(plotter)
        displacements = np.zeros((4, 3))
        stresses = np.array([1.0, 2.0, 3.0, 4.0])

        viewer.render_deformed_mesh(
            mesh,
            displacements,
            1.0,
            state,
            nodal_von_mises=stresses,
            display_field="stress",
        )

        kwargs = plotter.add_mesh.call_args.kwargs
        self.assertEqual("von_mises_stress_mpa", kwargs["scalars"])
        self.assertEqual("Von Mises stress (MPa)", kwargs["scalar_bar_args"]["title"])
        self.assertEqual("#e6edf7", kwargs["scalar_bar_args"]["color"])

        viewer.render_deformed_mesh(
            mesh,
            displacements,
            1.0,
            state,
            nodal_von_mises=stresses,
            display_field="displacement",
        )
        kwargs = plotter.add_mesh.call_args.kwargs
        self.assertEqual("displacement_magnitude_m", kwargs["scalars"])
        self.assertEqual("Displacement (m)", kwargs["scalar_bar_args"]["title"])
        self.assertEqual("#e6edf7", kwargs["scalar_bar_args"]["color"])

        viewer.render_deformed_mesh(
            mesh,
            displacements,
            1.0,
            state,
            nodal_shear_force=np.array([1.0, 2.0, 3.0, 4.0]),
            display_field="shear_force",
        )
        kwargs = plotter.add_mesh.call_args.kwargs
        self.assertEqual("shear_force_n", kwargs["scalars"])
        self.assertEqual("Shear force (N)", kwargs["scalar_bar_args"]["title"])

        viewer.render_deformed_mesh(
            mesh,
            displacements,
            1.0,
            state,
            nodal_bending_moment=np.array([5.0, 6.0, 7.0, 8.0]),
            display_field="bending_moment",
        )
        kwargs = plotter.add_mesh.call_args.kwargs
        self.assertEqual("bending_moment_nm", kwargs["scalars"])
        self.assertEqual("Bending moment (N*m)", kwargs["scalar_bar_args"]["title"])

        plotter.reset_mock()
        mm_mesh = Mesh(
            nodes=tuple((x * 1000.0, y * 1000.0, z * 1000.0) for x, y, z in mesh.nodes),
            tetrahedra=mesh.tetrahedra,
        )
        mm_state = SurfaceViewerState(
            mesh=mm_mesh,
            surface=surface_polydata(mm_mesh, faces),
            surface_faces=faces,
            fixed_region=None,
            selected_pressure_region=None,
            hovered_surface_region=None,
            hovered_point_node=None,
            point_forces=(),
            pressures=(),
            point_force_preview=None,
            pressure_preview=None,
            dark_mode=True,
        )
        undeformed_grid = viewer.render_deformed_mesh(
            mesh,
            np.ones((4, 3)) * 0.25,
            5.0,
            mm_state,
            display_field="none",
        )
        kwargs = plotter.add_mesh.call_args.kwargs
        self.assertEqual("boundary-surface", kwargs["name"])
        self.assertFalse(kwargs["show_scalar_bar"])
        rendered_surface = plotter.add_mesh.call_args.args[0]
        self.assertTrue(np.allclose(rendered_surface.points, np.asarray(mesh.nodes)))
        self.assertTrue(np.allclose(undeformed_grid.points, np.asarray(mesh.nodes)))

    def test_fixture_symbol_sits_outside_fixed_surface_and_renders_anchors(self) -> None:
        symbol = _fixture_symbol(
            np.zeros(3),
            np.array((-1.0, 0.0, 0.0)),
            0.5,
            0.05,
        )
        self.assertLess(symbol.bounds[1], 0.0)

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
        fixed_region = select_coplanar_region(mesh, 0)
        state = SurfaceViewerState(
            mesh=mesh,
            surface=surface_polydata(mesh, faces),
            surface_faces=faces,
            fixed_region=fixed_region,
            selected_pressure_region=None,
            hovered_surface_region=None,
            hovered_point_node=None,
            point_forces=(),
            pressures=(),
            point_force_preview=None,
            pressure_preview=None,
            dark_mode=True,
        )
        plotter = Mock()
        plotter.actors = {}
        viewer = SurfaceViewer(plotter)

        viewer.render_surface(state)

        added_names = [call.kwargs.get("name") for call in plotter.add_mesh.call_args_list]
        self.assertIn("fixture-symbol-0", added_names)

    def test_renders_multiple_fixed_regions_with_distinct_fixture_symbols(self) -> None:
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
        region_a = select_coplanar_region(mesh, 0)
        region_b = select_coplanar_region(mesh, 1)
        state = SurfaceViewerState(
            mesh=mesh,
            surface=surface_polydata(mesh, faces),
            surface_faces=faces,
            fixed_region=region_a,
            selected_pressure_region=None,
            hovered_surface_region=None,
            hovered_point_node=None,
            point_forces=(),
            pressures=(),
            point_force_preview=None,
            pressure_preview=None,
            dark_mode=True,
            fixed_regions=(region_a, region_b),
        )
        plotter = Mock()
        plotter.actors = {}
        viewer = SurfaceViewer(plotter)

        viewer.render_surface(state)

        added_names = [call.kwargs.get("name") for call in plotter.add_mesh.call_args_list]
        self.assertIn("fixture-symbol-0", added_names)
        self.assertIn("fixture-1-symbol-0", added_names)
        self.assertEqual(1, state.surface.cell_data["selection_state"][region_a.cell_ids[0]])
        self.assertEqual(1, state.surface.cell_data["selection_state"][region_b.cell_ids[0]])

    def test_point_force_arrow_starts_at_node_and_follows_force_vector(self) -> None:
        arrow = _point_force_arrow(
            np.array((1.0, 2.0, 3.0)),
            np.array((0.0, -1.0, 0.0)),
            2.0,
        )

        self.assertAlmostEqual(0.0, arrow.bounds[2], places=6)
        self.assertAlmostEqual(2.0, arrow.bounds[3], places=6)

    def test_inward_point_force_arrow_stays_outside_surface(self) -> None:
        arrow = _surface_point_force_arrow(
            np.zeros(3),
            np.array((0.0, 0.0, 1.0)),
            np.array((0.0, 0.0, -1.0)),
            1.0,
            0.01,
        )

        self.assertLess(arrow.bounds[5], 0.0)

    def test_picked_coordinates_map_to_boundary_triangle_and_mesh_node(self) -> None:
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
        surface = surface_polydata(mesh, faces)

        base_cell_id = nearest_surface_cell_id(surface, np.array((0.2, 0.2, 0.0)))
        base_seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        base_region = select_coplanar_region(mesh, base_seed)
        node_normal = _surface_node_normal(0, np.asarray(mesh.nodes), faces)

        self.assertIn(base_cell_id, base_region.cell_ids)
        self.assertTrue(np.all(node_normal < 0.0))
        self.assertEqual(3, nearest_mesh_node_id(mesh, np.array((0.0, 0.0, 1.0))))
        with self.assertRaisesRegex(ValueError, "does not match"):
            nearest_mesh_node_id(mesh, np.array((0.2, 0.2, 0.2)))

    def test_point_hover_picker_reports_the_picked_boundary_node(self) -> None:
        plotter = Mock()
        plotter.actors = {"boundary-surface": object()}
        plotter.iren.add_observer.return_value = 17
        cell_picker = Mock()
        cell_picker.GetCellId.return_value = 1
        cell_picker.GetPointId.return_value = 3
        on_hover = Mock()
        interactor = Mock()
        interactor.GetEventPosition.return_value = (20, 40)
        hover_picker = SurfaceHoverPicker(plotter)

        with patch("fea.gui_viewer.vtkCellPicker", return_value=cell_picker):
            hover_picker.start_point_hover(on_hover)
            hover_picker._on_mouse_move(interactor, "MouseMoveEvent")

        cell_picker.SetTolerance.assert_called_once_with(0.005)
        cell_picker.Pick.assert_called_once_with(20, 40, 0.0, plotter.renderer)
        on_hover.assert_called_once_with(3)

        cell_picker.GetCellId.return_value = -1
        hover_picker._on_mouse_move(interactor, "MouseMoveEvent")
        self.assertEqual(-1, on_hover.call_args.args[0])

        plotter.iren.remove_observer.assert_not_called()
        hover_picker.stop()
        plotter.iren.remove_observer.assert_called_once_with(17)

    def test_point_hover_picker_ignores_occluded_nodes_behind_front_surface(self) -> None:
        # Thin tet with front triangle (0, 1, 2) at z=1.0 and occluded back apex 3 at z=0.99.
        nodes = (
            (0.0, 0.0, 1.0),
            (2.0, 0.0, 1.0),
            (0.0, 2.0, 1.0),
            (0.6, 0.6, 0.99),
        )
        mesh = Mesh(nodes=nodes, tetrahedra=((0, 1, 2, 3),))
        faces = boundary_faces(mesh)
        plotter = pv.Plotter(off_screen=True, window_size=(400, 400))
        try:
            actor = plotter.add_mesh(surface_polydata(mesh, faces), name="boundary-surface")
            self.assertIsNotNone(actor)
            plotter.camera_position = [(0.6, 0.6, 5.0), (0.6, 0.6, 0.0), (0, 1, 0)]
            plotter.render()
            hovered: list[int] = []
            hover_picker = SurfaceHoverPicker(plotter)
            hover_picker.start_point_hover(hovered.append)
            self.assertIsNotNone(hover_picker._picker)
            hover_picker._picker.Pick(200, 200, 0.0, plotter.renderer)
            picked = (
                hover_picker._picker.GetPointId()
                if hover_picker._picker.GetCellId() >= 0
                else -1
            )
            self.assertIn(picked, (0, 1, 2))
            self.assertNotEqual(3, picked)
            hover_picker.stop()
        finally:
            plotter.close()

    def test_hovered_point_marker_is_added_and_removed(self) -> None:
        plotter = Mock()
        plotter.actors = {}
        viewer = SurfaceViewer(plotter)
        node_positions = np.array(((0.0, 0.0, 0.0), (1.0, 2.0, 3.0)))

        viewer.update_hovered_point_node(node_positions, 1, dark_mode=True)

        self.assertEqual(1, plotter.add_points.call_count)
        marker_points, marker_options = plotter.add_points.call_args
        self.assertTrue(np.array_equal(marker_points[0], node_positions[1:2]))
        self.assertEqual(
            {
                "color": "#67e8f9",
                "point_size": 20,
                "render_points_as_spheres": True,
                "pickable": False,
                "name": "hovered-point-node",
            },
            marker_options,
        )

        plotter.actors = {"hovered-point-node": object()}
        viewer.update_hovered_point_node(node_positions, None, dark_mode=True)

        plotter.remove_actor.assert_called_once_with(
            "hovered-point-node",
            render=False,
        )

    def test_fixture_symbols_use_compact_scale(self) -> None:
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
        fixed_region = select_coplanar_region(mesh, 0)
        state = SurfaceViewerState(
            mesh=mesh,
            surface=surface_polydata(mesh, faces),
            surface_faces=faces,
            fixed_region=fixed_region,
            selected_pressure_region=None,
            hovered_surface_region=None,
            hovered_point_node=None,
            point_forces=(),
            pressures=(),
            point_force_preview=None,
            pressure_preview=None,
            dark_mode=True,
        )
        plotter = Mock()
        plotter.actors = {}
        viewer = SurfaceViewer(plotter)

        viewer.render_surface(state)

        fixture_calls = [
            call for call in plotter.add_mesh.call_args_list
            if call.kwargs.get("name") == "fixture-symbol-0"
        ]
        self.assertEqual(1, len(fixture_calls))
        symbol_mesh = fixture_calls[0].args[0]
        model_size = float(np.linalg.norm(np.ptp(np.asarray(mesh.nodes), axis=0)))
        symbol_span = float(np.linalg.norm(np.diff(np.asarray(symbol_mesh.bounds).reshape(3, 2), axis=1)))
        self.assertLess(symbol_span, model_size * 0.05)


if __name__ == "__main__":
    unittest.main()
