# FEA Solver

This project turns STL geometry into tetrahedral meshes, applies linear-elastic material properties and loads, solves the model, and provides visualization and result export. Use the desktop GUI for interactive model setup and inspection, or the command-line tools for meshing, static analysis, and plotting.

## Features

- **STL-to-tetrahedral meshing**: Uses Gmsh to mesh binary or ASCII STL files into linear 4-node tetrahedral elements (`m`, `mm`, or `in` source units converted to meters before solving).
- **Desktop GUI**: Preview STL geometry (`+Y` up by default) with an interactive Fusion-inspired **ViewCube + XYZ triad** overlay (drag the cube to orbit, click faces/edges/corners or **Home (Iso)** to snap to orthogonal, dimetric, or isometric views), mesh in a cancellable background process, pick planar or gently curved fixed supports (with compact green anchor symbols) and pressure patches or boundary point-load nodes with live hover highlights, measure distances between mesh nodes in the selected STL length unit, and inspect node or element displacement/stress values in a clearable comparison table. Input controls scroll the sidebar without changing values under the pointer, and unfinished load-arrow previews disappear when their editor loses focus. Switch between displacement (`m`), Von Mises stress (`MPa`), shear force (`N`), and bending moment (`N*m`) on the deformed mesh, choose between **Dark mode** (default), **Light mode**, and additional light/dark color themes (`Sage`, `Lavender`, `Sky`, `Midnight Plum`, `Forest Moss`, `Deep Ocean`) from the header **Theme** dropdown, and export `.npz` results.
- **Sparse linear-elastic solver**: SciPy CSR stiffness assembly and sparse LU solve returning nodal displacements, element strains/stresses, volume-weighted nodal stresses, reaction forces, and nodal Von Mises stress.
- **Transient response**: The GUI can optionally solve a suddenly applied, held load over time, animate and scrub the computed displacement frames, and report how closely the settled displacement matches the static solution.
- **CLI pipeline**: Standalone commands for meshing ([`mesh_cli.py`](mesh_cli.py)), solving ([`run_cli.py`](run_cli.py)), and rendering static 3D plots ([`plot_results.py`](plot_results.py)).

## Analysis Methods

Both methods use the same linear-elastic tetrahedral model, material properties, and boundary conditions. The GUI offers both methods; the current command-line analysis tool runs the linear-static method.

### Linear static

The default method uses the element linear-elastic constitutive relation to assemble the global stiffness matrix, then solves `K u = f` once for the applied loads and fixed displacements. It assumes small deformations and returns one equilibrium displacement field with element strain/stress, nodal stress, and reaction forces. It does not model inertia or the time history of the load.

### Time-stepping transient

The GUI's optional time-stepping method solves the global dynamic equilibrium, `M a + C v + K u = f(t)`, at successive time steps. All elements contribute to the global system at each step; the solver does not advance isolated elements one at a time. It starts from rest and applies the configured force and pressure loads as a step load that is then held constant. The solver uses lumped tetrahedral mass computed from material density, Newmark average-acceleration integration, and mass-proportional damping. Its exploratory defaults are a damping ratio of 0.7 at the estimated first natural frequency, 120 steps per first-mode period, and a duration of five decay exponents.

The GUI can play or scrub the resulting displacement history and reports the final-frame relative displacement difference from the static solution over free degrees of freedom; errors up to 2% are reported as matching. Transient visualization and archives provide displacement history, not time-varying stress, shear, or bending results; those fields and probing are disabled for transient results. Built-in steel and aluminum materials include density; a custom material needs a positive density. Nonlinear constitutive behavior, physical contact, and user-defined load histories are not supported.

## Installation

Use Python 3.12 (the version used for project validation) and install dependencies from [`requirements.txt`](requirements.txt). Run these commands from the repository root. No environment activation is required.

### Windows (PowerShell)

Install Python 3.12 with the Python Launcher, then run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### macOS (Terminal)

Install Python 3.12 (for example, from python.org or Homebrew), then run:

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt
```

Core dependencies: `gmsh`, `numpy`, `scipy`, `matplotlib`, `pyvista`, `pyvistaqt`, and `PySide6-Essentials`.

## Desktop GUI

Launch the workbench from the repository root:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe run_gui.py
```

