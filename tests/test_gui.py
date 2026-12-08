import unittest

import numpy as np

from fea.gui import (
    deformed_mesh_grid,
    nearest_mesh_node_id,
    nearest_surface_cell_id,
    surface_polydata,
)
from fea.meshing import Mesh
from fea.surface_selection import boundary_faces, select_coplanar_region


class GuiSurfaceTests(unittest.TestCase):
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

        self.assertIn(base_cell_id, base_region.cell_ids)
        self.assertEqual(3, nearest_mesh_node_id(mesh, np.array((0.0, 0.0, 1.0))))
        with self.assertRaisesRegex(ValueError, "does not match"):
            nearest_mesh_node_id(mesh, np.array((0.2, 0.2, 0.2)))


if __name__ == "__main__":
    unittest.main()
