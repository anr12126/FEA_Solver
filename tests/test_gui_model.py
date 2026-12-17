import unittest

from fea.gui_model import (
    FixedSupportInput,
    PointForceInput,
    SurfacePressureInput,
    build_boundary_conditions,
    custom_material,
)
from fea.meshing import Mesh
from fea.surface_selection import boundary_faces, select_coplanar_region


class GuiModelTests(unittest.TestCase):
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
        faces = boundary_faces(self.mesh)
        seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if all(self.mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        self.base_region = select_coplanar_region(self.mesh, seed)

    def test_builds_fixed_support_and_converts_surface_and_point_loads(self) -> None:
        conditions = build_boundary_conditions(
            self.mesh,
            "m",
            self.base_region,
            (SurfacePressureInput(self.base_region, 1.0, "MPa"),),
            (PointForceInput(4, (0.0, -1.0, 0.0), "kN"),),
        )

        self.assertEqual(3, len(conditions.forces))
        self.assertEqual((0, 1, 2, 3), conditions.displacements[0].node_ids)
        self.assertEqual((0.0, 0.0, 0.0), conditions.displacements[0].components)
        self.assertAlmostEqual(-1_000_000.0, sum(
            load.components[2] for load in conditions.forces[:2]
        ))
        self.assertEqual((0.0, -1_000.0, 0.0), conditions.forces[2].components)
        self.assertEqual((4,), conditions.forces[2].node_ids)

    def test_rejects_point_loads_outside_mesh(self) -> None:
        with self.assertRaisesRegex(ValueError, "out-of-range"):
            build_boundary_conditions(
                self.mesh,
                "m",
                self.base_region,
                (),
                (PointForceInput(10, (1.0, 0.0, 0.0), "N"),),
            )

    def test_pressure_uses_meter_area_for_millimeter_mesh(self) -> None:
        conditions = build_boundary_conditions(
            self.mesh,
            "mm",
            self.base_region,
            (SurfacePressureInput(self.base_region, 1.0, "MPa"),),
            (),
        )

        self.assertAlmostEqual(
            -1.0,
            sum(load.components[2] for load in conditions.forces),
        )

    def test_custom_material_uses_si_and_omits_static_density(self) -> None:
        material = custom_material(2.0, "GPa", 0.25)

        self.assertEqual("custom", material.name)
        self.assertEqual(2e9, material.youngs_modulus)
        self.assertEqual(0.25, material.poisson_ratio)
        self.assertIsNone(material.density)

    def test_custom_material_accepts_transient_density(self) -> None:
        material = custom_material(2.0, "GPa", 0.25, density=2700.0)

        self.assertEqual(2700.0, material.density)

    def test_merges_multiple_fixed_supports_with_shared_nodes_and_partial_axes(self) -> None:
        faces = boundary_faces(self.mesh)
        side_seed = next(
            cell_id
            for cell_id, face in enumerate(faces)
            if not all(self.mesh.nodes[node_id][2] == 0.0 for node_id in face)
        )
        side_region = select_coplanar_region(self.mesh, side_seed)
        conditions = build_boundary_conditions(
            self.mesh,
            "m",
            None,
            (),
            (),
            fixed_supports=(
                FixedSupportInput(self.base_region, (True, False, True)),
                FixedSupportInput(side_region, (False, True, False)),
            ),
        )
        by_node: dict[int, tuple[float | None, float | None, float | None]] = {}
        for constraint in conditions.displacements:
            for node_id in constraint.node_ids:
                self.assertNotIn(node_id, by_node)
                by_node[node_id] = constraint.components
        shared = set(self.base_region.node_ids) & set(side_region.node_ids)
        self.assertTrue(shared)
        for node_id in shared:
            self.assertEqual((0.0, 0.0, 0.0), by_node[node_id])
        for node_id in set(self.base_region.node_ids) - shared:
            self.assertEqual((0.0, None, 0.0), by_node[node_id])

    def test_surface_pressure_axis_direction_routes_into_boundary_conditions(self) -> None:
        conditions = build_boundary_conditions(
            self.mesh,
            "m",
            self.base_region,
            (SurfacePressureInput(self.base_region, -2.0, "MPa", direction_mode="x"),),
            (),
        )

        self.assertEqual(2, len(conditions.forces))
        self.assertAlmostEqual(-2_000_000.0, sum(load.components[0] for load in conditions.forces))
        self.assertTrue(all(load.components[1] == 0.0 for load in conditions.forces))
        self.assertTrue(all(load.components[2] == 0.0 for load in conditions.forces))


if __name__ == "__main__":
    unittest.main()
