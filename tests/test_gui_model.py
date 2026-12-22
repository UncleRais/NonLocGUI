import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nonlocgui.i18n import language, set_language
from nonlocgui.core.model import (
    FREQUENCY_FIELDS,
    MODES,
    TIME_FIELDS,
    auxiliary_fields,
    boundary_fields,
    build_config,
    build_study,
    load_config,
    material_fields,
    material_from_db,
    mode_label,
    model_fields,
    new_config,
    parse_value,
    validate_config,
)


class GuiModelTest(unittest.TestCase):
    def test_radiation_coefficient_accepts_nonnegative_values_without_an_upper_limit(self):
        for dimension in (1, 2):
            for kind in ("radiation", "combined"):
                config = new_config(dimension, "thermal", "stationary")
                boundary = "left" if dimension == 1 else "Boundary"
                if dimension == 2:
                    config["mesh"]["path"] = "mesh.su2"
                    config["materials"] = {"Region": {"physical": {"conductivity": 1}}}
                for value in (0, 0.5, 1, 1.01, 1e8):
                    with self.subTest(dimension=dimension, kind=kind, value=value):
                        config["boundaries"][boundary] = {"kind": kind, "emissivity": value}
                        self.assertEqual(validate_config(config), [])
                        self.assertEqual(build_config(config)["boundaries"][boundary]["emissivity"], value)
                for value in (-0.01, float("nan"), float("inf"), -float("inf"), True):
                    with self.subTest(dimension=dimension, kind=kind, invalid=value):
                        config["boundaries"][boundary]["emissivity"] = value
                        self.assertTrue(any("emissivity" in issue for issue in validate_config(config)))

    def test_language_switch_updates_field_labels_and_errors_not_config_keys(self):
        self.addCleanup(set_language, language())
        set_language("en")
        config = new_config(1, "thermal", "time_dependent")
        config["time"]["time_step"] = 0
        self.assertEqual(TIME_FIELDS[0].label, "Time step, s")
        self.assertEqual(mode_label(1, "thermal", "time_dependent"), "1D · Transient heat transfer")
        self.assertEqual(validate_config(config), ["time.time_step must be positive."])
        set_language("ru")
        self.assertEqual(TIME_FIELDS[0].label, "Шаг времени, с")
        self.assertEqual(validate_config(config), ["time.time_step должен быть положительным."])
        self.assertEqual(config["task"]["analysis_type"], "time_dependent")

    def test_defaults_follow_solver_instead_of_project_seeds(self):
        time = {field.key: field for field in TIME_FIELDS}
        self.assertIsNone(time["time_step"].default_hint({}))
        self.assertIsNone(time["steps_count"].default_hint({}))
        self.assertEqual(time["save_frequency"].default_hint({}), "1")
        self.assertEqual(time["initial_time"].default_hint({}), "0")
        self.assertIsNone(next(field for field in FREQUENCY_FIELDS if field.key == "units").default_hint({}))

        thermal = {field.key: field for field in material_fields(1, "thermal")}
        self.assertIsNone(thermal["conductivity"].default_hint({}))
        self.assertEqual(thermal["capacity"].default_hint({}), "1")
        self.assertEqual(thermal["density"].default_hint({}), "1")
        self.assertEqual(thermal["relaxation_time"].default_hint({}), "0")
        motion_density = next(field for field in material_fields(2, "mechanical", "time_dependent")
                              if field.key == "density")
        self.assertTrue(motion_density.required)
        self.assertIsNone(motion_density.default_hint({}))

        model = {field.key: field for field in model_fields(2)}
        self.assertEqual(model["influence"].default_hint({}), "polynomial")
        self.assertEqual(model["local_weight"].default_hint({}), "1")
        self.assertEqual(model["nonlocal_radius"].default_hint({}), "0")
        self.assertFalse(model["local_weight"].required or model["nonlocal_radius"].required)
        self.assertEqual(model["search_radius"].default_hint({"nonlocal_radius": [0.1, 0.2]}), "[0.1, 0.2]")
        self.assertEqual(model["n"].default_hint({}), "2")
        self.assertIsNone(model["n"].default_hint({"distance": "ellipse_with_rotation"}))
        self.assertEqual(model["q"].default_hint({}), "1")
        self.assertEqual(model["q"].default_hint({"influence": "exponential"}), "0.5")
        self.assertIsNone(model["q"].default_hint({"influence": "constant"}))

        combined = {field.key: field for field in boundary_fields(2, "thermal", "combined")}
        self.assertEqual(combined["heat_transfer"].default_hint({}), "0")
        self.assertEqual(combined["temperature"].default_hint({}), "0")
        self.assertIsNone(combined["temperature"].default_hint({"heat_transfer": 0}))
        self.assertIsNone(boundary_fields(1, "thermal", "temperature")[0].default_hint({}))

    def test_spatial_formulas_match_dimension_and_runtime_support(self):
        mechanical = new_config(1, "mechanical", "stationary")
        modulus = mechanical["materials"][0]["physical"]
        modulus["youngs_modulus"] = "x : 2e11 + 1e9*x"
        mechanical["auxiliary"] = {"right_part": "x : x + 3"}
        self.assertEqual(validate_config(mechanical), [])
        modulus["youngs_modulus"] = "x u : 2e11 + u"
        self.assertTrue(any("youngs_modulus" in issue for issue in validate_config(mechanical)))
        mechanical["auxiliary"]["right_part"] = "x^2"
        self.assertTrue(any("right_part" in issue for issue in validate_config(mechanical)))

        for analysis in ("stationary", "time_dependent"):
            with self.subTest(analysis=analysis):
                thermal = new_config(1, "thermal", analysis)
                physical = thermal["materials"][0]["physical"]
                physical["conductivity"] = "x : 1 + x"
                self.assertEqual(validate_config(thermal), [])
                physical["conductivity"] = "position : 1 + position"
                self.assertEqual(validate_config(thermal), [])
                physical["conductivity"] = "x u : 1 + u"
                thermal["boundaries"]["left"]["temperature"] = "x : 300 + x"
                errors = validate_config(thermal)
                self.assertTrue(any("conductivity" in issue for issue in errors))
                self.assertTrue(any("boundaries.left.temperature" in issue for issue in errors))

    def test_editor_adds_headers_for_current_dimension_even_with_unused_coordinate(self):
        one = next(field for field in material_fields(1, "thermal") if field.key == "conductivity")
        two = next(field for field in material_fields(2, "thermal") if field.key == "conductivity")
        self.assertEqual(one.formula_variables, ("x",))
        self.assertEqual(two.formula_variables, ("x", "y"))
        self.assertEqual(one.parse_editor_text("10 + x"), "x : 10 + x")
        self.assertEqual(two.parse_editor_text("10 + x"), "x y : 10 + x")
        self.assertEqual(two.parse_editor_text("10"), 10)
        self.assertEqual(two.parse_editor_text("[10, 12]"), [10, 12])
        self.assertEqual(two.parse_editor_text('["10 + x", "12 + y", 0]'),
                         ["x y : 10 + x", "x y : 12 + y", 0])

    def test_alias_display_uses_argument_positions_and_preserves_numeric_exponents(self):
        field = next(field for field in material_fields(2, "thermal") if field.key == "conductivity")
        original = ["e y : 1e2 + sin(e) - y", "y x : x - y"]
        text = field.editor_text(original)
        self.assertEqual(text, '["1e2 + sin(x) - y", "y - x"]')
        self.assertEqual(field.parse_editor_text(text, original), original)
        self.assertEqual(field.parse_editor_text('["2e2 + sin(x) - y", "y - x"]', original),
                         ["x y : 2e2 + sin(x) - y", original[1]])

    def test_unavailable_formula_arguments_are_rejected_after_implicit_header(self):
        config = new_config(1, "thermal", "stationary")
        field = next(field for field in material_fields(1, "thermal") if field.key == "conductivity")
        for unavailable in ("y", "z", "t", "u"):
            with self.subTest(variable=unavailable):
                config["materials"][0]["physical"]["conductivity"] = field.parse_editor_text(f"1 + {unavailable}")
                self.assertTrue(any("conductivity" in issue for issue in validate_config(config)))
        # A deliberately declared positional alias is interpreted as x by the CLI.
        config["materials"][0]["physical"]["conductivity"] = "t : 1 + t"
        self.assertEqual(validate_config(config), [])

    def test_2d_accepts_mixed_formula_arrays_and_checks_elastic_pair_rules(self):
        config = new_config(2, "thermomechanical", "stationary")
        config["mesh"]["path"] = "mesh.su2"
        physical = {
            "conductivity": ["x y : 10 + x", 12, 0],
            "young_modulus": ["x y : 2e11 + 1e9*x", 1.5e11],
            "poissons_ratio": ["x y : 0.3 + 0.01*x", None],
            "shear_modulus": "x y : 8e10 + x",
            "thermal_expansion": ["x y : 1.2e-5 + 1e-6*x", 1.2e-5],
        }
        config["materials"]["Body"] = {"physical": physical}
        config["thermal_boundaries"]["Left"] = {"kind": "temperature", "temperature": "x y : 300 + y"}
        config["mechanical_boundaries"]["Left"] = [{"displacement": "x, y : 0.001*x"}, None]
        config["auxiliary"] = {"right_part": "x y : x*y"}
        self.assertEqual(validate_config(config), [])

        physical["poissons_ratio"][1] = 0.3
        physical["thermal_expansion"] = "x y : 1.2e-5"
        config["thermal_boundaries"]["Left"]["temperature"] = "x y u : 300 + u"
        config["mechanical_boundaries"]["Left"][0]["displacement"] = "x y t : 0.001*t"
        errors = validate_config(config)
        self.assertTrue(any("null" in issue for issue in errors))
        self.assertTrue(any("thermal_expansion" in issue for issue in errors))
        self.assertTrue(any("thermal_boundaries.Left.temperature" in issue for issue in errors))
        self.assertTrue(any("mechanical_boundaries.Left" in issue for issue in errors))

    def test_units_for_heat_source_body_force_and_temperature_integral(self):
        self.addCleanup(set_language, language())
        set_language("en")
        heat_1d = {field.key: field for field in auxiliary_fields(1, "thermal", "stationary")}
        heat_2d = {field.key: field for field in auxiliary_fields(2, "thermal", "stationary")}
        mechanics = {field.key: field for field in auxiliary_fields(1, "mechanical", "stationary")}
        self.assertTrue(heat_1d["right_part"].label.endswith("W/m³"))
        self.assertTrue(mechanics["right_part"].label.endswith("N/m³"))
        self.assertTrue(heat_1d["energy"].label.endswith("K·m"))
        self.assertTrue(heat_2d["energy"].label.endswith("K·m²"))
        self.assertTrue(boundary_fields(1, "mechanical", "spring")[1].label.endswith("Pa/m"))

    def test_defaults_and_supported_1d_modes(self):
        for dimension, problem, analysis, _ in MODES:
            if dimension == 1:
                with self.subTest(problem=problem, analysis=analysis):
                    self.assertEqual([], validate_config(new_config(dimension, problem, analysis)))
        self.assertEqual(parse_value(".5"), 0.5)
        self.assertEqual(parse_value("inf"), "inf")
        self.assertEqual(parse_value("x : 2*x"), "x : 2*x")

    def test_materials_database_uses_solver_field_names(self):
        steel = {"youngs_modulus": 2e11, "poissons_ratio": 0.3, "density": 7800, "conductivity": 50}
        self.assertEqual(material_from_db(steel, 1, "mechanical"), {"youngs_modulus": 2e11, "density": 7800})
        self.assertEqual(material_from_db(steel, 2, "thermomechanical"), {
            "young_modulus": 2e11, "poissons_ratio": 0.3, "density": 7800, "conductivity": 50,
        })

    def test_legacy_configuration_import_and_solver_copy(self):
        with TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "project.json"
            mesh = directory / "test.su2"
            mesh.touch()
            config = new_config(2, "mechanical", "time_dependent")
            config["task"].pop("analysis_type")
            config["task"]["time_dependency"] = True
            config["mesh"]["path"] = mesh.name
            config["materials"]["Body"] = {
                "physical": {"youngs_modulus": 2, "poissons_ratio": 0.3, "density": 1},
                "extra": {"preserve": True},
            }
            config["boundaries"]["Support"] = [{"displacement": 0}, None]
            path.write_text(json.dumps(config), encoding="utf-8")

            loaded = load_config(path)
            self.assertEqual(loaded["mesh"]["path"], str(mesh.resolve()))
            self.assertEqual(loaded["task"]["analysis_type"], "time_dependent")
            self.assertNotIn("time_dependency", loaded["task"])
            self.assertEqual(loaded["materials"]["Body"]["physical"]["young_modulus"], 2)
            exported = build_config(loaded, save_folder=directory / "results",
                                    region_names=["Body"], boundary_names=["Support"])
            self.assertEqual(exported["materials"]["Body"]["extra"], {"preserve": True})
            self.assertEqual(exported["save"]["folder"], str(directory / "results"))
            self.assertEqual(loaded["save"]["folder"], "results")
            with self.assertRaisesRegex(ValueError, "Unassigned"):
                build_config(loaded, region_names=["Body", "Unassigned"])
            with self.assertRaisesRegex(ValueError, "Support"):
                build_config(loaded, boundary_names=["Other"])

    def test_study_reuses_mesh_and_changes_only_selected_physics(self):
        config = new_config(2, "thermomechanical", "stationary")
        config["materials"]["Body"] = {
            "physical": {"conductivity": 2, "young_modulus": 4, "poissons_ratio": 0.3},
            "model": {"local_weight": 0.4, "nonlocal_radius": [1, 2]},
        }
        cases = build_study(config, "Body", {
            "p1": [0.25, 0.5], "phi": ["constant", "polynomial"], "r1": [3], "r2": [4, 5],
        }, physics="thermal")
        self.assertEqual(len(cases), 8)
        self.assertEqual(cases[0].config["materials"]["Body"]["thermal_model"], {
            "local_weight": 0.25, "nonlocal_radius": [3, 4], "influence": "constant",
        })
        self.assertEqual(cases[-1].config["materials"]["Body"]["thermal_model"], {
            "local_weight": 0.5, "nonlocal_radius": [3, 5], "influence": "polynomial",
        })
        self.assertEqual(cases[0].config["materials"]["Body"]["model"], config["materials"]["Body"]["model"])
        self.assertNotIn("thermal_model", config["materials"]["Body"])
        self.assertEqual(cases[0].config["mesh"], config["mesh"])

    def test_1d_study_uses_existing_physics_override(self):
        config = new_config(1, "thermal", "stationary")
        material = config["materials"][0]
        material["thermal_model"] = {"local_weight": 1, "nonlocal_radius": 0}
        case, = build_study(config, 0, {"local_weight": [0.5], "r1": [0.2]})
        self.assertEqual(case.config["materials"][0]["thermal_model"], {
            "local_weight": 0.5, "nonlocal_radius": 0.2,
        })
        self.assertNotIn("model", case.config["materials"][0])
        with self.assertRaisesRegex(ValueError, "2D"):
            build_study(config, 0, {"r2": [0.2]})
        with self.assertRaisesRegex(ValueError, "положительным"):
            build_study(config, 0, {"local_weight": [0.5]})


if __name__ == "__main__":
    unittest.main()
