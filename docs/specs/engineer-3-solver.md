# Specification: Engineer 3 FEA Solver and Verification

## Status

Draft for cross-engineer review. This specification must not be treated as complete
until the three engineer owners agree on the fifth verification check.

The implementation belongs to the `feature/fea-solver-verification` branch.

## Purpose

Implement and verify a three-dimensional linear-elastic finite element analysis
solver for tetrahedral meshes produced by Engineer 1 and inputs produced by
Engineers 1 and 2.

## Scope

### In scope

- Linear static analysis of tetrahedral meshes.
- Isotropic, linear-elastic material behavior.
- Nodal force and displacement boundary conditions.
- NumPy array-based internal data exchange.
- Nodal displacements and element/nodal stress results for plotting.
- The four named verification checks:
  - kinematics
  - compatibility
  - constitutive behavior
  - equilibrium
- A fifth FEA verification check selected jointly by Engineers 1, 2, and 3.
- Focused unit tests for assembly, solution, validation, and verification.

### Out of scope

- Nonlinear materials or geometric nonlinearities.
- Dynamic, modal, thermal, or fluid analysis.
- STL parsing or mesh generation.
- Material or boundary-condition file parsing.
- GUI or plotting implementation.
- Solver interfaces that depend on mesh-library, CAD, or GUI objects.

## Existing repository contracts

Engineer 3 must adapt the existing project objects; it must not move parsing or
mesh generation into the solver.

- `fea.meshing.Mesh` provides ordered node coordinates and four-node tetrahedra.
- `fea.materials.LinearElasticMaterial` provides Young's modulus, Poisson's ratio,
  and density.
- `fea.boundary_conditions.BoundaryConditions` provides grouped point loads and
  displacement constraints.
- Node IDs are contiguous, zero-based integers.
- Tetrahedron node IDs are contiguous mesh IDs in the existing four-node
  tetrahedron representation.
- The run command requires STL source units `m`, `mm`, or `in` and converts mesh
  coordinates to meters before calling the solver. Mesh-generation size values
  remain in the selected source unit.
- Force components use Newtons.
- Prescribed displacement components use meters.
- Each force entry is a total vector divided equally among its unique node IDs.
  Duplicate IDs in one force entry are invalid; separate force entries add.
- No axis is constrained unless explicitly listed by a displacement constraint.

## NumPy runtime contract

All solver calculations and solver public-array fields use NumPy arrays. Existing
dataclass and JSON objects may be accepted at the Python API boundary, but their
values must be converted to the arrays below before assembly.

### Mesh arrays

```python
nodes: numpy.ndarray  # shape (n_nodes, 3), dtype float64, coordinates in meters
tetrahedra: numpy.ndarray  # shape (n_elements, 4), dtype int64
```

Requirements:

- `nodes` must contain at least one node.
- `nodes` must contain only finite values.
- `tetrahedra` must contain at least one element.
- Every index must refer to an existing node.
- No tetrahedron may contain a repeated node ID.
- All element Jacobian determinants must be nonzero.
- Negative, NaN, and infinite values in topology or coordinates are invalid.

Corner-node order is preserved from the mesh. The implementation must use a
consistent determinant convention and must reject inverted elements.

### Material arrays

```python
youngs_modulus: numpy.float64
poisson_ratio: numpy.float64
density: numpy.float64
```

The solver requires:

- finite, positive Young's modulus;
- Poisson's ratio in `(-1, 0.5)`;
- finite, positive density.

Density is retained for result/test metadata and future dynamic work. It is not
used in the linear static equilibrium solve.

### Boundary arrays

```python
force_vector: numpy.ndarray  # shape (3 * n_nodes,), dtype float64
fixed_dofs: numpy.ndarray  # shape (n_fixed,), dtype int64
prescribed_displacements: numpy.ndarray  # shape (n_fixed,), dtype float64
```

Requirements:

- DOF numbering is `[node0_x, node0_y, node0_z, node1_x, ...]`.
- All force entries must be finite.
- Every fixed DOF must be unique and between `0` and `3*n_nodes - 1`.
- Prescribed displacement count must equal fixed DOF count.
- Prescribed displacement values must be finite.
- At least one DOF must remain free.

The boundary module may represent a prescribed component as `None`; such entries
are not added to `fixed_dofs`.

## Public Python API

The initial module shall be `fea/solver.py`. Proposed public entry points:

```python
def assemble_stiffness(
    nodes: numpy.ndarray,
    tetrahedra: numpy.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
) -> numpy.ndarray:
    ...

def solve_linear_elastic(
    nodes: numpy.ndarray,
    tetrahedra: numpy.ndarray,
    youngs_modulus: float,
    poisson_ratio: float,
    force_vector: numpy.ndarray,
    fixed_dofs: numpy.ndarray,
    prescribed_displacements: numpy.ndarray,
) -> "SolverResult":
    ...
```

