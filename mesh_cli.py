"""Command-line entry point for STL mesh generation."""

from __future__ import annotations

import argparse
from pathlib import Path

from fea.meshing import MeshGenerationError, generate_mesh, write_mesh_file


def _default_output(stl_path: Path) -> Path:
    return stl_path.with_name(f"{stl_path.stem}_mesh.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a tetrahedral mesh from an STL file")
    parser.add_argument("stl_filename", nargs="?", help="STL filename in the initial directory")
    parser.add_argument("-o", "--output", help="Output mesh JSON filename")
    parser.add_argument("--mesh-size", type=float, help="Maximum characteristic mesh element size")
    args = parser.parse_args(argv)

    stl_filename = args.stl_filename
    if not stl_filename:
        stl_filename = input("Enter an STL filename: ").strip()

    stl_path = Path(stl_filename).expanduser()
    if not stl_path.is_absolute():
        stl_path = Path.cwd() / stl_path

    output_path = Path(args.output).expanduser() if args.output else _default_output(stl_path)
    if not output_path.is_absolute():
        output_path = Path.cwd() / output_path

    try:
        mesh = generate_mesh(stl_path, args.mesh_size)
        written = write_mesh_file(mesh, output_path)
    except (MeshGenerationError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Generated {len(mesh.nodes)} nodes and {len(mesh.tetrahedra)} tetrahedra")
    print(f"Mesh written to: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
