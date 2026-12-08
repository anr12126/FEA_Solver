"""Finite element analysis input data support."""

from .boundary_conditions import (
    BoundaryConditions,
    DisplacementConstraint,
    PointLoad,
    load_boundary_conditions,
)
from .materials import LinearElasticMaterial, get_material, list_materials
from .meshing import (
    Mesh,
    MeshGenerationError,
    generate_mesh,
    load_mesh_file,
    write_mesh_file,
)
from .solver import (
    SingularStiffnessError,
    PatchTestResult,
    SolverResult,
    assemble_sparse_stiffness,
    assemble_stiffness,
    constitutive_matrix,
    nodal_von_mises,
    solve_linear_elastic,
    solve_mesh,
    verify_linear_patch_test,
)
from .plotting import (
    load_result_archive,
    plot_deformation,
    plot_displacement,
    plot_nodal_stress,
    plot_stress,
)
from .runner import (
    AnalysisOutput,
    convert_mesh_to_meters,
    run_analysis,
    run_mesh_analysis,
    source_unit_scale,
)

__all__ = [
    "BoundaryConditions",
    "AnalysisOutput",
    "DisplacementConstraint",
    "LinearElasticMaterial",
    "Mesh",
    "MeshGenerationError",
    "PointLoad",
    "PatchTestResult",
    "SingularStiffnessError",
    "SolverResult",
    "assemble_stiffness",
    "assemble_sparse_stiffness",
    "constitutive_matrix",
    "convert_mesh_to_meters",
    "generate_mesh",
    "get_material",
    "list_materials",
    "load_boundary_conditions",
    "load_mesh_file",
    "load_result_archive",
    "nodal_von_mises",
    "plot_deformation",
    "plot_displacement",
    "plot_nodal_stress",
    "plot_stress",
    "run_analysis",
    "run_mesh_analysis",
    "solve_linear_elastic",
    "solve_mesh",
    "source_unit_scale",
    "verify_linear_patch_test",
    "write_mesh_file",
]
