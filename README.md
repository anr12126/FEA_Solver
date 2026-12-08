# FEA Solver

FEA Solver is a Python project for performing finite element analysis on STL-based
objects. The implementation is being developed across three engineer-owned areas:

- mesh generation and result plots
- material and boundary-condition inputs
- solver implementation and verification

This README documents the work completed by **Engineer 2** and the desktop FEA
workflow.

## Engineer 2 implementation

Engineer 2 owns material selection and file-based boundary conditions. The code
is separated into two modules so that solver, CLI, and GUI code can use each part
independently:

- `fea/materials.py` — linear-elastic material definitions
- `fea/boundary_conditions.py` — force and displacement data and JSON loading
- `fea/__init__.py` — convenient public exports

### Material selection

`LinearElasticMaterial` is an immutable dataclass with these fields:

| Field | Meaning | Units |
| --- | --- | --- |
| `name` | Material name | Text |
| `youngs_modulus` | Stiffness of the material | Pascals (Pa) |
| `poisson_ratio` | Ratio of transverse to axial strain | Dimensionless |
| `density` | Optional mass per unit volume | kg/m³ |

Two built-in materials are currently available:

- Steel: `200e9` Pa Young's modulus, `0.3` Poisson's ratio, `7850 kg/m³` density
- Aluminum: `69e9` Pa Young's modulus, `0.33` Poisson's ratio, `2700 kg/m³` density

Material lookup is case-insensitive and ignores surrounding whitespace:

```python
from fea import get_material, list_materials

print(list_materials())
# ("aluminum", "steel")

steel = get_material(" Steel ")
print(steel.youngs_modulus)  # 200e9
```

Creating a material with an empty name, a non-finite or non-positive Young's
modulus or density, or a Poisson's ratio outside `(-1, 0.5)` raises `ValueError`.
Unknown material names also raise `ValueError` and include the available material
names in the message.
Custom materials may omit density for the current static solver, which only uses
Young's modulus and Poisson's ratio.

### Boundary conditions

Boundary-condition objects are immutable dataclasses:

- `PointLoad` applies force components to one or more mesh node IDs.
- `DisplacementConstraint` fixes selected displacement components on one or more
  mesh node IDs.
- `BoundaryConditions` groups all loads and constraints together.

Node IDs are non-negative, zero-based mesh indices. Repeated IDs within a force
entry are invalid. Force components must be finite numbers. Under the agreed
contract, each force entry represents a **total** vector in newtons, divided
equally among its listed unique node IDs; separate entries add together.
Displacement components are in meters; an omitted or `null` axis is
unconstrained. A displacement entry must constrain at least one axis.

The loader rejects repeated node IDs within one force entry. `solve_mesh()`
divides each entry's total vector equally across its unique node IDs; separate
entries add their contributions.

The public API is:

```python
from fea import load_boundary_conditions

boundary_conditions = load_boundary_conditions("boundary_conditions.json")

for load in boundary_conditions.forces:
    print(load.node_ids, load.components)

for constraint in boundary_conditions.displacements:
    print(constraint.node_ids, constraint.components)
```

The first element of a component tuple is the `x` axis, the second is `y`, and the
third is `z`.

### Boundary-condition JSON format

The loader accepts a top-level JSON object. Both arrays are optional and default to
an empty list.

```json
{
  "forces": [
    {
      "node_ids": [10, 11],
      "components": {
        "x": 0,
        "y": -100.0,
        "z": 0
      }
    }
  ],
  "displacements": [
    {
      "node_ids": [0],
      "components": {
        "x": 0.0,
        "y": null,
        "z": null
      }
    }
  ]
}
```

Expected units are:

- force components in newtons (`N`)
- displacement components in meters (`m`)
- node IDs as zero-based integers from the mesh representation

### Preparing boundary-condition inputs

1. Generate a project mesh JSON using the mesh-generation API or CLI documented
   below, with the same STL and mesh size you plan to use for the numerical run.
2. Inspect the JSON `nodes` array to find the nodes where loads or displacements
   apply. A node record's `id` is the value to use in `node_ids`; `x`, `y`, and
   `z` give its coordinates. IDs start at zero and are contiguous. For example,
   a record with `"id": 10` is referenced as `"node_ids": [10]`.
3. If selecting nodes in a mesh viewer, use its mesh-node IDs and verify them
   against the generated mesh file. Do not use STL vertex IDs or tetrahedron IDs.