**macOS (Terminal)**

```bash
./.venv/bin/python run_gui.py
```

Press **Ctrl+C** in the launching terminal to exit.

### GUI Workflow

1. **Model & Meshing**: [`Simple_Beam.STL`](Simple_Beam.STL) is preselected and displayed in the 3D viewer (`+Y` up). Choose the STL source length unit (`mm`, `m`, or `in`) and maximum mesh size (in source units), then click **Generate preview mesh** (click **Cancel** to abort meshing). After meshing, use **Measure distance** to pick two mesh nodes (with hover node highlighting; the distance uses the selected STL length unit), and click **Remove line** to clear the drawn measurement line and markers.
2. **Material**: Select `aluminum` ($E = 69\text{ GPa}$, $\nu = 0.33$), `steel` ($E = 200\text{ GPa}$, $\nu = 0.3$), or `custom`. Editing Young's modulus (`GPa`, `MPa`, `Pa`, `psi`, `ksi`) or Poisson's ratio switches presets to `custom`; changing modulus units preserves the physical value.
3. **Fixed Support**: Check which axes (`X`, `Y`, `Z`) to constrain, click **Add fixed surface**, hover to highlight a connected planar or gently curved surface, and click to add the fixture. Multiple fixed surfaces are supported, and green anchor symbols confirm each locked support. Select an entry in the **Fixed support** list to **Edit selected** (change constrained axes or re-pick its surface) or **Remove selected**.
4. **Loads**:
   - **Pressure load**: Click **Pick pressure surface**, hover/click a planar or gently curved patch, choose **Direction** (**Normal to surface** or **X/Y/Z axis**), enter a signed pressure (`MPa`, `kPa`, `Pa`, `psi` — positive follows the outward normal or positive axis, negative reverses it), preview the arrows, and add the load. Select an entry in the **Pressure load** list below (or double-click it) to **Edit selected** (update direction, magnitude, unit, or surface) or **Remove selected**.
   - **Point load**: Click **Pick point-load node**, hover/click a boundary node, enter X/Y/Z components (`N`, `kN`, `lbf`), preview the arrow, and click **Add point force**. Select an entry in the **Point load** list below (or double-click it) to **Edit selected** (update components, unit, or node) or **Remove selected**.
   - Click **Reset all loads & fixtures** to clear all applied forces, pressures, fixed supports, and pending picks at once while keeping the generated mesh.
5. **Solve & Inspect**: **Run analysis** enables once a mesh, fixed support, and at least one load exist. Choose **Linear static** (the default) or **Time-stepping**. Time-stepping applies the configured force and pressure loads as a step at the start of the run and holds them constant. The built-in steel and aluminum materials include density; a custom material requires a positive density for time-stepping. The transient solver uses lumped tetrahedral mass and Newmark average-acceleration integration, with model-scaled defaults: 0.7 damping ratio at the first natural frequency, 120 steps per first-mode period, and a duration of five decay exponents. These defaults provide an exploratory animation, not a user-configurable transient test setup. Nonlinear materials, physical contact, and other load histories are not supported.
   - In time-stepping mode, the **Play** button and slider animate or scrub the displacement history. Transient visualization shows displacement only; other result fields and probes are disabled. The status reports the relative difference between the last transient frame and the static result; a difference of at most 2% is reported as matching.
   - For static results, switch **Color field** between **Displacement (m)**, **Von Mises stress (MPa)**, **Shear force (N)**, **Bending moment (N*m)**, and **None (loads & fixtures)** (the undeformed model with only its applied loads and fixtures).
   - Adjust **Display exaggeration** (auto-scaled to 10% of model size, including values below `1x` for large deflections; disabled in **None (loads & fixtures)** view).
   - For static results, choose **Node** or **Element** and a stress unit (`MPa`, `kPa`, `Pa`, `psi`), then click **Probe results** to inspect displacement and stress together. Hovering over nodes highlights the target and displays a readout card with Von Mises stress and displacement over the cursor; clicking records both in the full-width, theme-matched **Probed Results** table below the 3D viewport.
   - Click **Save raw data...** to write a self-contained `.npz` archive or **Save PNG...** to export the current 3D viewport as a PNG image.

