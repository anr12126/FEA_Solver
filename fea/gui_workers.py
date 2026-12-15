"""Background workers for the desktop FEA interface."""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import threading

import numpy as np
from PySide6 import QtCore

from .boundary_conditions import BoundaryConditions
from .materials import LinearElasticMaterial
from .meshing import Mesh, _generate_mesh_in_process
from .runner import (
    AnalysisOutput,
    analyze_mesh,
    analyze_transient_mesh,
    save_analysis_output,
)


class _MeshWorkerSignals(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    cancelled = QtCore.Signal()


class _MeshWorker(QtCore.QRunnable):
    def __init__(self, stl_path: Path, mesh_size: float) -> None:
        super().__init__()
        self.stl_path = stl_path
        self.mesh_size = mesh_size
        self.signals = _MeshWorkerSignals()
        self._cancel_requested = threading.Event()

    def cancel(self) -> None:
        self._cancel_requested.set()

    @QtCore.Slot()
    def run(self) -> None:
        if self._cancel_requested.is_set():
            self.signals.cancelled.emit()
            return

        context = multiprocessing.get_context("spawn")
        result_connection, child_connection = context.Pipe(duplex=False)
        process = context.Process(
            target=_generate_mesh_in_process,
            args=(str(self.stl_path), self.mesh_size, child_connection),
        )
        try:
            process.start()
        except Exception as exc:
            result_connection.close()
            child_connection.close()
            self.signals.failed.emit(f"Could not start the mesh worker: {exc}")
            return
        child_connection.close()

        try:
            response = None
            while True:
                if self._cancel_requested.is_set():
                    if process.is_alive():
                        process.kill()
                    break
                if result_connection.poll(0.1):
                    response = result_connection.recv()
                    break
                if not process.is_alive():
                    break
            process.join()

            if self._cancel_requested.is_set():
                self.signals.cancelled.emit()
                return
            if response is None and result_connection.poll():
                response = result_connection.recv()
            if response is None:
                self.signals.failed.emit(
                    f"Mesh worker exited without a result (exit code {process.exitcode})."
                )
                return

            succeeded, result = response
            if succeeded:
                self.signals.succeeded.emit(result)
            else:
                self.signals.failed.emit(str(result))
        except (EOFError, OSError) as exc:
            if self._cancel_requested.is_set():
                self.signals.cancelled.emit()
            else:
                self.signals.failed.emit(f"Could not read the mesh worker result: {exc}")
        finally:
            result_connection.close()
            if process.is_alive():
                process.kill()
            process.join()
            process.close()


class _AnalysisWorkerSignals(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)


class _AnalysisWorker(QtCore.QRunnable):
    def __init__(
        self,
        mesh: Mesh,
        source_unit: str,
        material: LinearElasticMaterial,
        boundary_conditions: BoundaryConditions,
        mesh_size: float,
        analysis_method: str = "static",
    ) -> None:
        super().__init__()
        self.mesh = mesh
        self.source_unit = source_unit
        self.material = material
        self.boundary_conditions = boundary_conditions
        self.mesh_size = mesh_size
        self.analysis_method = analysis_method
        self.signals = _AnalysisWorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            analyze = {
                "static": analyze_mesh,
                "transient": analyze_transient_mesh,
            }.get(self.analysis_method)
            if analyze is None:
                raise ValueError(f"Unknown analysis method: {self.analysis_method}")
            result = analyze(
                self.mesh,
                self.source_unit,
                self.material,
                self.boundary_conditions,
                self.mesh_size,
            )
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.succeeded.emit(result)


class _SaveResultsWorkerSignals(QtCore.QObject):
    succeeded = QtCore.Signal(str)
    failed = QtCore.Signal(str)


class _SaveResultsWorker(QtCore.QRunnable):
    def __init__(self, analysis: AnalysisOutput, output_path: Path) -> None:
        super().__init__()
        self.analysis = analysis
        self.output_path = output_path
        self.signals = _SaveResultsWorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            written_path = save_analysis_output(self.analysis, self.output_path)
        except (ValueError, OSError) as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.succeeded.emit(str(written_path))