4. Save the conditions in the JSON format below, then load them with
   `load_boundary_conditions("boundary_conditions.json")`.

The force values are totals for each entry, in newtons, and are divided equally
among that entry's unique node IDs. Reuse an ID in a separate entry when those
loads should add. Displacement values are in meters; an omitted or `null` axis is
unconstrained.

Each force entry above applies half of its total vector to node 10 and half to
node 11. Do not repeat a node ID within one entry. Use separate force entries
when the loads should be added independently.

The loader validates the file structure and values. It rejects malformed JSON,
non-object top-level data, non-list sections, missing force axes, unknown axes,
invalid or repeated node IDs within a force entry, booleans used as numbers,
infinite values, and displacement constraints that constrain no axis.

The CLI runner generates the mesh when it starts the analysis. The desktop GUI
instead reuses the already previewed mesh for its analysis.

Keeping boundary-condition parsing separate from the solver allows the GUI or
another file format to create the same dataclass objects before they reach solver
code.

## Coordinate contract

Engineer 2 uses this coordinate convention:

- node IDs are zero-based mesh indices
- force vectors are total `(x, y, z)` loads in newtons, divided equally over the
  unique nodes in that entry
- displacement values are `(x, y, z)` in meters
- omitted or `None` components mean “do not constrain this displacement axis”

The numerical runner requires source STL units `m`, `mm`, or `in`; mesh-size is
specified in those source units, and coordinates are converted to meters before
solving.

## Running the tests

The project uses Python's standard-library `unittest` runner, so no third-party
test dependency is required:

```bash
python3 -m unittest discover -s tests -v
```

Engineer 2's tests verify:

- steel and aluminum properties
- case-insensitive material lookup
- unknown-material error messages
- loading force and displacement records
- empty boundary-condition files
- missing force components
- repeated node IDs within one force entry
- repeated IDs across distinct force entries
- source-unit conversion, runner orchestration, and result archive contents
- command-line unit and option validation
- malformed JSON

## Engineer 1 mesh generation

Engineer 1 owns STL meshing and mesh-file output. The implementation keeps Gmsh
logic in `fea/meshing.py`, while `mesh_cli.py` provides the command-line interface.
The desktop GUI calls `generate_mesh()` to preview the STL, then passes that
existing mesh to `run_mesh_analysis()` so analysis does not remesh the model.

Install the mesh dependency:

```bash
python -m pip install -r requirements.txt
```

Generate a mesh by typing the STL filename at the prompt:

```bash
python mesh_cli.py
```

Or pass an STL filename directly:

```bash
python mesh_cli.py Simple_Beam.STL --mesh-size 50
```

By default, the output is `<STL stem>_mesh.json`. Use `-o` or `--output` to select
another output path. The complete JSON contract is documented in `MESH_FORMAT.md`.

## Run a numerical analysis

The numerical runner requires the STL source unit, one of the built-in materials,
and a boundary-condition JSON file. `--mesh-size` uses the selected source unit;
the runner converts generated coordinates to meters before solving.

```bash
python run_cli.py Simple_Beam.STL \
  --unit mm \
  --mesh-size 100 \
  --material steel \
  --boundary-conditions examples/simple_beam_smoke_boundary_conditions.json \
  --output outputs/Simple_Beam_smoke_results.npz
```

`--output` is optional; the default is `<STL stem>_results.npz`. The output is a
self-contained archive with normalized geometry, all `SolverResult` arrays,
nodal Von Mises stress, and JSON metadata. Use the same STL and mesh-size when
inspecting mesh node IDs for the boundary-condition file.

For a pipeline smoke test on `Simple_Beam.STL`, use
`examples/simple_beam_smoke_boundary_conditions.json` with `--mesh-size 100`.
Its node IDs and simple 1 N load/three-node support are specific to that mesh
setup; do not treat these arbitrary constraints as a validated engineering
analysis.

To create plots from the smoke-test result:

```bash
python plot_results.py outputs/Simple_Beam_smoke_results.npz \
  --output-directory outputs/plots
```

The PNG files are written to `outputs/plots/`.

## Plot solver results

Plot color fields from a self-contained result `.npz` archive:

```bash
python plot_results.py result.npz --output-directory plots
```

This writes `result_stress.png` and `result_deformation.png`. The plotter reads
`nodes_m`, `tetrahedra`, `displacements`, and `nodal_von_mises`; it does not
re-run or recalculate the solver.

## Desktop GUI

Install the requirements and launch from the repository root:

```bash
./.venv/bin/python run_gui.py
```

