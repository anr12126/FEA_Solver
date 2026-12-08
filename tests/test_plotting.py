import tempfile
import unittest
from pathlib import Path

import numpy as np

from fea.plotting import load_result_archive, plot_deformation, plot_stress


class PlottingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.result_path = Path(self.directory.name) / "result.npz"
        np.savez(
            self.result_path,
            nodes_m=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]),
            tetrahedra=np.array([[0, 1, 2, 3]], dtype=np.int64),
            displacements=np.array([[0.0, 0.0, 0.0], [0.1, 0.0, 0.0], [0.0, 0.2, 0.0], [0.0, 0.0, 0.3]]),
            nodal_von_mises=np.array([10.0, 20.0, 30.0, 40.0]),
            metadata_json=np.array("{}", dtype=np.str_),
        )

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_load_shared_result_contract(self) -> None:
        result = load_result_archive(self.result_path)
        self.assertEqual(result["nodes_m"].shape, (4, 3))
        self.assertEqual(result["displacements"].shape, (4, 3))
        self.assertEqual(result["nodal_von_mises"].shape, (4,))

    def test_stress_and_deformation_plots_are_written(self) -> None:
        stress_path = plot_stress(
            self.result_path,
            Path(self.directory.name) / "stress.png",
        )
        deformation_path = plot_deformation(
            self.result_path,
            Path(self.directory.name) / "deformation.png",
        )

        self.assertIsNotNone(stress_path)
        self.assertIsNotNone(deformation_path)
        self.assertTrue(stress_path.is_file())
        self.assertTrue(deformation_path.is_file())
        self.assertGreater(stress_path.stat().st_size, 0)
        self.assertGreater(deformation_path.stat().st_size, 0)

    def test_invalid_archive_node_reference_is_rejected(self) -> None:
        bad_path = Path(self.directory.name) / "bad.npz"
        np.savez(
            bad_path,
            nodes_m=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]),
            tetrahedra=np.array([[0, 0, 1, 2]], dtype=np.int64),
            displacements=np.zeros((2, 3)),
            nodal_von_mises=np.array([10.0, 20.0]),
            metadata_json=np.array("{}", dtype=np.str_),
        )

        with self.assertRaisesRegex(ValueError, "invalid node ID"):
            load_result_archive(bad_path)


if __name__ == "__main__":
    unittest.main()
