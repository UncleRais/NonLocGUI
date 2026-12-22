# Using NonLocFEM with NonLocGUI

[Select a solver in the GUI](start.md#solver) · [Run an example](start.md#example) · [Troubleshooting](troubleshooting.md)

<a id="cli"></a>

## Set the solver path from a terminal

Use `--solver` to select an executable for one session. Replace the sample paths with yours. You can also pass a JSON file or a run folder as the last argument to open a project without starting a calculation.

**Windows PowerShell**

```powershell
.\windows_run.bat --solver "..\nonlocal\windows-build\NonLocFEM\NonLocFEM.exe"
```

**Linux and WSLg**

```bash
bash linux_run.sh --solver "../nonlocal/build/NonLocFEM/NonLocFEM" "./src/nonlocgui/resources/examples/01-multilayer/config.json"
```

Set `NONLOCFEM_SOLVER` to reuse a solver across launches from the same terminal.

| Shell | Set the path | Clear the path |
|---|---|---|
| PowerShell | `$env:NONLOCFEM_SOLVER = "D:\Solvers\NonLocFEM.exe"` | `Remove-Item Env:NONLOCFEM_SOLVER` |
| Bash | `export NONLOCFEM_SOLVER="$HOME/repos/nonlocal/build/NonLocFEM/NonLocFEM"` | `unset NONLOCFEM_SOLVER` |

At startup, NonLocGUI checks `--solver`, `NONLOCFEM_SOLVER`, the saved path, the folder containing the packaged `NonLocGUI.exe`, and finally `PATH`, in that order. An invalid command-line or environment override stays visible in the **Solver** field. Correct the path or clear the override to resume automatic detection.

## Run files

NonLocGUI creates a timestamped folder for each run. A single calculation uses `0001`. A parameter study adds a numbered folder for each subsequent case.

```text
run/
├── mesh.su2           # shared 2D mesh
├── mesh.labels.json   # region and boundary names
├── 0001/
│   ├── config.json
│   ├── run.json       # case label and study flag
│   ├── solver.log
│   ├── solution.csv   # 1D results
│   └── solution.vtk   # 2D results
└── 0002/…
```

The GUI runs `NonLocFEM config.json` as a separate process in each case folder. The JSON defines the segments for 1D cases. For 2D cases, it references `../mesh.su2`. NonLocGUI converts imported MSH meshes to SU2.

The GUI sets `save.folder` to `"."` and uses `solution` as the output name. It sets `OMP_NUM_THREADS` to `4` if the variable is unset. NonLocGUI records the solver’s standard output and errors in `solver.log`. A successful run requires exit code 0 and the expected output files. The postprocessor reports errors when reading fields.

<a id="fields"></a>

## Result files

| Analysis | 1D | 2D |
|---|---|---|
| Stationary | `solution.csv` | `solution.vtk` |
| Transient | `0solution.csv`, `1solution.csv`, … | `0_solution.vtk`, `1_solution.vtk`, … |
| Harmonic | `solution_0.csv`, `solution_1.csv`, … | Unsupported |

When opening an existing project, the reader uses the name in `save.csv` or `save.vtk` if it differs from `solution`. A CSV file needs a header, an `x` coordinate column and field columns. The 2D reader accepts legacy ASCII VTK `UNSTRUCTURED_GRID` files with `POINT_DATA` containing scalars, vectors or tensors. NonLocGUI uses `run.json` and `*.labels.json` to restore study information and display names.

## Compatibility

See the [JSON reference in Russian](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/documents/config/config_structure.md) or **Help → Running the solver without the GUI → JSON configuration** for input fields. The file format has no version number, and the solver does not need to support `--version`. Older builds may reject `emissivity > 1`. In mechanics, use `youngs_modulus` in 1D and `young_modulus` in 2D.

Run the [integration tests](development.md#tests) when switching solver builds. They cover common cases. Check custom material laws and parameters separately.

<a id="materials"></a>

## Personal materials

| Platform | File in the user profile |
|---|---|
| Windows | `%APPDATA%\NonLocFEM\NonLocFEM GUI\personal_materials.json` |
| Linux and WSLg | `~/.local/share/NonLocFEM/NonLocFEM GUI/personal_materials.json` |

If set, `XDG_DATA_HOME` replaces `~/.local/share`. NonLocGUI shares this library with the previous GUI and stores its own settings, including the solver path, separately.