`Simple_Beam.STL` is preselected on startup; meshing begins only when you
choose **Generate preview mesh**. The STL file picker opens at the workspace
root.

Press **Ctrl+C** in the launching terminal to stop the application. Status and
error messages in the controls panel can be selected and copied.
Click **Cancel** while a preview is being generated to stop that mesh operation.
Numeric entry boxes omit insignificant trailing zeros.

The GUI selects an STL, length unit, and mesh size, then generates a tetrahedral
preview. Click a triangle to select a connected coplanar patch as a fully fixed
support; while choosing the support, hover to highlight the candidate patch.
Add signed normal pressure to selected planar patches or X/Y/Z point forces at
picked mesh nodes. Choose aluminum, steel, or a custom material
(Young's modulus and Poisson's ratio), then run the linear-static analysis.
Pressure, point-load, and applied-load controls are in separate sections. A
signed pressure arrow previews on the selected patch as its magnitude or unit
changes, and becomes an applied load only when **Add normal pressure** is
clicked. A point-force arrow also previews its direction at the selected node
before you add it.
Preset selection fills Young's modulus and Poisson's ratio; editing either
property switches the material to custom. Changing modulus units preserves its
physical value.
The workspace opens in a dark neumorphic palette with a persistent status bar
and dedicated 3D viewport. Use the **Light mode** toggle in the header to switch
the workspace and 3D viewport to the light palette.
An XYZ orientation triad with theme-contrasting labels is shown in the viewer.
Point forces and signed pressure loads are drawn as arrows on both the preview
and deformed meshes; pressure arrows follow the selected patch's outward normal
for positive values and reverse for negative values.

The solver runs in the background and keeps the result in memory for viewing.
Nothing is written to disk until you click **Save results...** and choose an
`.npz` destination. The viewer displays the deformed tetrahedral mesh colored
by displacement magnitude; adjust **Display exaggeration** to change the visual
displacement scale. A compact, theme-contrasted viewer label reports the current
scale.
Positive pressure follows the selected surface's outward normal and negative
pressure reverses it. Load arrows are offset outside the local boundary surface
so inward-pointing arrows end just clear of the part rather than passing through
it. Pressure and force values can be entered in the displayed unit selectors.

The GUI is organized by responsibility: `fea/gui.py` coordinates the workflow,
`fea/gui_model.py` translates UI inputs into solver data, `fea/gui_viewer.py`
owns PyVista geometry and rendering, `fea/gui_theme.py` defines workspace
palettes, and `fea/gui_workers.py` runs background tasks. The reusable
`SurfaceRegionSelector` in `fea/surface_selection.py` prepares boundary
geometry and adjacency once for repeated planar-patch selection.

## Engineer 3 solver specification

The NumPy-based solver and verification contract is documented in
[`docs/specs/engineer-3-solver.md`](docs/specs/engineer-3-solver.md).
The fifth verification check is a linear affine-displacement patch test.

## Engineer 3 solver implementation

The `fea.solver` module provides linear tetrahedral stiffness assembly,
prescribed-displacement solving, element/nodal stresses, reaction forces,
nodal Von Mises stress, and `solve_mesh()` for the existing mesh, material, and
boundary-condition objects.

`verify_linear_patch_test()` provides the fifth FEA verification: it prescribes
an affine nodal displacement field and compares element strains, element stresses,
and nodal stresses against analytical results with default `1e-10` tolerances.

Solver solves use SciPy sparse CSR stiffness assembly and sparse LU factorization,
while `assemble_stiffness()` retains the dense NumPy API for compatibility and
testing. Force entries passed through `solve_mesh()` are split equally among their
unique node IDs; separate force entries add their contributions.

## Agreed numerical result format

The runner saves a self-contained `.npz` archive containing `nodes_m`,
`tetrahedra`, all five `SolverResult` arrays, `nodal_von_mises`, and a
`metadata_json` scalar. Metadata records the format version, source STL unit and
conversion scale, mesh-size and its unit, material properties, array units, and
stress component order `[xx, yy, zz, xy, yz, zx]`.

## Repository status

Engineer 2's material and boundary-condition foundation is on `main`; the
numerical runner is implemented on the Engineer 2 feature branch. Mesh generation,
plotting, and sparse solver support are also implemented. The fifth verification
check remains blocked on team agreement. A bounded manual run through meshing,
solving, NPZ writing, and both plots succeeded for `Simple_Beam.STL`; arbitrary
STL geometries still require separate validation.
