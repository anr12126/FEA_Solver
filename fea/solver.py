"""Linear-elastic finite element solver for tetrahedral meshes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from scipy import sparse
from scipy.sparse import linalg as sparse_linalg

if TYPE_CHECKING:
    from .boundary_conditions import BoundaryConditions
    from .materials import LinearElasticMaterial
    from .meshing import Mesh


class SingularStiffnessError(np.linalg.LinAlgError):
    """Raised when the free degrees of freedom do not have a unique solution."""


@dataclass(frozen=True)
class SolverResult:
    displacements: np.ndarray
    element_stresses: np.ndarray
    element_strains: np.ndarray
    nodal_stresses: np.ndarray
    reaction_forces: np.ndarray


@dataclass(frozen=True)
class TransientSolverResult:
    times: np.ndarray
    displacement_history: np.ndarray
    static_result: SolverResult
    relative_static_error: float
    first_natural_frequency_hz: float
    time_step_s: float
    damping_ratio: float


@dataclass(frozen=True)
class PatchTestResult:
    passed: bool
    max_element_strain_error: float
    max_element_stress_error: float
    max_nodal_stress_error: float
    expected_strain: np.ndarray
    expected_stress: np.ndarray


def _validate_mesh(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(nodes, np.ndarray) or not isinstance(tetrahedra, np.ndarray):
        raise ValueError("nodes and tetrahedra must be NumPy arrays")
    if nodes.ndim != 2 or nodes.shape[1:] != (3,) or nodes.shape[0] < 1:
        raise ValueError("nodes must have shape (n_nodes, 3)")
    if tetrahedra.ndim != 2 or tetrahedra.shape[1:] != (4,) or tetrahedra.shape[0] < 1:
        raise ValueError("tetrahedra must have shape (n_elements, 4)")
    if not np.issubdtype(nodes.dtype, np.floating) and not np.issubdtype(nodes.dtype, np.integer):
        raise ValueError("nodes must contain numeric values")
    if not np.issubdtype(tetrahedra.dtype, np.integer) or np.issubdtype(tetrahedra.dtype, np.bool_):
        raise ValueError("tetrahedra must contain integer node IDs")

    node_array = np.asarray(nodes, dtype=np.float64)
    element_array = np.asarray(tetrahedra, dtype=np.int64)
    if not np.all(np.isfinite(node_array)):
        raise ValueError("node coordinates must be finite")
    if np.any(element_array < 0) or np.any(element_array >= node_array.shape[0]):
        raise ValueError("tetrahedra contain an out-of-range node ID")
    if np.any([np.unique(element).size != 4 for element in element_array]):
        raise ValueError("a tetrahedron must contain four distinct node IDs")

    for element in element_array:
        matrix = np.ones((4, 4), dtype=np.float64)
        matrix[:, 1:] = node_array[element]
        if abs(np.linalg.det(matrix)) <= np.finfo(np.float64).eps:
            raise ValueError("tetrahedron volume must be nonzero")
    return node_array, element_array


def _validate_material(
    youngs_modulus: float,
    poisson_ratio: float,
) -> tuple[float, float]:
    if isinstance(youngs_modulus, (bool, np.bool_)) or isinstance(poisson_ratio, (bool, np.bool_)):
        raise ValueError("material properties must be numeric")
    try:
        youngs_modulus = float(youngs_modulus)
        poisson_ratio = float(poisson_ratio)
    except (TypeError, ValueError) as exc:
        raise ValueError("material properties must be numeric") from exc
    if not np.isfinite(youngs_modulus) or youngs_modulus <= 0:
        raise ValueError("Young's modulus must be finite and positive")
    if not np.isfinite(poisson_ratio) or not -1.0 < poisson_ratio < 0.5:
        raise ValueError("Poisson's ratio must be greater than -1 and less than 0.5")
    return youngs_modulus, poisson_ratio


def constitutive_matrix(youngs_modulus: float, poisson_ratio: float) -> np.ndarray:
    """Return the 3D isotropic elasticity matrix in engineering strain Voigt form."""

    youngs_modulus, poisson_ratio = _validate_material(youngs_modulus, poisson_ratio)
    mu = youngs_modulus / (2.0 * (1.0 + poisson_ratio))
    lam = youngs_modulus * poisson_ratio / (
        (1.0 + poisson_ratio) * (1.0 - 2.0 * poisson_ratio)
    )
    return np.array(
        [
            [lam + 2.0 * mu, lam, lam, 0.0, 0.0, 0.0],
            [lam, lam + 2.0 * mu, lam, 0.0, 0.0, 0.0],
            [lam, lam, lam + 2.0 * mu, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, mu, 0.0, 0.0],
            [0.0, 0.0, 0.0, 0.0, mu, 0.0],
            [0.0, 0.0, 0.0, 0.0, 0.0, mu],
        ],
        dtype=np.float64,
    )


def _element_geometry(
    coordinates: np.ndarray,
) -> tuple[np.ndarray, float]:
    matrix = np.ones((4, 4), dtype=np.float64)
    matrix[:, 1:] = coordinates
    inverse = np.linalg.inv(matrix)
    gradients = inverse[1:, :]
    volume = abs(np.linalg.det(matrix)) / 6.0

    b_matrix = np.zeros((6, 12), dtype=np.float64)
    for node in range(4):
        dx, dy, dz = gradients[:, node]
        column = 3 * node
        b_matrix[0, column] = dx
        b_matrix[1, column + 1] = dy
        b_matrix[2, column + 2] = dz
        b_matrix[3, column] = dy
        b_matrix[3, column + 1] = dx
        b_matrix[4, column + 1] = dz
        b_matrix[4, column + 2] = dy
        b_matrix[5, column] = dz
        b_matrix[5, column + 2] = dx
    return b_matrix, volume


def assemble_stiffness(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
) -> np.ndarray:
    """Assemble a dense global stiffness matrix for a tetrahedral mesh."""

    node_array, element_array = _validate_mesh(nodes, tetrahedra)
    youngs_modulus, poisson_ratio = _validate_material(youngs_modulus, poisson_ratio)
    elasticity = constitutive_matrix(youngs_modulus, poisson_ratio)
    stiffness = np.zeros((3 * node_array.shape[0], 3 * node_array.shape[0]), dtype=np.float64)

    for element in element_array:
        b_matrix, volume = _element_geometry(node_array[element])
        element_stiffness = b_matrix.T @ elasticity @ b_matrix * volume
        dofs = np.array(
            [[3 * node, 3 * node + 1, 3 * node + 2] for node in element],
            dtype=np.int64,
        ).ravel()
        stiffness[np.ix_(dofs, dofs)] += element_stiffness
    return stiffness


def assemble_sparse_stiffness(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
) -> sparse.csr_matrix:
    """Assemble the global stiffness matrix in compressed sparse row format."""

    node_array, element_array = _validate_mesh(nodes, tetrahedra)
    youngs_modulus, poisson_ratio = _validate_material(youngs_modulus, poisson_ratio)
    elasticity = constitutive_matrix(youngs_modulus, poisson_ratio)
    row_indices: list[int] = []
    column_indices: list[int] = []
    values: list[float] = []

    for element in element_array:
        b_matrix, volume = _element_geometry(node_array[element])
        element_stiffness = b_matrix.T @ elasticity @ b_matrix * volume
        dofs = np.array(
            [[3 * node, 3 * node + 1, 3 * node + 2] for node in element],
            dtype=np.int64,
        ).ravel()
        for row_offset, row_dof in enumerate(dofs):
            for column_offset, column_dof in enumerate(dofs):
                row_indices.append(int(row_dof))
                column_indices.append(int(column_dof))
                values.append(float(element_stiffness[row_offset, column_offset]))

    stiffness = sparse.coo_matrix(
        (
            np.asarray(values, dtype=np.float64),
            (
                np.asarray(row_indices, dtype=np.int64),
                np.asarray(column_indices, dtype=np.int64),
            ),
        ),
        shape=(3 * node_array.shape[0], 3 * node_array.shape[0]),
    ).tocsr()
    stiffness.eliminate_zeros()
    return stiffness


def _validate_boundaries(
    n_nodes: int,
    force_vector: np.ndarray,
    fixed_dofs: np.ndarray,
    prescribed_displacements: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not isinstance(force_vector, np.ndarray):
        raise ValueError("force_vector must be a NumPy array")
    if not isinstance(fixed_dofs, np.ndarray) or not isinstance(prescribed_displacements, np.ndarray):
        raise ValueError("fixed_dofs and prescribed_displacements must be NumPy arrays")
    if force_vector.shape != (3 * n_nodes,) or not np.issubdtype(force_vector.dtype, np.number):
        raise ValueError("force_vector must have shape (3 * n_nodes,) and numeric dtype")
    if fixed_dofs.ndim != 1 or not np.issubdtype(fixed_dofs.dtype, np.integer):
        raise ValueError("fixed_dofs must be a one-dimensional integer array")
    if fixed_dofs.dtype == np.bool_:
        raise ValueError("fixed_dofs must contain integer DOF IDs")
    if prescribed_displacements.shape != (fixed_dofs.shape[0],):
        raise ValueError("prescribed_displacements must have one value per fixed DOF")
    if not np.issubdtype(prescribed_displacements.dtype, np.number):
        raise ValueError("prescribed_displacements must contain numeric values")

    forces = np.asarray(force_vector, dtype=np.float64)
    fixed = np.asarray(fixed_dofs, dtype=np.int64)
    prescribed = np.asarray(prescribed_displacements, dtype=np.float64)
    if not np.all(np.isfinite(forces)):
        raise ValueError("force vector must contain finite values")
    if np.any(fixed < 0) or np.any(fixed >= forces.shape[0]):
        raise ValueError("fixed DOF is outside the mesh")
    if np.unique(fixed).size != fixed.size:
        raise ValueError("fixed DOFs must be unique")
    if not np.all(np.isfinite(prescribed)):
        raise ValueError("prescribed displacements must be finite")
    return forces, fixed, prescribed


def solve_linear_elastic(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
    force_vector: np.ndarray,
    fixed_dofs: np.ndarray,
    prescribed_displacements: np.ndarray,
) -> SolverResult:
    """Solve a linear static analysis and calculate element/nodal stresses."""

    node_array, element_array = _validate_mesh(nodes, tetrahedra)
    youngs_modulus, poisson_ratio = _validate_material(youngs_modulus, poisson_ratio)
    forces, fixed, prescribed = _validate_boundaries(
        node_array.shape[0],
        force_vector,
        fixed_dofs,
        prescribed_displacements,
    )

    stiffness = assemble_sparse_stiffness(
        node_array,
        element_array,
        youngs_modulus,
        poisson_ratio,
    )
    n_dofs = stiffness.shape[0]
    fixed_mask = np.zeros(n_dofs, dtype=bool)
    fixed_mask[fixed] = True
    free = np.flatnonzero(~fixed_mask)

    displacements = np.zeros(n_dofs, dtype=np.float64)
    displacements[fixed] = prescribed
    if free.size:
        try:
            free_stiffness = stiffness.tocsr()[free][:, free].tocsc()
            right_hand_side = (
                forces[free]
                - stiffness.tocsr()[free][:, fixed] @ displacements[fixed]
            )
            free_solution = sparse_linalg.splu(free_stiffness).solve(right_hand_side)
        except RuntimeError as exc:
            raise SingularStiffnessError(
                "the free-DOF stiffness matrix is singular"
            ) from exc
        if not np.all(np.isfinite(free_solution)):
            raise SingularStiffnessError(
                "the free-DOF stiffness matrix is singular"
            )
        displacements[free] = free_solution
    reaction_forces = (stiffness @ displacements - forces).reshape((-1, 3))

    elasticity = constitutive_matrix(youngs_modulus, poisson_ratio)
    element_strains = np.zeros((element_array.shape[0], 6), dtype=np.float64)
    element_stresses = np.zeros((element_array.shape[0], 6), dtype=np.float64)
    nodal_sum = np.zeros((node_array.shape[0], 6), dtype=np.float64)
    nodal_weights = np.zeros(node_array.shape[0], dtype=np.float64)

    for element_index, element in enumerate(element_array):
        b_matrix, volume = _element_geometry(node_array[element])
        dofs = np.array(
            [[3 * node, 3 * node + 1, 3 * node + 2] for node in element],
            dtype=np.int64,
        ).ravel()
        element_strains[element_index] = b_matrix @ displacements[dofs]
        element_stresses[element_index] = elasticity @ element_strains[element_index]
        for node in element:
            nodal_sum[node] += element_stresses[element_index] * volume
            nodal_weights[node] += volume

    nodal_stresses = np.zeros_like(nodal_sum)
    connected = nodal_weights > 0
    nodal_stresses[connected] = nodal_sum[connected] / nodal_weights[connected, None]

    return SolverResult(
        displacements=displacements.reshape((-1, 3)),
        element_stresses=element_stresses,
        element_strains=element_strains,
        nodal_stresses=nodal_stresses,
        reaction_forces=reaction_forces,
    )


def nodal_von_mises(stress: np.ndarray) -> np.ndarray:
    """Calculate nodal Von Mises stress from [xx, yy, zz, xy, yz, zx]."""

    if not isinstance(stress, np.ndarray) or stress.ndim != 2 or stress.shape[1] != 6:
        raise ValueError("stress must have shape (n_nodes, 6)")
    if not np.issubdtype(stress.dtype, np.number) or not np.all(np.isfinite(stress)):
        raise ValueError("stress must contain finite numeric values")
    xx, yy, zz, xy, yz, zx = stress.T
    return np.sqrt(
        0.5
        * (
            (xx - yy) ** 2
            + (yy - zz) ** 2
            + (zz - xx) ** 2
            + 6.0 * (xy ** 2 + yz ** 2 + zx ** 2)
        )
    )


def verify_linear_patch_test(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
    displacement_gradient: np.ndarray,
    displacement_offset: np.ndarray | None = None,
    rtol: float = 1e-10,
    atol: float = 1e-10,
) -> PatchTestResult:
    """Verify an affine displacement patch exactly on a tetrahedral mesh."""

    node_array, element_array = _validate_mesh(nodes, tetrahedra)
    youngs_modulus, poisson_ratio = _validate_material(
        youngs_modulus,
        poisson_ratio,
    )
    if not isinstance(displacement_gradient, np.ndarray):
        raise ValueError("displacement_gradient must be a NumPy array")
    if displacement_gradient.shape != (3, 3):
        raise ValueError("displacement_gradient must have shape (3, 3)")
    if not np.issubdtype(displacement_gradient.dtype, np.number):
        raise ValueError("displacement_gradient must contain numeric values")
    gradient = np.asarray(displacement_gradient, dtype=np.float64)
    if not np.all(np.isfinite(gradient)):
        raise ValueError("displacement_gradient must contain finite values")

    if displacement_offset is None:
        offset = np.zeros(3, dtype=np.float64)
    else:
        if not isinstance(displacement_offset, np.ndarray):
            raise ValueError("displacement_offset must be a NumPy array")
        if displacement_offset.shape != (3,) or not np.issubdtype(
            displacement_offset.dtype,
            np.number,
        ):
            raise ValueError("displacement_offset must have shape (3,) and numeric dtype")
        offset = np.asarray(displacement_offset, dtype=np.float64)
        if not np.all(np.isfinite(offset)):
            raise ValueError("displacement_offset must contain finite values")

    if isinstance(rtol, (bool, np.bool_)) or isinstance(atol, (bool, np.bool_)):
        raise ValueError("patch-test tolerances must be numeric")
    try:
        rtol = float(rtol)
        atol = float(atol)
    except (TypeError, ValueError) as exc:
        raise ValueError("patch-test tolerances must be numeric") from exc
    if not np.isfinite(rtol) or rtol < 0 or not np.isfinite(atol) or atol < 0:
        raise ValueError("patch-test tolerances must be finite and non-negative")

    prescribed = node_array @ gradient.T + offset
    prescribed_vector = prescribed.reshape(-1)
    fixed_dofs = np.arange(3 * node_array.shape[0], dtype=np.int64)
    result = solve_linear_elastic(
        node_array,
        element_array,
        youngs_modulus,
        poisson_ratio,
        np.zeros(3 * node_array.shape[0], dtype=np.float64),
        fixed_dofs,
        prescribed_vector,
    )

    expected_strain = np.array(
        [
            gradient[0, 0],
            gradient[1, 1],
            gradient[2, 2],
            gradient[0, 1] + gradient[1, 0],
            gradient[1, 2] + gradient[2, 1],
            gradient[2, 0] + gradient[0, 2],
        ],
        dtype=np.float64,
    )
    expected_stress = constitutive_matrix(
        youngs_modulus,
        poisson_ratio,
    ) @ expected_strain
    element_strain_error = np.max(
        np.abs(result.element_strains - expected_strain)
    )
    element_stress_error = np.max(
        np.abs(result.element_stresses - expected_stress)
    )
    nodal_stress_error = np.max(
        np.abs(result.nodal_stresses - expected_stress)
    )
    passed = (
        np.allclose(
            result.element_strains,
            expected_strain,
            rtol=rtol,
            atol=atol,
        )
        and np.allclose(
            result.element_stresses,
            expected_stress,
            rtol=rtol,
            atol=atol,
        )
        and np.allclose(
            result.nodal_stresses,
            expected_stress,
            rtol=rtol,
            atol=atol,
        )
    )
    return PatchTestResult(
        passed=passed,
        max_element_strain_error=float(element_strain_error),
        max_element_stress_error=float(element_stress_error),
        max_nodal_stress_error=float(nodal_stress_error),
        expected_strain=expected_strain,
        expected_stress=expected_stress,
    )


def _assemble_mesh_boundary_vectors(
    mesh: "Mesh",
    boundary_conditions: "BoundaryConditions",
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n_nodes = len(mesh.nodes)
    forces = np.zeros(3 * n_nodes, dtype=np.float64)

    for load in boundary_conditions.forces:
        unique_nodes = tuple(dict.fromkeys(load.node_ids))
        share = np.asarray(load.components, dtype=np.float64) / len(unique_nodes)
        for node in unique_nodes:
            if node < 0 or node >= n_nodes:
                raise ValueError("force boundary condition references an out-of-range node")
            forces[3 * node:3 * node + 3] += share

    fixed: list[int] = []
    prescribed: list[float] = []
    for constraint in boundary_conditions.displacements:
        for node in constraint.node_ids:
            if node < 0 or node >= n_nodes:
                raise ValueError("displacement boundary condition references an out-of-range node")
            for axis, value in enumerate(constraint.components):
                if value is not None:
                    fixed.append(3 * node + axis)
                    prescribed.append(float(value))

    if len(set(fixed)) != len(fixed):
        raise ValueError("fixed DOFs must be unique")
    return (
        forces,
        np.asarray(fixed, dtype=np.int64),
        np.asarray(prescribed, dtype=np.float64),
    )


def solve_mesh(
    mesh: "Mesh",
    material: "LinearElasticMaterial",
    boundary_conditions: "BoundaryConditions",
) -> SolverResult:
    """Solve existing project Mesh, material, and boundary-condition objects."""

    nodes = np.asarray(mesh.nodes, dtype=np.float64)
    tetrahedra = np.asarray(mesh.tetrahedra, dtype=np.int64)
    forces, fixed, prescribed = _assemble_mesh_boundary_vectors(
        mesh,
        boundary_conditions,
    )
    return solve_linear_elastic(
        nodes,
        tetrahedra,
        material.youngs_modulus,
        material.poisson_ratio,
        forces,
        fixed,
        prescribed,
    )


def solve_linear_transient(
    nodes: np.ndarray,
    tetrahedra: np.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
    density: float,
    force_vector: np.ndarray,
    fixed_dofs: np.ndarray,
    prescribed_displacements: np.ndarray,
    *,
    damping_ratio: float = 0.7,
    steps_per_period: int = 40,
    settling_exponents: float = 5.0,
) -> TransientSolverResult:
    """Solve a damped step-load response with Newmark average-acceleration integration."""

    node_array, element_array = _validate_mesh(nodes, tetrahedra)
    youngs_modulus, poisson_ratio = _validate_material(
        youngs_modulus,
        poisson_ratio,
    )
    forces, fixed, prescribed = _validate_boundaries(
        node_array.shape[0],
        force_vector,
        fixed_dofs,
        prescribed_displacements,
    )
    if isinstance(density, (bool, np.bool_)):
        raise ValueError("density must be finite and positive")
    try:
        density = float(density)
    except (TypeError, ValueError) as exc:
        raise ValueError("density must be finite and positive") from exc
    if not np.isfinite(density) or density <= 0:
        raise ValueError("density must be finite and positive")
    if isinstance(damping_ratio, (bool, np.bool_)):
        raise ValueError("damping_ratio must be finite and between 0 and 1")
    try:
        damping_ratio = float(damping_ratio)
    except (TypeError, ValueError) as exc:
        raise ValueError("damping_ratio must be finite and between 0 and 1") from exc
    if not np.isfinite(damping_ratio) or damping_ratio <= 0 or damping_ratio >= 1:
        raise ValueError("damping_ratio must be finite and between 0 and 1")
    if (
        isinstance(steps_per_period, (bool, np.bool_))
        or not isinstance(steps_per_period, (int, np.integer))
        or steps_per_period < 4
    ):
        raise ValueError("steps_per_period must be an integer of at least 4")
    if isinstance(settling_exponents, (bool, np.bool_)):
        raise ValueError("settling_exponents must be finite and positive")
    try:
        settling_exponents = float(settling_exponents)
    except (TypeError, ValueError) as exc:
        raise ValueError("settling_exponents must be finite and positive") from exc
    if not np.isfinite(settling_exponents) or settling_exponents <= 0:
        raise ValueError("settling_exponents must be finite and positive")

    stiffness = assemble_sparse_stiffness(
        node_array,
        element_array,
        youngs_modulus,
        poisson_ratio,
    )
    static_result = solve_linear_elastic(
        node_array,
        element_array,
        youngs_modulus,
        poisson_ratio,
        forces,
        fixed,
        prescribed,
    )

    nodal_mass = np.zeros(node_array.shape[0], dtype=np.float64)
    for element in element_array:
        _, volume = _element_geometry(node_array[element])
        nodal_mass[element] += density * volume / 4.0
    mass_diagonal = np.repeat(nodal_mass, 3)

    fixed_mask = np.zeros(stiffness.shape[0], dtype=bool)
    fixed_mask[fixed] = True
    free = np.flatnonzero(~fixed_mask)
    if not free.size:
        raise ValueError("transient analysis requires at least one free degree of freedom")
    if np.any(mass_diagonal[free] <= 0):
        raise ValueError("every free degree of freedom must have positive mass")

    free_stiffness = stiffness[free][:, free].tocsc()
    free_mass_diagonal = mass_diagonal[free]
    if free.size == 1:
        eigenvalue = float(free_stiffness[0, 0]) / free_mass_diagonal[0]
    else:
        try:
            eigenvalue = float(
                sparse_linalg.eigsh(
                    free_stiffness,
                    k=1,
                    M=sparse.diags(free_mass_diagonal, format="csc"),
                    sigma=0.0,
                    which="LM",
                    return_eigenvectors=False,
                )[0]
            )
        except (RuntimeError, ValueError) as exc:
            raise SingularStiffnessError(
                "could not estimate the first natural frequency"
            ) from exc
    if not np.isfinite(eigenvalue) or eigenvalue <= 0:
        raise SingularStiffnessError(
            "the free-DOF stiffness matrix has no positive natural frequency"
        )

    omega_1 = float(np.sqrt(eigenvalue))
    period = 2.0 * np.pi / omega_1
    target_time_step = period / int(steps_per_period)
    duration = settling_exponents / (damping_ratio * omega_1)
    n_steps = max(1, int(np.ceil(duration / target_time_step)))
    time_step = duration / n_steps
    times = np.linspace(0.0, duration, n_steps + 1, dtype=np.float64)

    # Stiffness-proportional damping sets the first-mode damping ratio; higher
    # modes receive proportionally more damping and decay quickly for display.
    damping = stiffness * (2.0 * damping_ratio / omega_1)
    free_damping = damping[free][:, free].tocsc()
    fixed_displacements = np.zeros(stiffness.shape[0], dtype=np.float64)
    fixed_displacements[fixed] = prescribed
    static_load = forces[free] - stiffness[free][:, fixed] @ prescribed

    beta = 0.25
    gamma = 0.5
    inverse_beta_dt_squared = 1.0 / (beta * time_step**2)
    gamma_over_beta_dt = gamma / (beta * time_step)
    effective_stiffness = (
        free_stiffness
        + free_damping * gamma_over_beta_dt
        + sparse.diags(free_mass_diagonal * inverse_beta_dt_squared)
    ).tocsc()
    try:
        effective_solver = sparse_linalg.splu(effective_stiffness)
    except RuntimeError as exc:
        raise SingularStiffnessError(
            "the transient effective stiffness matrix is singular"
        ) from exc

    displacement = np.zeros(free.size, dtype=np.float64)
    velocity = np.zeros(free.size, dtype=np.float64)
    acceleration = static_load / free_mass_diagonal
    displacement_history = np.zeros(
        (n_steps + 1, node_array.shape[0], 3),
        dtype=np.float64,
    )
    displacement_history[0].reshape(-1)[fixed] = prescribed

    for step in range(1, n_steps + 1):
        predicted_displacement = (
            displacement
            + time_step * velocity
            + time_step**2 * (0.5 - beta) * acceleration
        )
        predicted_velocity = velocity + time_step * (1.0 - gamma) * acceleration
        effective_force = (
            static_load
            + free_mass_diagonal * inverse_beta_dt_squared * predicted_displacement
            + free_damping
            @ (gamma_over_beta_dt * predicted_displacement - predicted_velocity)
        )
        new_displacement = effective_solver.solve(effective_force)
        new_acceleration = (
            new_displacement - predicted_displacement
        ) * inverse_beta_dt_squared
        new_velocity = predicted_velocity + time_step * gamma * new_acceleration

        full_displacement = fixed_displacements.copy()
        full_displacement[free] = new_displacement
        displacement_history[step] = full_displacement.reshape((-1, 3))
        displacement = new_displacement
        velocity = new_velocity
        acceleration = new_acceleration

    static_free = static_result.displacements.reshape(-1)[free]
    final_free = displacement_history[-1].reshape(-1)[free]
    static_norm = float(np.linalg.norm(static_free))
    relative_static_error = float(
        np.linalg.norm(final_free - static_free)
        / max(static_norm, np.finfo(np.float64).tiny)
    )
    return TransientSolverResult(
        times=times,
        displacement_history=displacement_history,
        static_result=static_result,
        relative_static_error=relative_static_error,
        first_natural_frequency_hz=omega_1 / (2.0 * np.pi),
        time_step_s=time_step,
        damping_ratio=damping_ratio,
    )


def solve_mesh_transient(
    mesh: "Mesh",
    material: "LinearElasticMaterial",
    boundary_conditions: "BoundaryConditions",
) -> TransientSolverResult:
    """Solve a damped step-load response using project mesh/material inputs."""

    nodes = np.asarray(mesh.nodes, dtype=np.float64)
    tetrahedra = np.asarray(mesh.tetrahedra, dtype=np.int64)
    forces, fixed, prescribed = _assemble_mesh_boundary_vectors(
        mesh,
        boundary_conditions,
    )
    if material.density is None:
        raise ValueError("transient analysis requires a material density")

    return solve_linear_transient(
        nodes,
        tetrahedra,
        material.youngs_modulus,
        material.poisson_ratio,
        material.density,
        forces,
        fixed,
        prescribed,
    )
