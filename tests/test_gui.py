import unittest

import numpy as np

from fea.gui import surface_polydata
from fea.meshing import Mesh
from fea.surface_selection import boundary_faces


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


if __name__ == "__main__":
    unittest.main()
