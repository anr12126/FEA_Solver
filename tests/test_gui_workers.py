import gc
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6 import QtCore, QtWidgets

from fea.boundary_conditions import BoundaryConditions, PointLoad
from fea.gui import MainWindow
from fea.gui_workers import _AnalysisWorker, _MeshWorker
from fea.materials import get_material
from fea.meshing import Mesh


def _wait_for_worker_cancellation(
    marker_path: str,
    _mesh_size: float,
    _result_connection: object,
) -> None:
    Path(marker_path).write_text("started", encoding="utf-8")
    time.sleep(30)


class GuiWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.application.processEvents()
        gc.collect()

    def test_mesh_worker_returns_modified_beam_mesh_from_process(self) -> None:
        stl_path = Path(__file__).resolve().parents[1] / "Modified_Beam.STL"
        worker = _MeshWorker(stl_path, 100.0)
        results = []
        failures = []
        worker.signals.succeeded.connect(results.append)
        worker.signals.failed.connect(failures.append)

        worker.run()

        self.assertEqual([], failures)
        self.assertEqual(1, len(results))
        self.assertGreater(len(results[0].tetrahedra), 0)

    def test_mesh_worker_reports_generation_errors(self) -> None:
        worker = _MeshWorker(Path("missing.stl"), 100.0)
        failures = []
        worker.signals.failed.connect(failures.append)

        worker.run()

        self.assertEqual(1, len(failures))
        self.assertIn("STL file not found", failures[0])

    def test_cancelled_mesh_worker_does_not_start_generation(self) -> None:
        worker = _MeshWorker(Path("unused.stl"), 100.0)
        cancelled = []
        worker.signals.cancelled.connect(lambda: cancelled.append(True))

        worker.cancel()
        worker.run()

        self.assertEqual([True], cancelled)

    def test_cancel_button_stops_running_mesh_process(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            marker_path = Path(directory) / "worker-started"
            worker = _MeshWorker(marker_path, 100.0)
            outcomes = []
            loop = QtCore.QEventLoop()
            worker.signals.cancelled.connect(
                lambda: (outcomes.append("cancelled"), loop.quit())
            )
            worker.signals.failed.connect(
                lambda message: (outcomes.append(message), loop.quit())
            )
            pool = QtCore.QThreadPool.globalInstance()
            poll_timer = QtCore.QTimer()
            poll_timer.setInterval(20)
            poll_timer.timeout.connect(
                lambda: worker.cancel() if marker_path.exists() else None
            )
            timeout = QtCore.QTimer()
            timeout.setSingleShot(True)
            timeout.timeout.connect(loop.quit)

            with patch(
                "fea.gui_workers._generate_mesh_in_process",
                _wait_for_worker_cancellation,
            ):
                pool.start(worker)
                poll_timer.start()
                timeout.start(10_000)
                loop.exec()

            poll_timer.stop()
            timeout.stop()
            worker.cancel()
            self.assertTrue(pool.waitForDone(5_000))
            self.application.processEvents()
            self.assertEqual(["cancelled"], outcomes)

    def test_cancel_button_requests_worker_cancellation(self) -> None:
        window = MainWindow()
        worker = Mock()
        try:
            window._worker = worker
            window._set_mesh_busy(True)

            window._cancel_mesh_generation()

            worker.cancel.assert_called_once_with()
            self.assertFalse(window._cancel_mesh_button.isEnabled())
            self.assertEqual("Cancelling mesh generation...", window._status.text())
        finally:
            window._worker = None
            window.close()

    def test_analysis_worker_dispatches_transient_mode(self) -> None:
        mesh = Mesh(
            nodes=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0),
            ),
            tetrahedra=((0, 1, 2, 3),),
        )
        boundary = BoundaryConditions(
            forces=(PointLoad((3,), (10.0, 0.0, 0.0)),),
        )
        worker = _AnalysisWorker(
            mesh,
            "m",
            get_material("steel"),
            boundary,
            1.0,
            analysis_method="transient",
        )
        results = []
        failures = []
        worker.signals.succeeded.connect(results.append)
        worker.signals.failed.connect(failures.append)

        with patch("fea.gui_workers.analyze_transient_mesh", return_value="result") as solve:
            worker.run()

        solve.assert_called_once_with(mesh, "m", get_material("steel"), boundary, 1.0)
        self.assertEqual(["result"], results)
        self.assertEqual([], failures)
