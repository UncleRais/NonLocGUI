# Build a portable Windows x64 release

Open PowerShell in the repository root. Use a clean virtual environment with Windows Python 3.12 x64, even if you start PowerShell from WSL. This keeps unrelated libraries out of the bundle. You do not need the solver source code.

## Prepare the build

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -e ".[dev,portable]"
& $python -m pip check
$env:NONLOCFEM_SOLVER = "D:\Solvers\NonLocFEM.exe"
& $python -m pytest -q
& $python -m build
```

Replace the example solver path with your own. If you have no solver, omit the `NONLOCFEM_SOLVER` line. The [solver tests](development.md#tests) will be skipped. The build creates a wheel and a source archive in `dist`.

## Create the ZIP files

Choose one command below. The default output directory is `dist\windows`. For repeat builds, use `-Output` to select a new or empty directory.

**GUI only**

```powershell
.\tools\package_windows_gui.ps1 -Python $python
```

**GUI and a second ZIP including the solver**

```powershell
.\tools\package_windows_gui.ps1 -Python $python -Output .\dist\release -Solver $env:NONLOCFEM_SOLVER
```

If NonLocFEM needs DLLs, pass their paths with `-SolverDlls`. Only the `with-solver` ZIP includes the solver and its DLLs. The base folder and ZIP contain Python, Qt WebEngine, Gmsh, help, documentation, examples, the materials database and licenses. Distribute the [entire bundle](setup.md#portable).

## Verify the release

1. Install the wheel in a clean environment. From a different folder, run `python -m nonlocgui --version` and `python -m nonlocgui`.
2. Extract the ZIP to a path containing spaces and Cyrillic characters. Start the GUI with both `NonLocGUI.exe` and `windows_run.bat`. Help, examples, the material library and the mesh editor should work without a solver.
3. [Connect the solver](start.md#solver) and run all three examples. Check temperature and heat flux in 1D. For the T-shaped domain, check stresses, displacements and a temperature rise of 0 to 120 K. The thermal protection example should reach about 426.07 K.
4. Choose **File → Open run folder…** and check the saved results and solver log.

If NonLocFEM changes its file formats, update the [solver interface documentation](solver.md) and the affected help pages, JSON files and meshes in `src/nonlocgui/resources`. Keep relative paths intact and test the installed package.

Before publishing, review the [third-party notices](../THIRD_PARTY.md), including source distribution for Gmsh and Qt, rights to imported materials and the terms for your NonLocFEM build. Keep personal settings, user materials, results, executables and `dist` out of Git.
