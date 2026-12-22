"""Launch from a source checkout, bootstrapping only our private environment."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
ENVIRONMENT = ROOT / (".venv-win" if WINDOWS else ".venv-linux")
PYTHON = ENVIRONMENT / ("Scripts/python.exe" if WINDOWS else "bin/python")


def dependencies_ready():
    """Read the exact pins from the same file used by pip."""
    with (ROOT / "pyproject.toml").open("rb") as stream:
        dependencies = tomllib.load(stream)["project"]["dependencies"]
    for dependency in dependencies:
        name, separator, pin = dependency.partition("==")
        try:
            if not separator or version(name) != pin:
                return False
        except PackageNotFoundError:
            return False
    return True


def main():
    if dependencies_ready():
        sys.path.insert(0, str(ROOT / "src"))
        from nonlocgui.cli import main as launch
        return launch()

    # Do not install anything into the user's system Python or active environment.
    print(f"Preparing NonLocGUI in {ENVIRONMENT} ...", flush=True)
    if not PYTHON.is_file() or not (ENVIRONMENT / "pyvenv.cfg").is_file():
        subprocess.run([sys.executable, "-I", "-m", "venv", str(ENVIRONMENT)], check=True)
    subprocess.run(
        [str(PYTHON), "-I", "-m", "pip", "--require-virtualenv", "install", "-e", str(ROOT)], check=True,
    )
    return subprocess.call([str(PYTHON), "-I", "-m", "nonlocgui", *sys.argv[1:]])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"NonLocGUI: {error}", file=sys.stderr)
        sys.exit(1)
