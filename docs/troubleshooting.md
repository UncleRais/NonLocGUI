# Troubleshooting

## The application does not open

Open a terminal in the project folder so you can read any error messages. Run `.\windows_run.bat` on Windows or `bash linux_run.sh` on Linux and WSLg.

| Symptom | What to try |
|---|---|
| There is no `NonLocGUI.exe` | **Code → Download ZIP** gives you the source code. [Use the launcher](setup.md#source) or extract a portable Windows build. |
| Windows cannot find Python | Open a new PowerShell window and run `py -3.12 --version` or `python --version`. [Install Python 3.12 x64](setup.md#windows) if needed. |
| The launcher cannot create an environment or install packages | Check that you can write to the project folder and reach PyPI. On Ubuntu, install `venv` for the Python version you use. Then try again. |
| The script opens in an editor or reports `Permission denied` | Run `bash linux_run.sh`. To start it from a file manager, [allow execution](setup.md#linux). |
| Qt reports an `xcb`, `Wayland`, or `display` error | Check your graphical session and [Qt dependencies](https://doc.qt.io/qt-6/linux-requirements.html). If X11 is available in WSLg, try `QT_QPA_PLATFORM=xcb bash linux_run.sh`. |
| The system cannot find `libGLU.so.1` or `libasound.so.2` | Check the [GLU](https://packages.ubuntu.com/noble/libglu1-mesa) and [ALSA](https://packages.ubuntu.com/noble/libasound2t64) packages. The names depend on your [Ubuntu version](setup.md#linux). |

## The application opens but the calculation fails

1. Under **Run → Solver**, select the [executable for your platform](start.md#solver). If a different path appears, check the [launch options](solver.md#cli).
2. On Windows, check that you have the DLLs that came with the solver. On Linux, run `ls -l /path/to/NonLocFEM`. If you trust the build and it lacks execute permission, run `chmod +x /path/to/NonLocFEM`.
3. Choose a writable **Run directory** and try the [built-in example](start.md#example). The launcher's `--version` option only checks the GUI version.
4. If the example fails, open **Solver log** or read `0001/solver.log`. If the solver succeeds but no plot appears, check the filenames against the [expected results](solver.md#fields).

<a id="compatibility"></a>

## Solver compatibility

All three built-in examples passed with [NonLocFEM 1b5fc5f](https://github.com/VIXER13/nonlocal/tree/1b5fc5fa42dcacacbc922355f302cabe0a8c77b9) on Linux. That revision failed on two additional inputs from the configuration guide.

| Input | Observed solver behavior |
|---|---|
| `thermal_nonstationary_1d.json` | The solver writes the time steps and then reports an unknown analysis type. |
| `motion_2d.json` | The solver reports a missing `boundaries.Horizontal.kind` field for a mechanical boundary. |

Both inputs passed with a separate Windows development build of NonLocFEM. If you encounter either error, check your solver revision before changing the project.

## Run NonLocFEM directly

Copy the entire run folder to preserve relative mesh paths and protect the original results. In the copy, open a terminal in the `0001` folder containing `config.json`. A new run may overwrite results in that copy.

**Windows PowerShell**

```powershell
& "C:\repos\nonlocal\windows-build\NonLocFEM\NonLocFEM.exe" config.json
```

**WSL**

```bash
"/mnt/c/repos/nonlocal/build/NonLocFEM/NonLocFEM" config.json
```

Use the path to your own solver. If the error persists, check the NonLocFEM message and the JSON settings. If the direct run succeeds, check [output compatibility](solver.md#fields).

[Back to getting started](start.md)
