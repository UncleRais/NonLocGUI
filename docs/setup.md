# Install NonLocGUI

[Portable Windows build](#portable) · [Get the source](#source) · [Windows](#windows) · [Linux and WSLg](#linux)

<a id="portable"></a>

## Portable Windows x64 build

1. On the [Releases page](https://github.com/UncleRais/NonLocGUI/releases), look for `NonLocGUI-<version>-windows-x64.zip` under **Assets**. GitHub's **Source code (zip)** contains the source files only.
2. Extract the entire ZIP into its own folder, such as `C:\Apps\NonLocGUI`. Open `NonLocGUI.exe` or `windows_run.bat`. You do not need to install Python or WSL.
3. To run calculations, [build NonLocFEM](https://github.com/VIXER13/nonlocal) separately for Windows and [select your `NonLocFEM.exe`](start.md#solver). The portable ZIP contains the GUI only.

To move the application, copy the whole folder, including `_internal`. NonLocGUI stores [results](start.md#results) and [personal materials](solver.md#materials) separately.

<a id="source"></a>

## Get the source code

On the [project page](https://github.com/UncleRais/NonLocGUI), choose **Code → Download ZIP** and extract the archive to a writable folder. If you have Git, you can clone the repository instead.

```bash
git clone https://github.com/UncleRais/NonLocGUI.git
cd NonLocGUI
```

Run the commands below from the folder containing `pyproject.toml`. The launchers look for Python 3.12 or later. We recommend 3.12 for a first installation. The initial download may take a few minutes. You can work offline as long as the required dependencies stay installed.

<a id="windows"></a>

## Run from source on Windows

Install [Python 3.12 x64](https://www.python.org/downloads/windows/). Include the Python launcher (`py`) or add Python to `PATH`. Double-click `windows_run.bat`. Windows runs the GUI directly without WSL.

To see startup messages, open PowerShell in the project folder and run these commands.

```powershell
.\windows_run.bat --version
.\windows_run.bat
```

<a id="linux"></a>

## Run on Linux or WSLg

You need Python 3.12 with `venv` and a graphical session. For WSL, check that [Linux GUI apps are supported](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps). The Windows folder `C:\repos\NonLocGUI` appears as `/mnt/c/repos/NonLocGUI` in WSL.

**Ubuntu 24.04** users can install the required [Python packages](https://packages.ubuntu.com/noble/python3-venv) and system libraries with the following commands.

```bash
sudo apt update
sudo apt install python3.12 python3.12-venv libglu1-mesa libasound2t64 libegl1 libnss3 libxcb-cursor0 libxkbcommon-x11-0
```

On **Ubuntu 22.04**, the ALSA package is called `libasound2`. Use a separate Python 3.12 installation with `venv` or an existing environment at `~/.venvs/nonlocfem-gui`. You can keep the system Python unchanged.

Start NonLocGUI from the project folder.

```bash
bash linux_run.sh
```

If you cloned the repository, you can also run `./linux_run.sh`. If extracting a ZIP removed the execute permission, run `chmod +x linux_run.sh` or allow execution in the file properties. In a file manager, choose **Run as a Program** if available.

<a id="environment"></a>

## How the launcher selects Python

The launcher picks the first compatible Python interpreter. If the installed packages do not match the versions in `pyproject.toml`, the launcher installs the dependencies in a dedicated project environment.

| Platform | Search order | Installation folder |
|---|---|---|
| Windows | `.venv-win`, `.venv`, active environment, `py`, `python` | `.venv-win` |
| Linux and WSLg | `.venv-linux`, `.venv-wsl`, `.venv`, `~/.venvs/nonlocgui`, `~/.venvs/nonlocfem-gui`, active environment, `python3.12`, `python3` | `.venv-linux` |

On WSLg, the launcher selects Wayland when available unless you have set `QT_QPA_PLATFORM`. To create a desktop shortcut, pass the path to a Python interpreter with `nonlocgui` installed. The shortcut stores the full interpreter path.

```bash
bash tools/install_wsl_desktop.sh .venv-linux/bin/python
```

[Connect NonLocFEM and run an example](start.md#solver) · [Troubleshooting](troubleshooting.md)
