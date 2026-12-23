# Getting started with NonLocGUI

[Installation](setup.md) · [Connect the solver](#solver) · [First example](#example) · [Results](#results) · [More help](#trouble)

## Start the application

<a id="portable"></a>

**[Portable Windows build](setup.md#portable)** — extract the entire ZIP and open `NonLocGUI.exe`. You can prepare a project and inspect saved results before installing a solver.

<a id="source"></a>

**[Source code from GitHub](setup.md#source)** — use the launcher in the project folder. On the first run, wait for the dependencies to install.

- <a id="windows"></a>[Windows](setup.md#windows) — double-click `windows_run.bat`.
- <a id="linux"></a>[Linux or WSLg](setup.md#linux) — run `bash linux_run.sh`.

Click the button on the welcome screen. If the interface opens in Russian, select **English** from the first submenu of the second menu (**Settings → Language**). NonLocGUI remembers your choice.

<a id="solver"></a>

## Connect NonLocFEM

The [NonLocFEM solver](https://github.com/VIXER13/nonlocal) is a separate project. The NonLocGUI release does not include it. Use an existing build for your platform or build it from the [solver source](https://github.com/VIXER13/nonlocal/blob/master/README.md) (instructions in Russian).

- **Windows** requires a native `NonLocFEM.exe`. Keep any required DLLs with the executable. The upstream build instructions target Linux. A Linux binary built in WSL works with the Linux GUI only.
- **Linux and WSLg** use the Linux executable. Install the solver dependencies and run `make build` in the NonLocFEM source directory. The instructions are also available under **Help → Running the solver without the GUI → Building and running NonLocFEM**.

Open **Run → Solver → Browse…** and select the executable. NonLocGUI saves the path. If you move the executable, select it again. See [tested solver versions and known limitations](troubleshooting.md#compatibility).

| Where NonLocGUI runs | Example solver path |
|---|---|
| Windows | `C:\repos\nonlocal\windows-build\NonLocFEM\NonLocFEM.exe` |
| Linux | `~/repos/nonlocal/build/NonLocFEM/NonLocFEM` |
| WSLg | `/mnt/c/repos/nonlocal/build/NonLocFEM/NonLocFEM` |

<a id="example"></a>

## Check your first calculation

An example replaces the current project. To keep your changes, select **File → Save JSON and mesh…** first.

1. Choose **Examples → 1D Multilayer coating → Calculate**. The example already includes the mesh and materials.
2. In **Results**, check the temperature at each end of the coating. You should see 373.15 K at `x = 0` and 293.15 K at `x = 0.13 m`.

For your own project, work through **Setup → Mesh → Materials and BCs**. Select **Validate project**, then **Run → Solve**.

<a id="results"></a>

## Reopen a calculation

The solver log shows the run folder. By default, NonLocGUI saves runs under `NonLocFEM/runs` in your Documents folder. To change the location, use **Run → Run directory**.

- **File → Open run folder…** restores a single run or a parameter study. When moving a 2D run, copy the entire folder, including the mesh.
- **File → Open…** loads a JSON project and any results it finds without running the solver again.

<a id="trouble"></a>

## More help

- [Troubleshoot startup and solver errors](troubleshooting.md)
- [Install dependencies, choose a Python environment, or add a WSLg shortcut](setup.md)
- [Set launch options and check run files and output formats](solver.md)
- [Use the Python API, run tests, and explore the source tree](development.md)
- [Build and test a Windows release](release.md)

**Help → User guide** explains the panels and formula syntax. The [MIT license](../LICENSE) covers the original NonLocGUI code. See [Third-party notices](../THIRD_PARTY.md) for other components and data.
