"""Command-line plotter for FEA result NPZ archives."""

from __future__ import annotations

import argparse
from pathlib import Path

from fea.plotting import plot_deformation, plot_stress


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plot stress and deformation from an FEA .npz archive")
    parser.add_argument("result_npz", help="Result archive produced by the numerical runner")
    parser.add_argument("-o", "--output-directory", default=".", help="Directory for PNG plots")
    parser.add_argument("--show", action="store_true", help="Open plot windows")
    args = parser.parse_args(argv)

    try:
        result_path = Path(args.result_npz).expanduser()
        output_directory = Path(args.output_directory).expanduser()
        plot_stress(result_path, output_directory / f"{result_path.stem}_stress.png", args.show)
        plot_deformation(
            result_path,
            output_directory / f"{result_path.stem}_deformation.png",
            args.show,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
