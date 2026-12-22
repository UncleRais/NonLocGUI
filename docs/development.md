# Developing NonLocGUI

Run these commands from the repository root in an active Python 3.12 environment. You can use the library without NonLocCFG, CMake or a compiler. To run calculations, you need a NonLocFEM executable.

## Run a calculation from Python

Install the library with `python -m pip install .`. Set [the solver path](solver.md#cli) in `NONLOCFEM_SOLVER` or pass it as the second argument to `run_solver`. This example copies the multilayer coating project to a temporary folder, runs the solver, and prints the case folder and peak temperature.

```python
from pathlib import Path
from shutil import copytree
from tempfile import mkdtemp

from nonlocgui import frames, load_examples, load_project, read_result, run_solver

example = load_examples()[0]
case = copytree(example.directory, Path(mkdtemp()) / "case")
run = run_solver(case / "config.json", timeout=60)
print(run.stdout)

project = load_project(case)
frame = frames(case, project.config)[-1]
result = read_result(frame.path)
print(case, max(result.fields["temperature"]))
```

The expected peak temperature is 373.15 K.

`run_solver(config, solver=None, timeout=None)` runs the solver in the folder containing the JSON file and respects its `save` settings. It skips the GUI's study folder layout and saved Qt preferences. Read the log from `CompletedProcess.stdout` on success or `subprocess.CalledProcessError.stdout` if the solver exits with an error.

You can import the data modules without creating a `QApplication`. The `nonlocgui` package exposes `new_config`, `build_config`, `validate_config`, `build_study`, `Shape`, `generate_mesh`, `load_mesh`, `save_su2` and `MaterialCatalog.default()`.

<a id="tests"></a>

## Run tests and build the package

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m build
```

The build places a wheel and a source archive in `dist`. To check the installed package, run `python -m nonlocgui --version` from another directory. Use `python -m nonlocgui` to open the GUI.

Tests that run NonLocFEM are skipped unless you set `NONLOCFEM_SOLVER`. To check a solver build, set the variable and run `python -m pytest -q -m solver`. The tests use temporary copies of each project. They run all three demos in full and limit the transient examples from the solver documentation to two time steps.

## Source layout

The package lives in [src/nonlocgui](https://github.com/UncleRais/NonLocGUI/tree/main/src/nonlocgui).

| Directory | Contents |
|---|---|
| `core` | JSON model, validation, projects, parameter studies and example catalog |
| `geometry` | Shapes, Boolean operations, Gmsh, SU2 and MSH |
| `materials` | Reference catalog and personal materials |
| `solver` | Executable discovery, Python API and Qt run queue |
| `postprocessing` | CSV and VTK readers, profiles, plots and field maps |
| `widgets` | Shared controls, themes, editors and help viewer |
| `resources` | Built-in documentation, meshes, examples, math font and materials database |

[User guide and formulas](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/GUI.md#user-guide) · [Examples](https://github.com/UncleRais/NonLocGUI/tree/main/src/nonlocgui/resources/examples) · [Solver interface](solver.md) · [Windows packaging](release.md)
