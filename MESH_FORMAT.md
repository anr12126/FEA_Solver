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
- `coordinate_units`: descriptive units inherited from the source STL. The STL format does not encode units, so applications must obtain or agree on units separately.
- `nodes`: array of node records.
- `tetrahedra`: array of four-node tetrahedral element records.

## Node numbering

Node IDs are contiguous integers starting at `0`. Each node record contains:

- `id`: zero-based node number
- `x`, `y`, `z`: Cartesian coordinates in source units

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
