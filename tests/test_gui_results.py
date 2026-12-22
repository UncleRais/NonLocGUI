"""Regression coverage for the solver's CSV and legacy VTK result formats."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nonlocgui.core.model import new_config
from nonlocgui.postprocessing.results import Result, axis_range, color_range, frames, profile, read_result, result_ranges


class ResultFramesTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        (self.folder / "results").mkdir()

    def write_names(self, *names):
        for name in names:
            (self.folder / "results" / name).touch()

    def test_stationary_and_1d_time_match_solver_filenames(self):
        self.write_names("solution.csv", "solution.vtk", "2solution.csv", "10solution.csv", "2_solution.csv", "solver.log")
        stationary = new_config(1, "thermal", "stationary")
        self.assertEqual([f.path.name for f in frames(self.folder, stationary)], ["solution.csv"])
        transient = new_config(1, "thermal", "time_dependent")
        transient["time"].update(time_step=0.5, initial_time=9)
        found = frames(self.folder, transient)
        self.assertEqual([f.index for f in found], [2, 10])
        self.assertEqual([f.path.name for f in found], ["2solution.csv", "10solution.csv"])
        self.assertEqual([f.label for f in found], ["Шаг 2 · t = 1 с", "Шаг 10 · t = 5 с"])

    def test_2d_transient_honors_initial_time_and_vtk_prefix(self):
        self.write_names("0_solution.vtk", "5_solution.vtk", "5_solution.csv", "10solution.vtk")
        for physics in ("mechanical", "thermal"):
            with self.subTest(physics=physics):
                config = new_config(2, physics, "time_dependent")
                config["time"].update(time_step=0.25, initial_time=2)
                found = frames(self.folder, config)
                self.assertEqual([f.path.name for f in found], ["0_solution.vtk", "5_solution.vtk"])
                self.assertEqual([f.label for f in found], ["Шаг 0 · t = 2 с", "Шаг 5 · t = 3.25 с"])

    def test_harmonic_matches_suffix_and_solver_precedence(self):
        self.write_names("solution_0.csv", "solution_1.csv", "solution_2.csv", "2solution.csv")
        config = new_config(1, "mechanical", "time_harmonic")
        config["frequency"] = {"range": [1, 3, 5]}
        self.assertEqual([f.label for f in frames(self.folder, config)], ["1 Hz", "3 Hz", "5 Hz"])
        config["frequency"].update(units="KHz", min_value=2, max_value=4, number_of_points=2)
        self.assertEqual([f.label for f in frames(self.folder, config)], ["2 KHz", "3 KHz", "4 KHz"])


class ResultDataTest(unittest.TestCase):
    def test_color_range_keeps_constant_data_and_exact_automatic_limits(self):
        self.assertEqual(color_range((300, 300), (None, None)), (300, 300))
        self.assertEqual(color_range((300, 300), (250, None)), (250, 300))
        self.assertEqual(color_range((300, 300), (None, 350)), (300, 350))
        self.assertEqual(color_range((300, 330), (310, 320)), (310, 320))
        self.assertGreater(color_range((300, 330), (350, None))[1], 350)
        with self.assertRaises(ValueError):
            color_range((300, 330), (330, 300))

    def test_plot_axis_limits_can_override_either_end_independently(self):
        self.assertEqual(axis_range((0, 10), (None, None)), (0, 10))
        self.assertEqual(axis_range((0, 10), (2, None)), (2, 10))
        self.assertEqual(axis_range((0, 10), (None, 8)), (0, 8))
        self.assertEqual(axis_range((0, 10), (2, 8)), (2, 8))
        self.assertEqual(axis_range((0, 10), (20, None)), (20, 21))
        self.assertEqual(axis_range((0, 10), (None, -20)), (-21, -20))
        self.assertEqual(axis_range((0, 10), (None, 8), padding=0.04), (-0.4, 8))
        with self.assertRaises(ValueError):
            axis_range((0, 10), (8, 2))

    def test_ranges_cover_readable_frames_and_ignore_nonfinite_values(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            first = folder / "0solution.csv"
            last = folder / "5solution.csv"
            broken = folder / "10solution.csv"
            first.write_text("x,temperature,flux\n0,300,nan\n1,320,-8\n", encoding="utf-8")
            last.write_text("x,temperature,flux\n-0.1,290,inf\n1.5,310,6\n", encoding="utf-8")
            broken.write_text("x,temperature,flux\n0,299\n", encoding="utf-8")
            ranges = result_ranges((first, last, broken, folder / "15solution.csv"))
            with self.assertRaises(TypeError):
                read_result(broken)
        self.assertEqual(ranges, {"x": (-0.1, 1.5), "temperature": (290, 320), "flux": (-8, 6)})

    def test_1d_csv_has_nodal_coordinates_and_fields(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "solution.csv"
            path.write_text("x,temperature,flux\n0,300,-2\n0.5,301,-2\n", encoding="utf-8")
            result = read_result(path)
        self.assertEqual(result.points, [(0, 0), (0.5, 0)])
        self.assertEqual(result.cells, [])
        self.assertEqual(result.fields, {"temperature": [300, 301], "flux": [-2, -2]})

    def test_legacy_vtk_extracts_scalars_vectors_and_tensor_components(self):
        # NonLocFEM writes three vector components and symmetric 3x3 tensors, even in 2D.
        vtk = """# vtk DataFile Version 4.2
Data
ASCII
DATASET UNSTRUCTURED_GRID
POINTS 4 double
0 0 0
1 0 0
1 1 0
0 1 0
CELLS 1 5
4 0 1 2 3
CELL_TYPES 1
9
POINT_DATA 4
SCALARS temperature double 1
LOOKUP_TABLE default
100 200 300 400
VECTORS flux double
3 4 0
-5 12 0
0 0 0
0 -2 0
TENSORS stress double
1 2 0
2 3 0
0 0 0

4 5 0
5 6 0
0 0 0

7 8 0
8 9 0
0 0 0

10 11 0
11 12 0
0 0 0
"""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "solution.vtk"
            path.write_text(vtk, encoding="ascii")
            result = read_result(path)
        self.assertEqual(result.points, [(0, 0), (1, 0), (1, 1), (0, 1)])
        self.assertEqual(result.cells, [(0, 1, 2, 3)])
        self.assertEqual(result.fields, {
            "temperature": [100, 200, 300, 400],
            "flux_x": [3, -5, 0, 0], "flux_y": [4, 12, 0, -2], "flux_magnitude": [5, 13, 0, 2],
            "stress_xx": [1, 4, 7, 10], "stress_yy": [3, 6, 9, 12], "stress_xy": [2, 5, 8, 11],
        })

    def test_profile_interpolates_affine_field_and_preserves_mesh_gap(self):
        # The left square is a quad and the right square is split into two triangles.
        points = [(0, 0), (1, 0), (1, 1), (0, 1), (2, 0), (3, 0), (3, 1), (2, 1)]
        cells = [(0, 1, 2, 3), (4, 5, 6), (4, 6, 7)]
        result = Result(points, cells, {"temperature": [2 * x + y for x, y in points]})
        x, y = profile(result, "temperature", (0, 0.25), (3, 0.25), samples=6)
        self.assertEqual(x, [0, 0.5, 1, 1.5, 2, 2.5, 3])
        self.assertTrue(math.isnan(y[3]))
        self.assertEqual(y[:3] + y[4:], [0.25, 1.25, 2.25, 4.25, 5.25, 6.25])


if __name__ == "__main__":
    unittest.main()
