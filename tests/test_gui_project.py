"""Open editable projects and saved results using the same project context."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nonlocgui.geometry.mesh import Mesh2D, save_su2
from nonlocgui.core.model import new_config
from nonlocgui.core.project import load_project
from nonlocgui.postprocessing.results import frames


class ProjectOpenTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def write_config(self, config, name="case.json"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        return path

    def write_frame(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return path

    def write_mesh(self, name="mesh.su2"):
        path = self.root / name
        save_su2(Mesh2D([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)], {"region": [0]}, {"edge": [(0, 1)]}), path)
        return path

    def test_open_json_loads_relative_outputs_without_changing_the_saved_run(self):
        config = new_config(1, "thermal", "time_dependent")
        config["save"].update(folder="frames", csv="heat")
        path = self.write_config(config)
        frame = self.write_frame("frames/10heat.csv")
        self.write_frame("10heat.csv")  # Ignore an adjacent file when save.folder has the intended result.
        project = load_project(path)

        self.assertIsNone(project.mesh)
        self.assertEqual(project.config, config)
        self.assertEqual(project.selected_folder, self.root)
        job, = project.jobs
        self.assertEqual(frames(job.folder, job.config)[0].path, frame)
        project.config["time"]["time_step"] = 123
        self.assertEqual(job.config, config)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), config)

    def test_open_2d_mesh_and_absolute_result_folder_preserves_group_assignments(self):
        path = self.write_mesh()
        contents = path.read_text(encoding="utf-8").replace("MARKER_TAG= region", "MARKER_TAG= plate body")
        path.write_text(contents, encoding="utf-8")
        self.write_config({"plate_body": "Пластина", "edge": "Нагрев"}, "mesh.labels.json")
        config = new_config(2, "thermal", "stationary")
        config["mesh"]["path"] = str(path)
        config["save"].update(folder=str(self.root / "absolute"), vtk="heat")
        config["materials"] = {"plate body": {"physical": {"conductivity": 2}}}
        config["boundaries"] = {"Нагрев": {"kind": "temperature", "temperature": 300}}
        frame = self.write_frame("absolute/heat.vtk")
        project = load_project(self.write_config(config))

        self.assertEqual(project.mesh.labels, {"plate_body": "Пластина", "edge": "Нагрев"})
        self.assertEqual(project.mesh.regions, {"plate_body": [0]})
        self.assertEqual(project.config["materials"], {"plate_body": config["materials"]["plate body"]})
        self.assertEqual(project.config["boundaries"], {"edge": config["boundaries"]["Нагрев"]})
        job, = project.jobs
        self.assertEqual(frames(job.folder, job.config)[0].path, frame)

    def test_series_root_and_individual_run_share_only_real_sibling_results(self):
        base = new_config(1, "mechanical", "time_harmonic")
        base["save"]["folder"] = "."
        for index, label in ((1, "First"), (2, "Second"), (3, "Pending"), (4, None)):
            config = {**base, "frequency": {"range": [index]}}
            run = f"study/{index:04d}"
            self.write_config(config, f"{run}/config.json")
            if label is not None:
                self.write_config({"label": label}, f"{run}/run.json")
            if index != 3:
                self.write_frame(f"{run}/solution_0.csv")
        # Failed-to-load siblings must not prevent opening the completed study.
        self.write_config({"task": {"dimension": 3}}, "study/0005/config.json")
        self.write_config({"label": "Invalid"}, "study/0005/run.json")

        file_project = load_project(self.root / "study/0001/config.json")
        self.assertTrue(file_project.study)
        self.assertEqual([run.label for run in file_project.jobs], ["First", "Second"])
        self.assertEqual(file_project.selected_folder, self.root / "study/0001")
        self.assertEqual(file_project.config["frequency"], {"range": [1]})

        directory_project = load_project(self.root / "study")
        self.assertTrue(directory_project.study)
        self.assertEqual(directory_project.selected_folder, self.root / "study/0002")
        self.assertEqual(directory_project.config["frequency"], {"range": [2]})

    def test_batch_kind_is_restored_even_with_one_result(self):
        config = new_config(1, "thermal", "stationary")
        config["save"]["folder"] = "."
        for name, metadata, expected in (
            ("study", {"label": "Only variant", "study": True}, True),
            ("single", {"label": "Single run", "study": False}, False),
            ("legacy", {"label": "001 · local_weight=0.5"}, True),
        ):
            with self.subTest(name=name):
                folder = f"{name}/0001"
                path = self.write_config(config, f"{folder}/config.json")
                self.write_config(metadata, f"{folder}/run.json")
                self.write_frame(f"{folder}/solution.csv")
                for source in (path, path.parent, path.parent.parent):
                    project = load_project(source)
                    self.assertEqual(project.study, expected)
                    self.assertEqual(len(project.jobs), 1)

    def test_standalone_solver_output_uses_its_dump_and_original_relative_mesh(self):
        mesh = self.write_mesh()
        config = new_config(2, "thermal", "stationary")
        config["mesh"]["path"] = "mesh.su2"
        config["save"].update(folder="out", config="exported")
        self.write_config(config, "out/exported.json")
        frame = self.write_frame("out/solution.vtk")

        project = load_project(self.root / "out")
        self.assertEqual(project.config["mesh"]["path"], str(mesh))
        self.assertEqual(project.config["save"]["folder"], "out")
        self.assertEqual(project.mesh.regions, {"region": [0]})
        job, = project.jobs
        self.assertEqual(frames(job.folder, job.config)[0].path, frame)

    def test_existing_vtk_can_be_opened_after_the_input_mesh_moves(self):
        config = new_config(2, "thermal", "stationary")
        config["mesh"]["path"] = "moved.su2"
        path = self.write_config(config)
        self.write_frame("results/solution.vtk")

        project = load_project(path)
        self.assertIsNone(project.mesh)
        self.assertEqual(project.selected_folder, self.root)

    def test_invalid_mode_or_editor_structure_fails_before_project_is_returned(self):
        with self.assertRaises(ValueError):
            load_project(self.write_config({"task": {"dimension": 3}}))
        config = new_config(1, "thermal", "stationary")
        config["materials"] = ["not a segment"]
        with self.assertRaises(ValueError):
            load_project(self.write_config(config))


if __name__ == "__main__":
    unittest.main()