## Command-Line Usage

### 1. Run an End-to-End Analysis

[`run_cli.py`](run_cli.py) meshes an STL, normalizes coordinates to meters, applies material and boundary-condition JSON inputs, solves, and writes an `.npz` archive:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe run_cli.py Simple_Beam.STL --unit mm --mesh-size 100 --material steel --boundary-conditions examples\simple_beam_smoke_boundary_conditions.json --output outputs\Simple_Beam_smoke_results.npz
```

**macOS (Terminal)**

```bash
./.venv/bin/python run_cli.py Simple_Beam.STL \
  --unit mm \
  --mesh-size 100 \
  --material steel \
  --boundary-conditions examples/simple_beam_smoke_boundary_conditions.json \
  --output outputs/Simple_Beam_smoke_results.npz
```

Required options:
- `--unit {m,mm,in}` — explicit length unit of the input STL (`--mesh-size` uses this same unit).
- `--material {aluminum,steel}` — built-in linear-elastic material.
- `--boundary-conditions JSON` — path to the boundary-condition file.

Optional flags: `--mesh-size FLOAT`, `-o / --output PATH` (defaults to `<STL stem>_results.npz`).

> [!NOTE]
> [`examples/simple_beam_smoke_boundary_conditions.json`](examples/simple_beam_smoke_boundary_conditions.json) is a pipeline smoke test matched to `Simple_Beam.STL` at `--mesh-size 100` (1 N point load, 3 constrained nodes), not a validated engineering load case.

### 2. Generate and Inspect a Mesh File

To inspect zero-based mesh node IDs before authoring a boundary-condition JSON file, generate the mesh JSON with the same STL and `--mesh-size` you will pass to `run_cli.py`:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe mesh_cli.py Simple_Beam.STL --mesh-size 100
```

**macOS (Terminal)**

```bash
./.venv/bin/python mesh_cli.py Simple_Beam.STL --mesh-size 100
```

This writes `Simple_Beam_mesh.json` (override with `-o / --output`). See [`MESH_FORMAT.md`](MESH_FORMAT.md) for the JSON schema.

### 3. Plot Saved Results

Generate PNG color plots (`<stem>_stress.png` and `<stem>_deformation.png`) directly from a saved `.npz` archive without re-running the solver:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe plot_results.py outputs\Simple_Beam_smoke_results.npz --output-directory outputs\plots
```

**macOS (Terminal)**

```bash
./.venv/bin/python plot_results.py outputs/Simple_Beam_smoke_results.npz \
  --output-directory outputs/plots
```

Pass `--show` to open interactive Matplotlib windows.

## Boundary-Condition JSON Contract

Boundary-condition files contain optional `forces` and `displacements` arrays referencing contiguous zero-based mesh node IDs:

```json
{
  "forces": [
    {
      "node_ids": [10, 11],
      "components": {"x": 0.0, "y": -100.0, "z": 0.0}
    }
  ],
  "displacements": [
    {
      "node_ids": [0],
      "components": {"x": 0.0, "y": null, "z": null}
    }
  ]
}
```

- **Forces (`N`)**: Each entry specifies a **total** `(x, y, z)` vector divided equally across its unique `node_ids`. All three axes (`x`, `y`, `z`) are required; duplicate node IDs within one entry are rejected; separate entries targeting the same node add together.
- **Displacements (`m`)**: Omitted or `null` axes are unconstrained; each entry must constrain at least one axis.
- **Node IDs**: Must match zero-based mesh node IDs from the generated mesh (not STL triangle vertex IDs or tetrahedron IDs).

## Output Archive Format (`.npz`)

Archives written by `run_cli.py` and GUI **Save raw data...** contain:

| Key | Shape | Units / Meaning |
| --- | --- | --- |
| `nodes_m` | `(n_nodes, 3)` | Meter-normalized node coordinates |
| `tetrahedra` | `(n_elements, 4)` | Zero-based indices into `nodes_m` |
| `displacements` | `(n_nodes, 3)` | Nodal displacements (`m`) |
| `element_stresses` | `(n_elements, 6)` | Element stresses (`Pa`) |
| `element_strains` | `(n_elements, 6)` | Engineering strains (dimensionless) |
| `nodal_stresses` | `(n_nodes, 6)` | Volume-weighted nodal stresses (`Pa`) |
| `reaction_forces` | `(n_nodes, 3)` | Nodal reaction forces (`N`) |
| `nodal_von_mises` | `(n_nodes,)` | Nodal Von Mises stress (`Pa`) |
| `metadata_json` | scalar string | Format version, source unit/scale, mesh size, material, units, stress order |
| `transient_times_s` | `(n_steps + 1,)` | Time values for transient analyses (`s`) |
| `transient_displacements_m` | `(n_steps + 1, n_nodes, 3)` | Nodal displacement at each transient time step (`m`) |
| `transient_relative_static_error` | scalar float | Relative free-DOF displacement difference from the static solution |

Static archives contain the first nine entries. Time-stepping archives add the last three entries.

Stress and strain Voigt component order is `[xx, yy, zz, xy, yz, zx]`.

## Python API & Architecture

Public helpers are re-exported from [`fea/__init__.py`](fea/__init__.py):

```python
from fea import analyze_mesh, analyze_transient_mesh, generate_mesh, get_material, load_boundary_conditions

