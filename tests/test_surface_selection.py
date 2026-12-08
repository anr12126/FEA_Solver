import unittest
from unittest.mock import patch

from fea.meshing import Mesh
from fea.surface_selection import (
    SurfaceRegionSelector,
    boundary_faces,
    select_coplanar_region,
    surface_pressure_loads,
)
from fea.units import pressure_to_pascals


class SurfaceSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (1.0, 1.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.5, 0.5, 1.0),
            ),
            tetrahedra=((0, 1, 2, 4), (0, 2, 3, 4)),
        )

    def test_extracts_only_outward_boundary_faces(self) -> None:
        faces = boundary_faces(self.mesh)
        center = tuple(
            sum(node[axis] for node in self.mesh.nodes) / len(self.mesh.nodes)
            for axis in range(3)
        )

        self.assertEqual(6, len(faces))
        for face in faces:
            a, b, c = (self.mesh.nodes[node_id] for node_id in face)
            normal = (
                (b[1] - a[1]) * (c[2] - a[2])
                - (b[2] - a[2]) * (c[1] - a[1]),
                (b[2] - a[2]) * (c[0] - a[0])
                - (b[0] - a[0]) * (c[2] - a[2]),
                (b[0] - a[0]) * (c[1] - a[1])
                - (b[1] - a[1]) * (c[0] - a[0]),
            )
            midpoint = tuple(
                sum(self.mesh.nodes[node][axis] for node in face) / 3
                for axis in range(3)
            )
            toward_outside = tuple(
                midpoint[axis] - center[axis] for axis in range(3)
            )
            self.assertGreater(sum(a * b for a, b in zip(normal, toward_outside)), 0.0)

    def test_groups_connected_coplanar_triangles_and_computes_area(self) -> None:
        faces = boundary_faces(self.mesh)
        seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(self.mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )

        region = select_coplanar_region(self.mesh, seed)

        self.assertEqual(2, len(region.cell_ids))
        self.assertEqual((0, 1, 2, 3), region.node_ids)
        self.assertAlmostEqual(1.0, region.area)
        self.assertAlmostEqual(-1.0, region.normal[2])

    def test_surface_region_selector_reuses_boundary_adjacency(self) -> None:
        seed = next(
            cell_id
            for cell_id, face in enumerate(boundary_faces(self.mesh))
            if all(self.mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        with patch(
            "fea.surface_selection.boundary_faces",
            wraps=boundary_faces,
        ) as extract_faces:
            selector = SurfaceRegionSelector(self.mesh)
            first_region = selector.select_coplanar_region(seed)
            second_region = selector.select_coplanar_region(seed)

        self.assertEqual(first_region, second_region)
        extract_faces.assert_called_once_with(self.mesh)

    def test_does_not_group_disconnected_coplanar_surfaces(self) -> None:
        shifted_nodes = tuple(
            (x + 3.0, y, z) for x, y, z in self.mesh.nodes
        )
        disconnected_mesh = Mesh(
            nodes=self.mesh.nodes + shifted_nodes,
            tetrahedra=self.mesh.tetrahedra
            + tuple(
                tuple(node_id + len(self.mesh.nodes) for node_id in tetrahedron)
                for tetrahedron in self.mesh.tetrahedra
            ),
        )
        faces = boundary_faces(disconnected_mesh)
        seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(disconnected_mesh.nodes[node_id][2] == 0.0 for node_id in face)
            and all(disconnected_mesh.nodes[node_id][0] < 2.0 for node_id in face)
        )

        region = select_coplanar_region(disconnected_mesh, seed)

        self.assertEqual(2, len(region.cell_ids))
        self.assertTrue(all(node_id < len(self.mesh.nodes) for node_id in region.node_ids))

    def test_surface_pressure_becomes_area_weighted_nodal_loads(self) -> None:
        faces = boundary_faces(self.mesh)
        seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(self.mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        region = select_coplanar_region(self.mesh, seed)

        loads = surface_pressure_loads(
            self.mesh,
            region,
            pressure_to_pascals(1.0, "MPa"),
        )

        self.assertEqual(2, len(loads))
        total_z_force = sum(load.components[2] for load in loads)
        self.assertAlmostEqual(-1_000_000.0, total_z_force)
        self.assertTrue(all(load.components[0] == 0.0 for load in loads))
        self.assertTrue(all(load.components[1] == 0.0 for load in loads))

    def test_rejects_invalid_seed_and_mesh_references(self) -> None:
        with self.assertRaisesRegex(ValueError, "outside"):
            select_coplanar_region(self.mesh, 99)

        with self.assertRaisesRegex(ValueError, "tolerances"):
            select_coplanar_region(self.mesh, 0, normal_tolerance=1.0)

        invalid = Mesh(
            nodes=self.mesh.nodes,
            tetrahedra=((0, 1, 2, 10),),
        )
        with self.assertRaisesRegex(ValueError, "out-of-range"):
            boundary_faces(invalid)

    @staticmethod
    def _curved_beam_mesh(top_heights: tuple[float, ...]) -> Mesh:
        nodes: list[tuple[float, float, float]] = []
        grid: dict[tuple[int, int, int], int] = {}
        for ix, top_y in enumerate(top_heights):
            for iy, y in enumerate((0.0, top_y)):
                for iz, z in enumerate((0.0, 1.0)):
                    grid[(ix, iy, iz)] = len(nodes)
                    nodes.append((float(ix), float(y), float(z)))

        tetrahedra: list[tuple[int, int, int, int]] = []
        for ix in range(len(top_heights) - 1):
            b00 = grid[(ix, 0, 0)]
            b10 = grid[(ix + 1, 0, 0)]
            b11 = grid[(ix + 1, 0, 1)]
            b01 = grid[(ix, 0, 1)]
            t00 = grid[(ix, 1, 0)]
            t10 = grid[(ix + 1, 1, 0)]
            t11 = grid[(ix + 1, 1, 1)]
            t01 = grid[(ix, 1, 1)]
            tetrahedra.extend(
                (
                    (b00, b10, t10, t11),
                    (b00, b10, b11, t11),
                    (b00, t00, t10, t11),
                    (b00, t00, t01, t11),
                    (b00, b01, b11, t11),
                    (b00, b01, t01, t11),
                )
            )
        return Mesh(nodes=tuple(nodes), tetrahedra=tuple(tetrahedra))

    def test_groups_gently_curved_surface_and_applies_local_normals(self) -> None:
        mesh = self._curved_beam_mesh((1.0, 1.15, 1.15, 1.0))
        faces = boundary_faces(mesh)
        top_cells = [
            cell_id
            for cell_id, face in enumerate(faces)
            if all(mesh.nodes[node_id][1] >= 1.0 for node_id in face)
        ]
        self.assertEqual(6, len(top_cells))

        region = select_coplanar_region(mesh, top_cells[0])

        self.assertEqual(tuple(top_cells), region.cell_ids)
        self.assertGreater(region.normal[1], 0.99)

        flat_only = select_coplanar_region(
            mesh,
            top_cells[0],
            relative_tolerance=1e-8,
            normal_tolerance=1e-6,
        )
        self.assertEqual(2, len(flat_only.cell_ids))

        loads = surface_pressure_loads(mesh, region, -1000.0)
        total_fx = sum(load.components[0] for load in loads)
        total_fy = sum(load.components[1] for load in loads)
        self.assertAlmostEqual(0.0, total_fx, places=6)
        self.assertLess(total_fy, -2900.0)

    def test_stops_at_sharp_bevel_between_faces(self) -> None:
        mesh = self._curved_beam_mesh((1.0, 1.0, 1.5))
        faces = boundary_faces(mesh)
        flat_top_seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(
                mesh.nodes[node_id][1] == 1.0 and mesh.nodes[node_id][0] <= 1.0
                for node_id in face
            )
        )

        region = select_coplanar_region(mesh, flat_top_seed)

        self.assertEqual(2, len(region.cell_ids))

    def test_surface_pressure_along_coordinate_axis_applies_axis_loads(self) -> None:
        mesh = self._curved_beam_mesh((1.0, 1.15, 1.15, 1.0))
        faces = boundary_faces(mesh)
        top_seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(mesh.nodes[node_id][1] >= 1.0 for node_id in face)
        )
        region = select_coplanar_region(mesh, top_seed)

        loads = surface_pressure_loads(mesh, region, -1000.0, direction="y")

        self.assertEqual(6, len(loads))
        self.assertTrue(all(load.components[0] == 0.0 for load in loads))
        self.assertTrue(all(load.components[2] == 0.0 for load in loads))
        self.assertAlmostEqual(-1000.0 * region.area, sum(load.components[1] for load in loads))

        with self.assertRaisesRegex(ValueError, "direction"):
            surface_pressure_loads(mesh, region, 100.0, direction="diagonal")


if __name__ == "__main__":
    unittest.main()
