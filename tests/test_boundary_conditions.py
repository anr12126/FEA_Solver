import json
import tempfile
from pathlib import Path
import unittest

from fea.boundary_conditions import PointLoad, load_boundary_conditions


class BoundaryConditionTests(unittest.TestCase):
    def test_load_forces_and_displacements(self) -> None:
        data = {
            "forces": [
                {"node_ids": [10, 11], "components": {"x": 0, "y": -100.0, "z": 0}}
            ],
            "displacements": [
                {"node_ids": [0], "components": {"x": 0.0, "y": None, "z": None}}
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            boundary_conditions = load_boundary_conditions(path)

        force = boundary_conditions.forces[0]
        self.assertEqual((10, 11), force.node_ids)
        self.assertEqual((0.0, -100.0, 0.0), force.components)

        constraint = boundary_conditions.displacements[0]
        self.assertEqual((0,), constraint.node_ids)
        self.assertEqual((0.0, None, None), constraint.components)

    def test_empty_boundary_conditions_are_valid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text("{}", encoding="utf-8")
            boundary_conditions = load_boundary_conditions(path)
        self.assertEqual((), boundary_conditions.forces)
        self.assertEqual((), boundary_conditions.displacements)

    def test_missing_force_component_is_rejected(self) -> None:
        data = {
            "forces": [
                {"node_ids": [1], "components": {"x": 0, "y": -10}}
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "include 'z'"):
                load_boundary_conditions(path)

    def test_duplicate_node_ids_within_force_entry_are_rejected(self) -> None:
        data = {
            "forces": [
                {"node_ids": [10, 10], "components": {"x": 0, "y": -100, "z": 0}}
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Force node IDs must be unique"):
                load_boundary_conditions(path)

    def test_point_load_rejects_duplicate_node_ids(self) -> None:
        with self.assertRaisesRegex(ValueError, "Force node IDs must be unique"):
            PointLoad(node_ids=(10, 10), components=(0.0, -100.0, 0.0))

    def test_node_ids_can_repeat_across_distinct_force_entries(self) -> None:
        data = {
            "forces": [
                {"node_ids": [10], "components": {"x": 0, "y": -50, "z": 0}},
                {"node_ids": [10], "components": {"x": 0, "y": -50, "z": 0}},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            boundary_conditions = load_boundary_conditions(path)
        self.assertEqual(2, len(boundary_conditions.forces))

    def test_invalid_json_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary_conditions.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid JSON"):
                load_boundary_conditions(path)


if __name__ == "__main__":
    unittest.main()