mesh = generate_mesh("Simple_Beam.STL", mesh_size=100.0)
material = get_material("steel")
bcs = load_boundary_conditions("examples/simple_beam_smoke_boundary_conditions.json")
analysis = analyze_mesh(mesh, source_unit="mm", material=material, boundary_conditions=bcs)
print(analysis.nodal_von_mises.max())  # Pa

transient = analyze_transient_mesh(
    mesh,
    source_unit="mm",
    material=material,
    boundary_conditions=bcs,
)
print(transient.transient.relative_static_error)  # Relative settled-vs-static error
```

| Module | Responsibility |
| --- | --- |
| [`fea/meshing.py`](fea/meshing.py) | Gmsh tetrahedral meshing and project mesh JSON read/write |
| [`fea/materials.py`](fea/materials.py) | `LinearElasticMaterial`, `steel`/`aluminum` presets, validation |
| [`fea/boundary_conditions.py`](fea/boundary_conditions.py) | `PointLoad`, `DisplacementConstraint`, `BoundaryConditions`, JSON loader |
| [`fea/units.py`](fea/units.py) | SI unit conversions (`N`/`kN`/`lbf`, `Pa`/`kPa`/`MPa`/`psi`, `GPa`/`ksi`) |
| [`fea/surface_selection.py`](fea/surface_selection.py) | Boundary-face extraction, `SurfaceRegionSelector`, surface pressure loads |
| [`fea/solver.py`](fea/solver.py) | Sparse CSR assembly/LU solve, static and transient mesh solvers, Von Mises, linear patch test |
| [`fea/runner.py`](fea/runner.py) | Unit normalization, in-memory static/transient analyses, `.npz` export |
| [`fea/plotting.py`](fea/plotting.py) | Archive validation and 3D Matplotlib stress/deformation plots |
| [`fea/gui.py`](fea/gui.py) | `MainWindow` workflow coordination |
| [`fea/gui_model.py`](fea/gui_model.py) | Translating GUI inputs into SI solver dataclasses |
| [`fea/gui_viewer.py`](fea/gui_viewer.py) | PyVista rendering, load/fixture overlays, boundary picking & hover |
| [`fea/gui_theme.py`](fea/gui_theme.py) | Light and dark workspace stylesheets and widget palettes |
| [`fea/gui_workers.py`](fea/gui_workers.py) | Cancellable mesh subprocess and background solve/save workers |
| [`fea/view_cube.py`](fea/view_cube.py) | Interactive Fusion-inspired ViewCube + coordinate axes overlay |

Further specifications: [`MESH_FORMAT.md`](MESH_FORMAT.md) and [`docs/specs/engineer-3-solver.md`](docs/specs/engineer-3-solver.md).

## Testing

Run the standard-library `unittest` suite (covering static and transient solver behavior, static-result comparison, meshing, boundary conditions, units, runner, CLI, plotting, surface selection, and GUI interactions/appearance).

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**macOS (Terminal)**

```bash
./.venv/bin/python -m unittest discover -s tests -v
```
