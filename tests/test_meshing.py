import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fea.meshing import (
    Mesh,
    MeshGenerationError,
    generate_mesh,
    load_mesh_file,
    write_mesh_file,
)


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

    def test_supported_real_stl_mesh_is_bounded_on_worker_thread(self) -> None:
        stl_path = Path(__file__).resolve().parents[1] / "Simple_Beam.STL"
        with ThreadPoolExecutor(max_workers=1) as executor:
            mesh = executor.submit(generate_mesh, stl_path, mesh_size=100).result()

        self.assertGreater(len(mesh.nodes), 0)
        self.assertGreater(len(mesh.tetrahedra), 0)
        self.assertLess(len(mesh.nodes), 10_000)
        self.assertLess(len(mesh.tetrahedra), 20_000)

    def test_modified_beam_stl_with_sharp_features_can_be_meshed(self) -> None:
        stl_path = Path(__file__).resolve().parents[1] / "Modified_Beam.STL"
        mesh = generate_mesh(stl_path, mesh_size=100)

        self.assertGreater(len(mesh.nodes), 0)
        self.assertGreater(len(mesh.tetrahedra), 0)

    def test_invalid_stl_geometry_returns_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            invalid_path = Path(directory) / "invalid.STL"
            invalid_path.write_text("this is not an STL file", encoding="ascii")

            with self.assertRaisesRegex(
                MeshGenerationError,
                r"(STL|Gmsh|geometry|surface|mesh)",
            ):
                generate_mesh(invalid_path, mesh_size=100)


if __name__ == "__main__":
    unittest.main()
