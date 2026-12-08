import unittest

from fea.gui_model import (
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


if __name__ == "__main__":
    unittest.main()
