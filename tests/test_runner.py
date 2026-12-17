import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from fea import (
    BoundaryConditions,
    DisplacementConstraint,
    LinearElasticMaterial,
    Mesh,
    PointLoad,
    analyze_transient_mesh,
    convert_mesh_to_meters,
    get_material,
    run_analysis,
    run_mesh_analysis,
    source_unit_scale,
)
from fea.plotting import load_result_archive
from fea.runner import (
    _validate_mesh_size,
    analyze_mesh,
    nodal_shear_and_bending_moment,
    save_analysis_output,
)


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )

    def test_source_unit_scales_and_mesh_conversion(self) -> None:
        expected_scales = {"m": 1.0, "mm": 1e-3, "in": 0.0254}
        for unit, scale in expected_scales.items():
            with self.subTest(unit=unit):
                self.assertEqual(scale, source_unit_scale(unit))
                converted = convert_mesh_to_meters(self.source_mesh, unit)
                self.assertEqual(self.source_mesh.tetrahedra, converted.tetrahedra)
                self.assertEqual(scale, converted.nodes[1][0])

    def test_unsupported_source_unit_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "m, mm, in"):
            source_unit_scale("cm")

    def test_mesh_size_must_be_finite_and_positive(self) -> None:
        for value in (0, -1, float("inf"), float("nan"), True, "2"):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "finite positive"
            ):
                _validate_mesh_size(value)

    def test_run_analysis_converts_mesh_solves_and_writes_plot_compatible_archive(self) -> None:
        boundary_data = {
            "forces": [
                {"node_ids": [3], "components": {"x": 1.0, "y": 0.0, "z": 0.0}}
            ],
            "displacements": [
                {
                    "node_ids": [0],
                    "components": {"x": 2e-6, "y": 0.0, "z": 0.0},
                },
                {
                    "node_ids": [1, 2],
                    "components": {"x": 0.0, "y": 0.0, "z": 0.0},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            boundary_path = root / "boundary_conditions.json"
            boundary_path.write_text(json.dumps(boundary_data), encoding="utf-8")
            output_path = root / "results" / "analysis.npz"
            with patch("fea.runner.generate_mesh", return_value=self.source_mesh) as mesh_mock:
                written = run_analysis(
                    stl_path=root / "part.stl",
                    source_unit="mm",
                    material_name="steel",
                    boundary_conditions_path=boundary_path,
                    output_path=output_path,
                    mesh_size=0.5,
                )

            self.assertEqual(output_path, written)
            mesh_mock.assert_called_once_with(root / "part.stl", 0.5)
            self.assertTrue(output_path.is_file())

            with np.load(output_path, allow_pickle=False) as archive:
                self.assertEqual(
                    {
                        "nodes_m",
                        "tetrahedra",
                        "displacements",
                        "element_stresses",
                        "element_strains",
                        "nodal_stresses",
                        "reaction_forces",
                        "nodal_von_mises",
                        "metadata_json",
                    },
                    set(archive.files),
                )
                self.assertEqual((4, 3), archive["nodes_m"].shape)
                self.assertEqual((1, 4), archive["tetrahedra"].shape)
                self.assertEqual((4, 3), archive["displacements"].shape)
                self.assertEqual((1, 6), archive["element_stresses"].shape)
                self.assertEqual((1, 6), archive["element_strains"].shape)
                self.assertEqual((4, 6), archive["nodal_stresses"].shape)
                self.assertEqual((4, 3), archive["reaction_forces"].shape)
                self.assertEqual((4,), archive["nodal_von_mises"].shape)
                self.assertEqual((), archive["metadata_json"].shape)
                self.assertTrue(np.allclose(archive["nodes_m"][1], [1e-3, 0, 0]))
                self.assertEqual(2e-6, archive["displacements"][0, 0])

                metadata = json.loads(str(archive["metadata_json"].item()))
                self.assertEqual(1, metadata["format_version"])
                self.assertEqual("mm", metadata["source_unit"])
                self.assertEqual(1e-3, metadata["source_to_meters_scale"])
                self.assertEqual(0.5, metadata["mesh_size"])
                self.assertEqual("mm", metadata["mesh_size_unit"])
                self.assertEqual("steel", metadata["material"]["name"])
                self.assertEqual(
                    ["xx", "yy", "zz", "xy", "yz", "zx"],
                    metadata["stress_component_order"],
                )
                self.assertEqual("Pa", metadata["array_units"]["nodal_von_mises"])

            plot_data = load_result_archive(output_path)
            self.assertEqual((4, 3), plot_data["nodes_m"].shape)
            self.assertEqual((4,), plot_data["nodal_von_mises"].shape)
            self.assertTrue(plot_data["metadata_json"])

    def test_invalid_inputs_fail_before_meshing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "results.npz"
            with patch("fea.runner.generate_mesh") as mesh_mock:
                with self.assertRaisesRegex(ValueError, "m, mm, in"):
                    run_analysis(
                        "part.stl", "cm", "steel", "boundary.json", output_path
                    )
                with self.assertRaisesRegex(ValueError, "finite positive"):
                    run_analysis(
                        "part.stl", "m", "steel", "boundary.json", output_path, 0
                    )
            mesh_mock.assert_not_called()

    def test_output_must_be_an_npz_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch("fea.runner.generate_mesh") as mesh_mock:
                with self.assertRaisesRegex(ValueError, r"\.npz"):
                    run_analysis(
                        "part.stl", "m", "steel", "boundary.json",
                        Path(directory) / "results.json",
                    )
            mesh_mock.assert_not_called()

    def test_run_mesh_analysis_solves_existing_mesh_and_returns_fields(self) -> None:
        material = LinearElasticMaterial("custom", 70e9, 0.3)
        conditions = BoundaryConditions(
            forces=(PointLoad((3,), (1000.0, 0.0, 0.0)),),
            displacements=(
                DisplacementConstraint((0, 1, 2), (0.0, 0.0, 0.0)),
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "in-memory.npz"
            analysis = run_mesh_analysis(
                self.source_mesh,
                "mm",
                material,
                conditions,
                output_path,
            )

            self.assertEqual(output_path, analysis.output_path)
            self.assertEqual((1e-3, 0.0, 0.0), analysis.mesh.nodes[1])
            self.assertEqual((4, 3), analysis.result.displacements.shape)
            self.assertEqual((4,), analysis.nodal_von_mises.shape)
            self.assertTrue(output_path.is_file())
            with np.load(output_path, allow_pickle=False) as archive:
                metadata = json.loads(str(archive["metadata_json"].item()))
            self.assertEqual("custom", metadata["material"]["name"])
            self.assertIsNone(metadata["material"]["density_kg_per_m3"])

    def test_analyze_mesh_keeps_results_in_memory_until_explicit_save(self) -> None:
        material = LinearElasticMaterial("custom", 70e9, 0.3)
        conditions = BoundaryConditions(
            forces=(PointLoad((3,), (1000.0, 0.0, 0.0)),),
            displacements=(
                DisplacementConstraint((0, 1, 2), (0.0, 0.0, 0.0)),
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "results.npz"
            analysis = analyze_mesh(
                self.source_mesh,
                "mm",
                material,
                conditions,
            )

            self.assertIsNone(analysis.output_path)
            self.assertFalse(output_path.exists())
            self.assertIsNotNone(analysis.applied_forces)
            self.assertEqual((4, 3), analysis.applied_forces.shape)
            self.assertEqual(1000.0, analysis.applied_forces[3, 0])
            self.assertEqual(output_path, save_analysis_output(analysis, output_path))
            self.assertTrue(output_path.is_file())

    def test_transient_mesh_analysis_saves_history_and_static_comparison(self) -> None:
        material = get_material("steel")
        conditions = BoundaryConditions(
            forces=(PointLoad((3,), (1000.0, 0.0, 0.0)),),
            displacements=(
                DisplacementConstraint((0, 1, 2), (0.0, 0.0, 0.0)),
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "transient.npz"
            analysis = analyze_transient_mesh(
                self.source_mesh,
                "mm",
                material,
                conditions,
            )

            self.assertIsNotNone(analysis.transient)
            self.assertLess(analysis.transient.relative_static_error, 0.02)
            self.assertEqual((1e-3, 0.0, 0.0), analysis.mesh.nodes[1])
            self.assertTrue(
                np.allclose(
                    analysis.result.displacements,
                    analysis.transient.static_result.displacements,
                )
            )
            self.assertEqual(output_path, save_analysis_output(analysis, output_path))
            with np.load(output_path, allow_pickle=False) as archive:
                self.assertIn("transient_times_s", archive.files)
                self.assertIn("transient_displacements_m", archive.files)
                self.assertIn("transient_relative_static_error", archive.files)
                self.assertEqual(
                    (len(analysis.transient.times), 4, 3),
                    archive["transient_displacements_m"].shape,
                )
                metadata = json.loads(str(archive["metadata_json"].item()))
                self.assertEqual("linear_transient_step", metadata["analysis_method"])
                self.assertEqual(
                    analysis.transient.relative_static_error,
                    metadata["transient"]["relative_static_error"],
                )

    def test_nodal_shear_and_bending_moment_matches_cantilever_statics(self) -> None:
        nodes_m = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 1.0],
                [2.0, 0.0, 0.0],
                [2.0, 0.0, 1.0],
                [4.0, 0.0, 0.0],
                [4.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        applied_forces = np.zeros_like(nodes_m)
        applied_forces[4] = [0.0, 0.0, -500.0]
        applied_forces[5] = [0.0, 0.0, -500.0]
        reaction_forces = np.zeros_like(nodes_m)
        reaction_forces[0] = [4000.0, 0.0, 500.0]
        reaction_forces[1] = [-4000.0, 0.0, 500.0]

        shear_n, moment_nm = nodal_shear_and_bending_moment(
            nodes_m,
            applied_forces,
            reaction_forces,
        )

        self.assertTrue(np.allclose(shear_n, 1000.0))
        self.assertTrue(np.allclose(moment_nm, [4000.0, 4000.0, 2000.0, 2000.0, 0.0, 0.0]))


if __name__ == "__main__":
    unittest.main()
