# NonLocGUI

NonLocGUI is a desktop interface for [NonLocFEM](https://github.com/VIXER13/nonlocal). Build a mesh, assign materials and boundary conditions, and compare results across a range of nonlocal interaction radii.

It supports heat conduction and mechanics in 1D and 2D, plus steady-state thermoelasticity in 2D.

## Quick start

[Download the source ZIP](https://github.com/UncleRais/NonLocGUI/archive/refs/heads/main.zip) and extract it. The launcher needs internet access to install dependencies on the first run.

| Platform | From the extracted folder |
|---|---|
| Windows | Install [Python 3.12 x64](https://www.python.org/downloads/windows/) and double-click `windows_run.bat`. |
| Linux or WSLg | Install [Python 3.12 with venv](docs/setup.md#linux) and run `bash linux_run.sh`. |

**Already have a [portable Windows build](docs/setup.md#portable)?** Extract the whole archive and open `NonLocGUI.exe`. No Python installation or WSL is required.

To switch from Russian to English, dismiss the welcome screen and choose **Settings → Language → English** (second menu, first submenu).

## Run your first example

1. Under **Run → Solver → Browse…**, select the [NonLocFEM executable](docs/start.md#solver) if needed. Use `NonLocFEM.exe` on Windows or `NonLocFEM` on Linux and WSLg.
2. Select **Examples → 1D Multilayer coating → Calculate**. Open **Results** to plot temperature or heat flux.

You can set up projects and view saved results without a solver.

[Getting started](docs/start.md) · [Troubleshooting](docs/troubleshooting.md)
