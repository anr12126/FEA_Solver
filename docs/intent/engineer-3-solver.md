# Engineer 3 Solver Intent

## Outcome

Settle Engineer 3’s solver inputs, outputs, and verification plan before implementation.

## User

The three-engineer FEA Solver team.

## Why Now

Shared interfaces prevent incompatible mesh, material, boundary-condition, and result implementations.

## Success

A Python-only contract using NumPy arrays, agreed by Engineers 1–3, with the four named FEA checks plus a jointly selected fifth check.

## Constraint

NumPy arrays only; avoid external or GUI-dependent dependencies.

## Out of Scope

Solver implementation, plotting, mesh generation, and material/boundary-condition implementation until cross-engineer contracts are settled.
