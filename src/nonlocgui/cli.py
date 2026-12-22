"""Console and desktop launchers share the same arguments."""

import argparse
from pathlib import Path

from nonlocgui import __version__


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocgui", description="NonLocGUI desktop application")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--solver", type=Path, help="NonLocFEM executable for this session")
    parser.add_argument("project", nargs="?", type=Path, help="JSON configuration or run directory to open")
    args = parser.parse_args(argv)

    from nonlocgui.app import main as launch

    return launch(solver=args.solver, project=args.project)
