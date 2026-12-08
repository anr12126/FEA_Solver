import unittest

from fea.units import force_to_newtons, modulus_to_pascals, pressure_to_pascals


class UnitConversionTests(unittest.TestCase):
    def test_force_conversions(self) -> None:
        self.assertEqual(1_000.0, force_to_newtons(1, "kN"))
        self.assertAlmostEqual(4.4482216152605, force_to_newtons(1, "lbf"))

    def test_pressure_conversions(self) -> None:
        self.assertEqual(1_000_000.0, pressure_to_pascals(1, "MPa"))
        self.assertAlmostEqual(6_894.757293168, pressure_to_pascals(1, "psi"))

    def test_modulus_conversions(self) -> None:
        self.assertEqual(1_000_000_000.0, modulus_to_pascals(1, "GPa"))
        self.assertAlmostEqual(6_894_757.293168, modulus_to_pascals(1, "ksi"))

    def test_rejects_nonfinite_values_and_unknown_units(self) -> None:
        for value in (float("nan"), float("inf"), True, "2"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "finite"):
                force_to_newtons(value, "N")
        with self.assertRaisesRegex(ValueError, "unit"):
            pressure_to_pascals(1, "bar")


if __name__ == "__main__":
    unittest.main()
