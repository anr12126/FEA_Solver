"""Plotting helpers for the shared FEA NumPy result archive."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import zipfile
import matplotlib.pyplot as plt
import numpy as np


def load_result_archive(result_path: str | Path) -> dict[str, np.ndarray | str]:
    """Load and validate the fields required for result plotting."""

    path = Path(result_path).expanduser()
    if not path.is_file():
        raise ValueError(f"Result archive not found: {path}")

    try:
        with np.load(path, allow_pickle=False) as archive:
            required = ("nodes_m", "tetrahedra", "displacements", "nodal_von_mises")
            missing = [key for key in required if key not in archive]
            if missing:
                raise ValueError(
                    "Invalid result archive; missing required fields: "
                    + ", ".join(missing)
                )

            try:
                nodes = np.asarray(archive["nodes_m"], dtype=np.float64)
                tetrahedra = np.asarray(archive["tetrahedra"])
                displacements = np.asarray(archive["displacements"], dtype=np.float64)
                stress = np.asarray(archive["nodal_von_mises"], dtype=np.float64)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Result archive contains invalid numeric arrays") from exc
            metadata = (
                str(archive["metadata_json"].item())
                if "metadata_json" in archive
                else ""
            )
    except (OSError, EOFError, zipfile.BadZipFile) as exc:
        raise ValueError(f"Could not read result archive {path}: {exc}") from exc

    n_nodes = nodes.shape[0] if nodes.ndim == 2 else -1
    if nodes.ndim != 2 or nodes.shape[1] != 3:
        raise ValueError("nodes_m must have shape (n_nodes, 3)")
    if tetrahedra.ndim != 2 or tetrahedra.shape[1] != 4:
        raise ValueError("tetrahedra must have shape (n_elements, 4)")
    if not np.issubdtype(tetrahedra.dtype, np.integer) or np.issubdtype(
        tetrahedra.dtype, np.bool_
    ):
        raise ValueError("tetrahedra must contain integer node IDs")
    tetrahedra = tetrahedra.astype(np.int64)
    if np.any(tetrahedra < 0) or np.any(tetrahedra >= n_nodes):
        raise ValueError("tetrahedra contain an invalid node ID")
    if np.any([np.unique(element).size != 4 for element in tetrahedra]):
        raise ValueError("a tetrahedron must contain four distinct node IDs")
    if displacements.shape != (n_nodes, 3):
        raise ValueError("displacements must have shape (n_nodes, 3)")
    if stress.shape != (n_nodes,):
        raise ValueError("nodal_von_mises must have shape (n_nodes,) ")
    if not np.all(np.isfinite(nodes)):
        raise ValueError("nodes_m must contain finite values")
    if not np.all(np.isfinite(displacements)):
        raise ValueError("displacements must contain finite values")
    if not np.all(np.isfinite(stress)):
        raise ValueError("nodal_von_mises must contain finite values")

    return {
        "nodes_m": nodes,
        "tetrahedra": tetrahedra,
        "displacements": displacements,
        "nodal_von_mises": stress,
        "metadata_json": metadata,
    }


def _plot_field(
    nodes: np.ndarray,
    values: np.ndarray,
    title: str,
    colorbar_label: str,
) -> Any:
    figure = plt.figure(figsize=(8, 6))
    axes = figure.add_subplot(111, projection="3d")
    scatter = axes.scatter(
        nodes[:, 0],
        nodes[:, 1],
        nodes[:, 2],
        c=values,
        cmap="turbo",
        s=18,
    )
    axes.set_title(title)
    axes.set_xlabel("x (m)")
    axes.set_ylabel("y (m)")
    axes.set_zlabel("z (m)")
    figure.colorbar(scatter, ax=axes, label=colorbar_label)
    figure.tight_layout()
    return figure


def plot_stress(
    result_path: str | Path,
    output_path: str | Path | None = None,
    show: bool = False,
) -> Path | None:
    """Plot nodal Von Mises stress from a shared result archive."""

    result = load_result_archive(result_path)
    figure = _plot_field(
        result["nodes_m"],
        result["nodal_von_mises"],
        "Nodal Von Mises Stress",
        "Stress (Pa)",
    )
    destination = Path(output_path).expanduser() if output_path else None
    if destination is not None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(destination, dpi=150)
    if show:
        plt.show()
    if destination is None:
        plt.close(figure)
        return None
    plt.close(figure)
    return destination


def plot_deformation(
    result_path: str | Path,
    output_path: str | Path | None = None,
    show: bool = False,
) -> Path | None:
    """Plot displacement magnitude from a shared result archive."""

    result = load_result_archive(result_path)
    magnitude = np.linalg.norm(result["displacements"], axis=1)
    figure = _plot_field(
        result["nodes_m"],
        magnitude,
        "Deformation Magnitude",
        "Displacement (m)",
    )
    destination = Path(output_path).expanduser() if output_path else None
    if destination is not None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(destination, dpi=150)
    if show:
        plt.show()
    if destination is None:
        plt.close(figure)
        return None
    plt.close(figure)
    return destination


plot_nodal_stress = plot_stress
plot_displacement = plot_deformation