For convenience, the module may also expose adapters:

```python
def solve_mesh(
    mesh: "Mesh",
    material: "LinearElasticMaterial",
    boundary_conditions: "BoundaryConditions",
) -> "SolverResult":
    ...
```

The convenience adapter must validate node IDs and reject boundary-condition
nodes outside the mesh.

Every public function must raise `ValueError` for invalid array shapes or values,
and `np.linalg.LinAlgError` or a project-specific `SingularStiffnessError` for an
singular free-DOF system. The implementation must not silently return partial
results.

## Element formulation

The solver shall use linear four-node tetrahedral finite elements.

- Displacement field: linear within each tetrahedron.
- Strain-displacement matrix: constant within each element.
- Constitutive law: isotropic 3D elasticity.
- Element stiffness: `B.T @ D @ B * volume`.
- Engineering shear-strain convention: `gamma_xy = 2 * eps_xy`,
  `gamma_yz = 2 * eps_yz`, `gamma_zx = 2 * eps_zx`.
- Element DOF order:
  `[u1x, u1y, u1z, u2x, u2y, u2z, u3x, u3y, u3z, u4x, u4y, u4z]`.

The stress and strain component order shall be:

```text
[xx, yy, zz, xy, yz, zx]
```

The implementation must use a stiffness representation suitable for practical
Gmsh-generated meshes. The public API shall remain independent of that storage
choice.

## Constitutive model

For engineering shear-strain Voigt order, the isotropic elasticity matrix is:

```text
D = lambda_I + 2*mu:

xx: [lambda+2mu, lambda, lambda, 0, 0, 0]
yy: [lambda, lambda+2mu, lambda, 0, 0, 0]
zz: [lambda, lambda, lambda+2mu, 0, 0, 0]
xy: [0, 0, 0, mu, 0, 0]
yz: [0, 0, 0, 0, mu, 0]
zx: [0, 0, 0, 0, 0, mu]
```

where `mu = E / (2*(1+nu))` and `lambda = E*nu / ((1+nu)*(1-2*nu))`.

## Solver result

The result object shall expose NumPy arrays:

```python
@dataclass(frozen=True)
class SolverResult:
    displacements: numpy.ndarray
    element_stresses: numpy.ndarray
    element_strains: numpy.ndarray
    nodal_stresses: numpy.ndarray
    reaction_forces: numpy.ndarray
```

Shapes:

- `displacements`: `(n_nodes, 3)`, meters.
- `element_stresses`: `(n_elements, 6)`, in Pascals only if force and length inputs
  use the agreed SI system (meters and Newtons).
- `element_strains`: `(n_elements, 6)`, dimensionless engineering strain.
- `nodal_stresses`: `(n_nodes, 6)`, averaged from connected elements using the
  team-approved averaging method.
- `reaction_forces`: `(n_nodes, 3)`, in Newtons.

Nodal stress averaging shall be agreed by the team before implementation.
The implementation must document and use one deterministic method, with volume-
weighted averaging as the proposed default.

The run archive shall store meter-normalized `nodes_m`, `tetrahedra`, the five
`SolverResult` arrays, nodal Von Mises stress, and a JSON-encoded scalar
`metadata_json`. Metadata includes format version, source STL unit and scale,
material properties, array units, and stress component order. The agreed archive
key and shape table is in `MESH_FORMAT.md`.

For plotting, nodal Von Mises stress shall be a required derived convenience
method or property:

```python
def nodal_von_mises(stress: numpy.ndarray) -> numpy.ndarray
```

This returns `(n_nodes,)`. Plotting code must not recompute constitutive behavior.

## Load and displacement solution

The solver shall:

1. assemble the global stiffness matrix;
2. reject disconnected or insufficiently constrained rigid-body motion when the
   free-DOF system is singular;
3. partition free and fixed DOFs;
4. apply prescribed displacements to the fixed DOF vector;
5. solve for free displacements;
6. fill prescribed displacement values into the result;
7. calculate global reaction forces;
8. calculate element strains and stresses;
9. average nodal stress results with the team-approved method. Volume-weighted
   averaging is the proposed default;
10. return all arrays only after every shape and finite-value check passes.

The prescribed-displacement term shall be included in the free-DOF load equation:

```text
K_ff * u_f = f_f - K_fc * u_c
```

Reaction forces shall be calculated as:

```text
R = K @ u - f
```

This quantity is reported at all nodes and may include approximately zero values
away from constrained DOFs.

## Verification requirements

A verification implementation shall expose results or diagnostics that can be
asserted independently in tests.

### 1. Kinematics

