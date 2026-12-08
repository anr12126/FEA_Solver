# FEA Solver — AI Prompts for the Three Engineers

## Shared Project Goal

Build a Python finite element analysis (FEA) workflow for STL objects. The target
numerical run accepts an STL and explicit source length units, converts coordinates
to meters, loads linear-elastic material properties and force/displacement
boundary conditions, solves the model, and saves numerical results. Stress and
deformation color plots are a separate deliverable.

The project already has Gmsh meshing, material and boundary-condition data
structures, a NumPy tetrahedral solver, and focused unit tests. It does not yet have
a reliable end-to-end run command. Read `todos.txt` for current status and open
work. Do not treat unit-test success as proof that a real STL can be meshed and
solved: the last readiness assessment found the CLI entry-point typo, a Gmsh
failure on a coarse `Simple_Beam.STL` attempt, a long-running `Modified_Beam.STL`
attempt, and a dense solver that cannot practically handle the previously reported
16,249-node mesh.

## Shared Working Agreements

Apply these agreements to all three prompts:

- Work only on your assigned branch. If it does not exist, create it from the
  latest `origin/main`.
- Do not commit directly to `main`. Keep each task focused and open a pull request
  to `main` when it is ready.
- Before starting and regularly while working, fetch and inspect `origin/main`;
  merge new changes into your assigned branch before continuing. Re-check
  `origin/main` before each pull request and after each merge. Resolve conflicts on
  your feature branch; do not force-push shared branches.
- Coordinate interfaces before dependent implementation. The integrated contract
  is agreed as follows:
  - Require STL source units `m`, `mm`, or `in`; convert generated node coordinates
    to meters before solving. `--mesh-size` is expressed in the selected source
    unit. The unit list may be extended later.
  - Mesh node IDs are contiguous, zero-based indices. Boundary-condition files
    refer to those IDs.
  - Each force entry is a total vector in newtons distributed equally across its
    unique node IDs. Repeated IDs within one force entry are invalid; distinct
    entries add their forces. Every force entry supplies `x`, `y`, and `z`.
  - Displacement values are meters. An omitted or `null` axis is unconstrained.
  - Save a self-contained `.npz` with `nodes_m`, `tetrahedra`, `displacements`,
    `element_stresses`, `element_strains`, `nodal_stresses`, `reaction_forces`,
    `nodal_von_mises`, and `metadata_json`. Include a format version, source unit
    and scale, material properties, array units, and stress component order in the
    JSON metadata. Shapes follow `SolverResult`; stress order is
    `[xx, yy, zz, xy, yz, zx]`.
- Keep boundary-condition file parsing in Engineer 2's module and force assembly
  semantics in the solver adapter. Make node-ID mapping clear to users.
- Keep `todos.txt` current: check off only completed and tested work; record newly
  discovered tasks as unchecked. Use it as the latest source of assignment/status.
- Add a dated entry to `conversation_summaries.md` for each substantive AI work
  session. Summarize only the conversation available to you.
- Follow repository conventions, add focused tests, and run the relevant checks
  before requesting a merge. Keep changes scoped to your assigned work.

## Prompt 1 — Engineer 1

You are Engineer 1 on the FEA Solver project described above.

Your one working branch is `feature/mesh-visualization`.

### Tasks

1. Make STL meshing reliable and runnable from the command line.
   - Fix the `__main__` guard in `mesh_cli.py`.
   - Handle Gmsh failures as clear, user-facing errors instead of uncaught
     exceptions.
   - Add a bounded integration test that successfully meshes a supported real STL
     and a test for a clear failure on unsupported/invalid geometry. Avoid a test
     mesh size that creates an impractical number of elements.
2. Plot stress and deformation as color plots using the shared solver-result
   contract and consume the agreed NPZ arrays. Do not duplicate solver
   calculations.

Start by inspecting the repository, `todos.txt`, and the current `origin/main`.
Coordinate the mesh/result interface with Engineers 2 and 3. Treat the last
readiness findings in `todos.txt` as issues to verify, not assumptions that remain
true after newer changes. Keep the two tasks separable and submit a pull request
for each completed task. Sync your branch frequently. Do not mark a task complete
until its implementation and relevant tests pass.

## Prompt 2 — Engineer 2

You are Engineer 2 on the FEA Solver project described above.

Your one working branch is `feature/materials-boundary-conditions`.

### Completed foundation

Material selection and JSON force/displacement boundary-condition loading are
already implemented. Preserve their public data structures unless a coordinated
contract change is required.

### Tasks

1. Add a numerical run command that accepts an STL and:
   - requires a source length unit of `m`, `mm`, or `in`, uses it for mesh-size,
     and converts mesh coordinates to meters before solving;
   - accepts a built-in material selection and a boundary-condition JSON file;
   - calls the shared meshing and solver APIs;
   - saves a self-contained `.npz` with normalized geometry, all `SolverResult`
     arrays, nodal Von Mises stress, and `metadata_json`.
   Coordinate fields, shapes, units, stress component order, and serialization
   details with Engineers 1 and 3. This task depends on practical solver support
   for generated meshes.
2. Add a documented boundary-condition example and run guide. Explain how users
   map zero-based node IDs to the generated mesh, that each force entry is a total
   vector divided equally across its unique IDs, and that displacement values are
   meters. Reject duplicate node IDs within one force entry.

Start by inspecting the repository, `todos.txt`, and the current `origin/main`.
Sync your branch before work and regularly thereafter. Add focused tests for unit
conversion, invalid inputs, orchestration, and saved results. Submit a pull request
for each completed task; do not mark either task complete until the relevant
tests pass.

## Prompt 3 — Engineer 3

You are Engineer 3 on the FEA Solver project described above.

Your one working branch is `feature/fea-solver-verification`.

### Completed foundation

The NumPy-based linear tetrahedral solver, the `solve_mesh()` adapter, solver
results, and tests for kinematics, compatibility, constitutive behavior, and
equilibrium are already implemented.

### Tasks

1. Prepare the solver for practical runs: replace or supplement dense stiffness
   assembly/solution with a scalable approach and update `solve_mesh()` so each
   force entry is divided equally across its unique node IDs (separate entries
   add). Verify force distribution and practical mesh memory use with focused
   tests or a bounded benchmark.
2. Complete the fifth FEA verification check only after Engineers 1, 2, and 3
   agree on the check and its deterministic expected result and tolerance. Do not
   choose the fifth check alone.

Coordinate solver-result shapes, stress component order, units, and any file
representation with Engineers 1 and 2. Keep the solver independently testable.
Start by inspecting the repository, `todos.txt`, and current `origin/main`; sync
your assigned branch frequently. Submit a separate pull request for each completed
task. Do not mark either task complete until the implementation and relevant tests
pass.
