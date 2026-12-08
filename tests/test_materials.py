import unittest

from fea.materials import LinearElasticMaterial, get_material, list_materials


class MaterialTests(unittest.TestCase):
    def test_builtin_material_names(self) -> None:
        self.assertEqual(("aluminum", "steel"), list_materials())

    def test_get_steel_case_insensitively(self) -> None:
        material = get_material(" Steel ")
        self.assertEqual(200e9, material.youngs_modulus)
        self.assertEqual(0.3, material.poisson_ratio)
        self.assertEqual(7850.0, material.density)

    def test_get_aluminum(self) -> None:
        material = get_material("aluminum")
        self.assertEqual(69e9, material.youngs_modulus)
        self.assertEqual(0.33, material.poisson_ratio)

    def test_custom_material_can_omit_density_for_static_analysis(self) -> None:
        material = LinearElasticMaterial(
            name="custom",
            youngs_modulus=50e9,
            poisson_ratio=0.28,
        )

        self.assertIsNone(material.density)

    def test_material_properties_must_be_finite(self) -> None:
        with self.assertRaisesRegex(ValueError, "finite and positive"):
            LinearElasticMaterial("bad", float("inf"), 0.3)
        with self.assertRaisesRegex(ValueError, "finite and positive"):
            LinearElasticMaterial("bad", 10.0, 0.3, float("nan"))

    def test_unknown_material_lists_choices(self) -> None:
        with self.assertRaisesRegex(ValueError, "Available materials: aluminum, steel"):
            get_material("copper")


if __name__ == "__main__":
    unittest.main()
