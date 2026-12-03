import json
import tempfile
import unittest
from pathlib import Path

from fea.meshing import Mesh, generate_mesh, load_mesh_file, write_mesh_file


class MeshingTests(unittest.TestCase):
    def test_write_and_load_project_mesh(self) -> None:
        mesh = Mesh(
            nodes=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            tetrahedra=((0, 1, 2, 3),),
        )

        with tempfile.TemporaryDirectory() as directory:
            path = write_mesh_file(mesh, Path(directory) / "mesh.json")
            loaded = load_mesh_file(path)

            self.assertEqual(mesh, loaded)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(1, data["format_version"])
            self.assertEqual("tetrahedron", data["element_type"])

    def test_missing_stl_raises_clear_error(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "STL file not found"):
            generate_mesh("missing-file.stl")

    def test_loader_rejects_invalid_node_reference(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text(json.dumps({
                "format_version": 1,
                "nodes": [{"id": 0, "x": 0, "y": 0, "z": 0}],
                "tetrahedra": [{"id": 0, "nodes": [0, 0, 0, 1]}],
            }), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "invalid node ID"):
                load_mesh_file(path)


if __name__ == "__main__":
    unittest.main()
