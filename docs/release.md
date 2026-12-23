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

## Create the Windows release ZIP

Use the GUI-only build for GitHub Releases. The solver path above is for the tests. The packaging script uses `dist\windows` by default. For repeat builds, use `-Output` to select a new or empty directory.

```powershell
.\tools\package_windows_gui.ps1 -Python $python
```

The [portable ZIP](setup.md#portable) includes Python, Qt WebEngine, Gmsh, help, illustrated documentation, examples, the materials database and licenses. The script writes a matching `.zip.sha256` file next to the ZIP. Check that the archive contains no solver executable or personal files.

## Verify the release

1. Install the wheel in a clean environment. From a different folder, run `python -m nonlocgui --version` and `python -m nonlocgui`.
2. Extract the ZIP to a path containing spaces and Cyrillic characters. Start the GUI with both `NonLocGUI.exe` and `windows_run.bat`. Help, examples, the material library and the mesh editor should work without a solver.
3. [Connect the solver](start.md#solver) and run all three examples. Check temperature and heat flux in 1D. For the T-shaped domain, check stresses, displacements and a temperature rise of 0 to 120 K. The thermal protection example should reach about 426.07 K.
4. Choose **File → Open run folder…** and check the saved results and solver log.

If NonLocFEM changes its file formats, update the [solver interface documentation](solver.md) and the affected help pages, JSON files and meshes in `src/nonlocgui/resources`. Keep relative paths intact and test the installed package.

## Publish on GitHub

1. Review the [third-party notices](../THIRD_PARTY.md) and make the corresponding sources available for the components you distribute. Keep personal settings, user materials, results, executables and `dist` out of Git.
2. Create a draft under [Releases](https://github.com/UncleRais/NonLocGUI/releases) using tag `v<version>` on the tested commit. Use the version from `src/nonlocgui/__init__.py`.
3. Attach `NonLocGUI-<version>-windows-x64.zip` and its SHA-256 checksum. Link to [NonLocFEM](https://github.com/VIXER13/nonlocal) and explain that users build the solver separately.
4. Check the asset names, version and links before publishing.
