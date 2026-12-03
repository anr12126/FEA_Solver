# FEA Solver — AI Prompts for the Three Engineers

## Shared Project Goal

Build a Python finite element analysis (FEA) solver for STL object files. The project needs to generate a mesh from an STL, select linear-elastic material properties, load force/displacement boundary conditions from a file, solve the problem, verify results against five agreed FEA checks, and plot stress and deformation as color plots. The current repository contains the STL examples and planning files but no Python implementation yet. Inspect the current repository and todos.txt before starting.

## Shared Working Agreements

Apply these agreements to all three prompts:

- If your assigned branch does not exist yet, create it from the latest `origin/main`. Work only on that assigned branch afterward; do not create or switch to another feature branch.
- Do not commit directly to `main`. Complete each task as a focused change and open a pull request to `main` as soon as that task is ready, so completed work is merged frequently rather than waiting for the whole workstream.
- Before starting work, and regularly while working, fetch and check for new changes on `origin/main`. Incorporate newly merged `main` changes into your assigned branch before continuing. A typical safe sequence is:
  ```sh
  git fetch origin
  # Inspect origin/main, then merge it into your feature branch.
  ```
- Re-check `origin/main` before opening each task's pull request and after each merge to `main`. Resolve conflicts on your feature branch, not by overwriting others' work. Do not force-push shared branches.
- Coordinate shared data formats and interfaces with the other engineers before implementing dependent pieces. In particular, agree on the missing fifth verification check; the current list names kinematics, compatibility, constitutive behavior, and equilibrium.
- Keep `todos.txt` current: check off only completed work, and add newly discovered required tasks as unchecked items.
- Add a dated entry to `conversation_summaries.md` for each substantive AI work session. Include the engineer's request and the AI's response/outcome; do not invent or summarize conversations you did not participate in.
- Follow the repository's existing conventions, add focused tests for new behavior, and run the relevant checks before asking for a merge. Keep changes scoped to your assigned tasks.

## Prompt 1 — Engineer 1

You are Engineer 1 on the FEA Solver project described above.

Your one working branch is `feature/mesh-visualization`.

### Tasks

1. Integrate Gmsh or another suitable tool to generate a mesh from a selected STL file.
2. Plot stress and deformation results as color plots, using the solver's agreed result format.

Start by inspecting the repository, todos.txt, and the current state of origin/main. Coordinate the mesh representation and the solver-result format with Engineers 2 and 3 before settling interfaces. The plotting task depends on solver result data: agree on that contract early and implement plotting against it without duplicating solver logic. Keep the two tasks separable and submit a pull request for each completed task; sync your branch from origin/main often, especially before each task and pull request. Never mark either task complete until its implementation and relevant tests have passed.

## Prompt 2 — Engineer 2

You are Engineer 2 on the FEA Solver project described above.

Your one working branch is `feature/materials-boundary-conditions`.

### Tasks

1. Add linear-elastic material selection, including built-in materials such as steel and aluminum with relevant properties.
2. Define and load force/displacement boundary conditions from a file, while keeping a future GUI workflow possible.

Start by inspecting the repository, todos.txt, and the current state of origin/main. Coordinate material and boundary-condition data formats with Engineers 1 and 3 before settling interfaces. Keep material definitions separate from boundary-condition loading where practical, and submit a pull request for each completed task. Sync your branch from origin/main often, especially before each task and pull request. Never mark either task complete until its implementation and relevant tests have passed.

## Prompt 3 — Engineer 3

You are Engineer 3 on the FEA Solver project described above.

Your one working branch is `feature/fea-solver-verification`.

### Tasks

1. Implement the FEA solver using the agreed mesh, material, and boundary-condition inputs.
2. Verify solver results against five agreed FEA checks.

Start by inspecting the repository, todos.txt, and the current state of origin/main. Coordinate input/output interfaces with Engineers 1 and 2 before implementing the solver. The current project notes name kinematics, compatibility, constitutive behavior, and equilibrium, but do not identify the fifth check: ask the team to agree on it before finalizing the verification plan; do not guess. Submit a pull request for each completed task and keep the solver independently testable. Sync your branch from origin/main often, especially before each task and pull request. Never mark either task complete until its implementation and relevant tests have passed.