Verify nodal rigid-body and prescribed-motion behavior:

- rigid-body translations produce zero strain and stress;
- prescribed translations produce exact displacement values at constrained DOFs;
- small rigid-body rotation produces a kinematically valid deformation field.

The test tolerance shall be recorded as a configuration or calculated using
`numpy.allclose` defaults unless a test defines a stricter threshold.

### 2. Compatibility

Verify that assembled element strains and displacement derivatives are consistent:

- a constant displacement gradient produces matching nodal and element strains;
- shared-node displacement continuity is preserved;
- no element contains an invalid negative or zero volume.

### 3. Constitutive behavior

Verify isotropic linear elasticity:

- a uniaxial tensile strain gives the expected axial and transverse stresses;
- pure shear gives the expected engineering-shear stress;
- hydrostatic strain gives the expected isotropic stress;
- the elasticity matrix is symmetric.

### 4. Equilibrium

Verify force and reaction balance:

- `R = K @ u - f`;
- sum of applied forces plus fixed-node reactions is zero within tolerance;
- moment equilibrium is verified for at least one loaded, fully constrained example;
- no reaction is returned for a free DOF unless the free-DOF solve left an
  expected numerical residual.

### 5. Fifth check

**Team decision: linear patch test.**

The Engineers 1, 2, and 3 representatives agreed on an affine-displacement
patch test because it provides a deterministic analytical expected result and
validates tetrahedral geometry, strain-displacement assembly, constitutive
stress calculation, prescribed nodal displacement handling, and nodal stress
averaging in the sparse solve path.

The implementation shall expose `verify_linear_patch_test()`. Given a tetrahedral
mesh, material properties, a `3 x 3` affine displacement gradient, and an optional
`3`-component displacement offset:

- calculate the analytical displacement as `u = nodes @ gradient.T + offset`;
- prescribe every nodal displacement;
- solve with zero external force;
- compare element strains against the engineering-strain form of the gradient;
- compare element stresses and nodal stresses against `D @ expected_strain`;
- return the pass/failure result and maximum element-strain, element-stress, and
  nodal-stress errors.

The default pass tolerances are `rtol=1e-10` and `atol=1e-10`.

## Validation and error handling

The implementation shall:

- reject ragged, multidimensional, booleans-as-numbers, and wrong-dtype NumPy inputs;
- reject nonfinite mesh, material, force, displacement, and result values;
- reject arrays with incorrect shape before indexing;
- reject repeated fixed DOFs;
- reject node IDs outside the mesh in the convenience adapter;
- reject force/displacement entries that have a node ID outside the mesh;
- reject duplicate node IDs within one force entry;
- distribute each force entry's total vector equally over its unique node IDs;
- distinguish a singular stiffness matrix from a numerical solve failure;
- never mutate input arrays;
- avoid silent clipping or unrequested renormalization of results.

JSON and dataclass validation remain the responsibility of their existing modules.

## Testing

Add focused tests to `tests/test_solver.py` and optionally `tests/test_verification.py`.

Minimum cases:

- one tetrahedron with all nodes fixed except one prescribed displacement.
- rigid-body translation of a fully constrained mesh.
- uniaxial tensile solution with known stress and displacement.
- cantilever or beam case once the team selects the fifth check or benchmark.
- point-load reaction balance.
- disconnected or under-constrained singular stiffness.
- inverted or degenerate tetrahedron rejection.
- invalid node, fixed-DOF, force, displacement, shape, and nonfinite inputs.
- exact preserved prescribed displacement values.
- symmetric stiffness matrix.
- equilibrium residual below the test tolerance.
- compatibility of element strains with a constant displacement gradient.

Tests shall use `python -m unittest discover -s tests -v`.

## Acceptance criteria

Engineer 3's first implementation is complete when:

1. A solver can assemble a stiffness matrix for a valid tetrahedral mesh.
2. The solver can apply point loads and prescribed displacements.
3. The solver returns all fields in `SolverResult`.
4. Displacement and reaction force equilibrium pass focused tests.
5. The four agreed named verification categories have passing tests.
6. The fifth verification check is either approved and tested by the team or
   clearly retained as an unresolved blocker.
7. The public API uses NumPy arrays and is independent of plotting and GUI code.
8. The relevant test suite passes before a pull request is opened.

## Open decisions requiring team agreement

1. The fifth FEA verification check.
2. Nodal stress averaging method.
3. Canonical stress units and unit metadata in `SolverResult`.
4. The final public solve entry point: `solve_linear_elastic()` or
   `solve_mesh()` as the primary convenience API.
5. Whether reaction forces are stored for every node or only constrained nodes.

These decisions are coordination dependencies, not reasons to invent or silently
select an implementation that the other engineers will need to adapt later.
