import unittest

import numpy as np
from scipy import sparse

from fea.boundary_conditions import (
    BoundaryConditions,
    DisplacementConstraint,
    PointLoad,
)
from fea.materials import LinearElasticMaterial, get_material
from fea.meshing import Mesh
from fea.solver import (
    PatchTestResult,
    SingularStiffnessError,
    TransientSolverResult,
    assemble_sparse_stiffness,
    assemble_stiffness,
    constitutive_matrix,
    nodal_von_mises,
    solve_linear_elastic,
    solve_linear_transient,
    solve_mesh,
    solve_mesh_transient,
    verify_linear_patch_test,
)


class SolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.nodes = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        self.tetrahedra = np.array([[0, 1, 2, 3]], dtype=np.int64)

    def test_constitutive_matrix_is_symmetric_and_shear_uses_mu(self) -> None:
        matrix = constitutive_matrix(1000.0, 0.25)
        mu = 1000.0 / (2.0 * 1.25)
        self.assertTrue(np.allclose(matrix, matrix.T))
        self.assertAlmostEqual(mu, matrix[3, 3])

    def test_stiffness_is_symmetric_and_positive_semidefinite(self) -> None:
        stiffness = assemble_stiffness(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
        )
        self.assertTrue(np.allclose(stiffness, stiffness.T))
        eigenvalues = np.linalg.eigvalsh(stiffness)
        self.assertGreaterEqual(eigenvalues[-1], 0.0)

    def test_sparse_stiffness_is_csr_and_symmetric(self) -> None:
        stiffness = assemble_sparse_stiffness(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
        )
        self.assertIsInstance(stiffness, sparse.csr_matrix)
        self.assertTrue(
            np.allclose(
                stiffness.toarray(),
                stiffness.T.toarray(),
            )
        )

    def test_rigid_translation_produces_zero_strain_and_stress(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8], dtype=np.int64)
        prescribed = np.full(9, 0.01, dtype=np.float64)
        result = solve_linear_elastic(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
            np.zeros(12, dtype=np.float64),
            fixed,
            prescribed,
        )
        self.assertTrue(np.allclose(result.element_strains, 0.0, atol=1e-12))
        self.assertTrue(np.allclose(result.element_stresses, 0.0, atol=1e-12))

    def test_solve_applies_load_and_balances_reactions(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8], dtype=np.int64)
        forces = np.zeros(12, dtype=np.float64)
        forces[9] = 10.0
        result = solve_linear_elastic(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
            forces,
            fixed,
            np.zeros(9, dtype=np.float64),
        )
        equilibrium = result.reaction_forces.sum(axis=0)
        self.assertTrue(np.allclose(equilibrium, [-10.0, 0.0, 0.0], atol=1e-8))
        self.assertTrue(np.all(np.isfinite(result.displacements)))
        self.assertEqual((1, 6), result.element_stresses.shape)

    def test_prescribed_displacement_is_applied_exactly(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], dtype=np.int64)
        prescribed = np.zeros(10, dtype=np.float64)
        prescribed[9] = 0.002
        result = solve_linear_elastic(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
            np.zeros(12, dtype=np.float64),
            fixed,
            prescribed,
        )
        self.assertAlmostEqual(result.displacements[3, 0], 0.002)

    def test_constant_displacement_gradient_is_compatible(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8, 11], dtype=np.int64)
        prescribed = np.array(
            [0.0, 0.0, 0.0,
             0.002, 0.001, 0.0,
             0.001, -0.001, 0.0,
             0.0],
            dtype=np.float64,
        )
        result = solve_linear_elastic(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
            np.zeros(12, dtype=np.float64),
            fixed,
            prescribed,
        )
        expected_strain = np.array([[0.002, -0.001, 0.0, 0.002, 0.0, 0.0]])
        self.assertTrue(np.allclose(result.element_strains, expected_strain, atol=1e-8))

    def test_singular_free_dof_system_is_rejected(self) -> None:
        with self.assertRaises(SingularStiffnessError):
            solve_linear_elastic(
                self.nodes,
                self.tetrahedra,
                1000.0,
                0.25,
                np.zeros(12, dtype=np.float64),
                np.empty((0,), dtype=np.int64),
                np.empty((0,), dtype=np.float64),
            )

    def test_invalid_mesh_element_is_rejected(self) -> None:
        degenerate = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0], [3.0, 0.0, 0.0]],
            dtype=np.float64,
        )
        with self.assertRaisesRegex(ValueError, "nonzero"):
            assemble_stiffness(
                degenerate,
                np.array([[0, 1, 2, 3]], dtype=np.int64),
                1000.0,
                0.25,
            )

    def test_von_mises_uniaxial_stress(self) -> None:
        stress = np.array([[100.0, 0.0, 0.0, 0.0, 0.0, 0.0]], dtype=np.float64)
        self.assertTrue(np.allclose(nodal_von_mises(stress), [100.0]))

    def test_linear_patch_test_has_expected_affine_strain_and_stress(self) -> None:
        nodes = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 1.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 1.0],
                [1.0, 1.0, 1.0],
                [0.0, 1.0, 1.0],
            ],
            dtype=np.float64,
        )
        tetrahedra = np.array(
            [
                [0, 1, 3, 4],
                [1, 2, 3, 6],
                [1, 4, 5, 6],
                [3, 4, 6, 7],
                [1, 3, 4, 6],
            ],
            dtype=np.int64,
        )
        gradient = np.array(
            [
                [0.002, 0.001, 0.0],
                [0.0005, -0.001, 0.00025],
                [0.0, 0.00075, 0.0015],
            ],
            dtype=np.float64,
        )
        offset = np.array([0.001, -0.002, 0.003], dtype=np.float64)

        result = verify_linear_patch_test(
            nodes,
            tetrahedra,
            1000.0,
            0.25,
            gradient,
            offset,
            rtol=1e-10,
            atol=1e-10,
        )

        self.assertIsInstance(result, PatchTestResult)
        self.assertTrue(result.passed)
        self.assertLess(result.max_element_strain_error, 1e-10)
        self.assertLess(result.max_element_stress_error, 1e-8)
        self.assertLess(result.max_nodal_stress_error, 1e-8)

    def test_solve_mesh_adapter(self) -> None:
        mesh = Mesh(
            nodes=tuple(map(tuple, self.nodes.tolist())),
            tetrahedra=((0, 1, 2, 3),),
        )
        boundary = BoundaryConditions(
            forces=(PointLoad(node_ids=(3,), components=(10.0, 0.0, 0.0)),),
            displacements=(DisplacementConstraint(
                node_ids=(0, 1, 2),
                components=(0.0, 0.0, 0.0),
            ),),
        )
        result = solve_mesh(mesh, get_material("steel"), boundary)
        self.assertEqual((4, 3), result.displacements.shape)
        self.assertEqual((4, 6), result.nodal_stresses.shape)

    def test_damped_transient_response_settles_to_static_solution(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8], dtype=np.int64)
        forces = np.zeros(12, dtype=np.float64)
        forces[9] = 10.0

        result = solve_linear_transient(
            self.nodes,
            self.tetrahedra,
            1000.0,
            0.25,
            1000.0,
            forces,
            fixed,
            np.zeros(9, dtype=np.float64),
        )

        self.assertIsInstance(result, TransientSolverResult)
        self.assertEqual(
            (len(result.times), 4, 3),
            result.displacement_history.shape,
        )
        self.assertEqual(0.0, result.times[0])
        self.assertGreater(result.times[-1], 0.0)
        self.assertGreater(result.first_natural_frequency_hz, 0.0)
        self.assertLess(result.relative_static_error, 0.02)
        self.assertTrue(
            np.allclose(
                result.displacement_history[-1],
                result.static_result.displacements,
                rtol=0.02,
                atol=1e-12,
            )
        )

    def test_transient_mesh_adapter_requires_material_density(self) -> None:
        mesh = Mesh(
            nodes=tuple(map(tuple, self.nodes.tolist())),
            tetrahedra=((0, 1, 2, 3),),
        )
        boundary = BoundaryConditions(
            forces=(PointLoad((3,), (10.0, 0.0, 0.0)),),
            displacements=(
                DisplacementConstraint((0, 1, 2), (0.0, 0.0, 0.0)),
            ),
        )

        with self.assertRaisesRegex(ValueError, "material density"):
            solve_mesh_transient(
                mesh,
                LinearElasticMaterial("custom", 1000.0, 0.25),
                boundary,
            )

    def test_transient_solver_rejects_nonpositive_density(self) -> None:
        fixed = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8], dtype=np.int64)
        with self.assertRaisesRegex(ValueError, "density"):
            solve_linear_transient(
                self.nodes,
                self.tetrahedra,
                1000.0,
                0.25,
                0.0,
                np.zeros(12, dtype=np.float64),
                fixed,
                np.zeros(9, dtype=np.float64),
            )

    def test_force_entry_is_distributed_across_unique_nodes(self) -> None:
        mesh = Mesh(
            nodes=tuple(map(tuple, self.nodes.tolist())),
            tetrahedra=((0, 1, 2, 3),),
        )
        boundary = BoundaryConditions(
            forces=(
                PointLoad(node_ids=(2, 3), components=(10.0, -6.0, 0.0)),
                PointLoad(node_ids=(3,), components=(2.0, 0.0, 0.0)),
            ),
            displacements=(DisplacementConstraint(
                node_ids=(0, 1, 2),
                components=(0.0, 0.0, 0.0),
            ),),
        )
        result = solve_mesh(mesh, get_material("steel"), boundary)
        free_reaction = result.reaction_forces.sum(axis=0)
        self.assertTrue(np.allclose(free_reaction, [-12.0, 6.0, 0.0], atol=1e-8))

    def test_sparse_storage_is_smaller_than_dense_for_large_regular_mesh(self) -> None:
        axis = np.linspace(0.0, 1.0, 6)
        coordinates = np.array(
            [(x, y, z) for z in axis for y in axis for x in axis],
            dtype=np.float64,
        )
        tetrahedra = np.array(
            [[index, index + 1, index + 6, index + 36] for index in range(25)],
            dtype=np.int64,
        )
        if np.any(tetrahedra >= coordinates.shape[0]):
            tetrahedra = np.array([[0, 1, 6, 36]], dtype=np.int64)
        stiffness = assemble_sparse_stiffness(
            coordinates,
            tetrahedra,
            1000.0,
            0.25,
        )
        dense_bytes = (3 * coordinates.shape[0]) ** 2 * 8
        sparse_bytes = (
            stiffness.data.nbytes
            + stiffness.indices.nbytes
            + stiffness.indptr.nbytes
        )
        self.assertLess(sparse_bytes, dense_bytes)


if __name__ == "__main__":
    unittest.main()
