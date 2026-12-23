# NonLocGUI

NonLocGUI is a desktop interface for [NonLocFEM](https://github.com/VIXER13/nonlocal). Build meshes, assign materials and boundary conditions, and compare local and nonlocal solutions. The app supports heat transfer and mechanics in 1D and 2D, plus steady-state thermoelasticity in 2D.

[**Windows x64 releases**](https://github.com/UncleRais/NonLocGUI/releases) · [Run from source](docs/setup.md#source) · [Connect NonLocFEM](docs/start.md#solver)

[![NonLocGUI showing a steady-state temperature field from 300 to 500 K in a vented plate with a heated central bore](docs/images/vented-plate.png)](docs/images/vented-plate.png)

## Windows x64

Under **Assets** on the [Releases page](https://github.com/UncleRais/NonLocGUI/releases), download `NonLocGUI-<version>-windows-x64.zip`. Extract the entire ZIP and double-click `NonLocGUI.exe`. No Python installation or WSL is required.

**The solver is separate.** You can prepare projects and view saved results without it. To run calculations on Windows, build [NonLocFEM](https://github.com/VIXER13/nonlocal) separately and [select your `NonLocFEM.exe`](docs/start.md#solver).

## Run from source

[Download the source ZIP](https://github.com/UncleRais/NonLocGUI/archive/refs/heads/main.zip) and extract it. The launcher needs internet access to install dependencies on the first run.

| Platform | From the extracted folder |
|---|---|
| Windows | Install [Python 3.12 x64](https://www.python.org/downloads/windows/) and double-click `windows_run.bat`. |
| Linux or WSLg | Install [Python 3.12 with venv](docs/setup.md#linux) and run `bash linux_run.sh`. |

## Run your first example

To switch from Russian to English, dismiss the welcome screen and choose **Settings → Language → English** (second menu, first submenu).

1. Under **Run → Solver → Browse…**, select `NonLocFEM.exe` on Windows or `NonLocFEM` on Linux and WSLg.
2. Select **Examples → 1D Multilayer coating → Calculate**. Open **Results** to plot temperature or heat flux.

| Control arm mesh with the pivot sleeve selected | Rod temperature for six local weights |
|:---:|:---:|
| [![Triangular mesh of a control arm with the pivot sleeve highlighted in orange](docs/images/control-arm-mesh.png)](docs/images/control-arm-mesh.png) | [![Temperature along a rod for six values of the local weight, with the local solution dashed](docs/images/nonlocal-study.png)](docs/images/nonlocal-study.png) |

[Getting started](docs/start.md) · [Troubleshooting](docs/troubleshooting.md)
