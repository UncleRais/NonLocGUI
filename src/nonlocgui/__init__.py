"""NonLocGUI — build projects and read NonLocFEM results without starting Qt."""

from nonlocgui.core.examples import load_examples
from nonlocgui.core.model import build_config, build_study, load_config, new_config, validate_config
from nonlocgui.core.project import load_project
from nonlocgui.geometry.mesh import Mesh2D, Shape, generate_mesh, load_mesh, save_su2
from nonlocgui.materials.material_catalog import MaterialCatalog
from nonlocgui.postprocessing.results import frames, read_result
from nonlocgui.solver.executable import find_solver, run_solver

__version__ = "0.1.0"

__all__ = [
    "MaterialCatalog", "Mesh2D", "Shape", "build_config", "build_study",
    "find_solver", "frames", "generate_mesh", "load_config", "load_examples", "load_mesh",
    "load_project", "new_config", "read_result", "run_solver", "save_su2",
    "validate_config",
]
