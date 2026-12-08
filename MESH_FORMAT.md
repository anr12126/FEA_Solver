# FEA Solver Mesh File Format

Mesh files use JSON and contain a three-dimensional tetrahedral finite-element mesh.

## Example

```json
{
  "format_version": 1,
  "element_type": "tetrahedron",
  "coordinate_units": "source STL units",
  "nodes": [
    {"id": 0, "x": 0.0, "y": 0.0, "z": 0.0}
  ],
  "tetrahedra": [
    {"id": 0, "nodes": [0, 1, 2, 3]}
  ]
}
```

## Fields

- `format_version`: integer format version. The current version is `1`.
- `element_type`: always `tetrahedron` for volume meshes produced by this implementation.
- `coordinate_units`: coordinates in the source STL's units. STL does not encode its units; the mesher preserves the numeric coordinates. The analysis runner must require an explicit source unit (`m`, `mm`, or `in`) and convert coordinates to meters before solving.
- `nodes`: array of node records.
- `tetrahedra`: array of four-node tetrahedral element records.

## Node numbering

Node IDs are contiguous integers starting at `0`. Each node record contains:

- `id`: zero-based node number
- `x`, `y`, `z`: Cartesian coordinates in source units

Boundary-condition `node_ids` refer to each node record's `id` value. They are
not STL vertex IDs or tetrahedron IDs; for example, a node record with `"id": 10`
is selected with `"node_ids": [10]`.

The mesh-generation `mesh_size` option also uses source STL units. A mesh JSON file
does not identify whether those source units were meters, millimeters, or inches;
the run configuration must carry that choice separately.

## Tetrahedron numbering

Tetrahedron IDs are contiguous integers starting at `0`. Each `nodes` array contains four node IDs. The four referenced nodes are the corners of one tetrahedral element. Corner order should be preserved, but no particular orientation convention is assumed by the current loader.

## Compatibility rules

Readers should:

1. Require `format_version` equal to `1`.
2. Require `element_type` equal to `tetrahedron`.
3. Verify node IDs are contiguous from `0`.
4. Verify tetrahedron IDs are contiguous from `0`.
5. Verify every tetrahedron node ID identifies an existing node.

The Python API provides `load_mesh_file()` for validated loading. `generate_mesh()` is the UI-independent Python entry point and can later be called by a GUI.

## Solver result archive

The numerical runner's agreed output is a self-contained NumPy `.npz` archive.
It contains:

| Key | Shape | Units / meaning |
| --- | --- | --- |
| `nodes_m` | `(n_nodes, 3)` | Meter-normalized mesh coordinates |
| `tetrahedra` | `(n_elements, 4)` | Zero-based indices into `nodes_m` |
| `displacements` | `(n_nodes, 3)` | Meters |
| `element_stresses` | `(n_elements, 6)` | Pascals |
| `element_strains` | `(n_elements, 6)` | Dimensionless |
| `nodal_stresses` | `(n_nodes, 6)` | Pascals |
| `reaction_forces` | `(n_nodes, 3)` | Newtons |
| `nodal_von_mises` | `(n_nodes,)` | Pascals |
| `metadata_json` | scalar string | JSON metadata: archive version, source unit and scale, material properties, units, and stress component order |

Stress and strain components use `[xx, yy, zz, xy, yz, zx]`. This result contract
is agreed; the run command and archive writer are still to be implemented.
