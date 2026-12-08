import contextlib
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run_cli import main


class RunCliTests(unittest.TestCase):
    def test_command_passes_options_to_runner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_path = root / "analysis.npz"
            with patch("run_cli.run_analysis", return_value=output_path) as run_mock:
                with contextlib.redirect_stdout(StringIO()):
                    result = main([
                        str(root / "beam.stl"),
                        "--unit", "in",
                        "--material", "Steel",
                        "--boundary-conditions", str(root / "bc.json"),
                        "--mesh-size", "0.5",
                        "--output", str(output_path),
                    ])

        self.assertEqual(0, result)
        run_mock.assert_called_once_with(
            stl_path=root / "beam.stl",
            source_unit="in",
            material_name="steel",
            boundary_conditions_path=root / "bc.json",
            output_path=output_path,
            mesh_size=0.5,
        )

    def test_unit_is_required_and_restricted_to_supported_units(self) -> None:
        with contextlib.redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as missing_unit:
                main([
                    "beam.stl",
                    "--material", "steel",
                    "--boundary-conditions", "bc.json",
                ])
        self.assertEqual(2, missing_unit.exception.code)

        with contextlib.redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as unsupported_unit:
                main([
                    "beam.stl",
                    "--unit", "cm",
                    "--material", "steel",
                    "--boundary-conditions", "bc.json",
                ])
        self.assertEqual(2, unsupported_unit.exception.code)

    def test_default_output_uses_stl_stem(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            stl_path = Path(directory) / "beam.stl"
            expected_output = Path(directory) / "beam_results.npz"
            with patch("run_cli.run_analysis", return_value=expected_output) as run_mock:
                with contextlib.redirect_stdout(StringIO()):
                    main([
                        str(stl_path),
                        "--unit", "m",
                        "--material", "aluminum",
                        "--boundary-conditions", "bc.json",
                    ])
        self.assertEqual(expected_output, run_mock.call_args.kwargs["output_path"])


if __name__ == "__main__":
    unittest.main()
