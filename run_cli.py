"""Command-line entry point for STL-based linear-elastic analysis."""

from __future__ import annotations

import argparse
from pathlib import Path

from fea.materials import list_materials
from fea.meshing import MeshGenerationError
from fea.runner import run_analysis
from fea.solver import SingularStiffnessError


def _default_output(stl_path: Path) -> Path:
    return stl_path.with_name(f"{stl_path.stem}_results.npz")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mesh an STL, run a linear-elastic FEA, and save an NPZ result"
    )
    parser.add_argument("stl_filename", help="STL file to analyze")
    parser.add_argument(
        "--unit",
        required=True,
        choices=("m", "mm", "in"),
        help="Explicit length unit used by the source STL",
    )
    parser.add_argument(
        "--material",
        required=True,
        type=str.lower,
        choices=list_materials(),
        help="Built-in linear-elastic material",
    )
    parser.add_argument(
        "--boundary-conditions",
        required=True,
        metavar="JSON",
        help="Force and displacement boundary-condition file",
    )
    parser.add_argument(
        "--mesh-size",
        type=float,
        help="Maximum mesh element size in the selected source unit",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output .npz path (default: <STL stem>_results.npz)",
    )
    args = parser.parse_args(argv)

    stl_path = Path(args.stl_filename).expanduser()
    if not stl_path.is_absolute():
        stl_path = Path.cwd() / stl_path
    boundary_path = Path(args.boundary_conditions).expanduser()
    if not boundary_path.is_absolute():
        boundary_path = Path.cwd() / boundary_path
    output_path = Path(args.output).expanduser() if args.output else _default_output(stl_path)
    if not output_path.is_absolute():
        output_path = Path.cwd() / output_path

    try:
        written = run_analysis(
            stl_path=stl_path,
            source_unit=args.unit,
            material_name=args.material,
            boundary_conditions_path=boundary_path,
            output_path=output_path,
            mesh_size=args.mesh_size,
        )
    except (MeshGenerationError, SingularStiffnessError, OSError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Analysis results written to: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
