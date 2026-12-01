import tempfile
import unittest
from pathlib import Path

from pyXRF import load_app_preferences, save_app_preferences


class ConfigurationTests(unittest.TestCase):

    def test_first_run_creates_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pyXRF.ini"

            self.assertFalse(path.exists())

            options, view = load_app_preferences(path)

            self.assertTrue(path.is_file())
            self.assertEqual(options.operator_name, "")
            self.assertEqual(options.tube_anode, "")
            self.assertEqual(options.tube_maximum_energy_kev, 0.0)
            self.assertEqual(options.last_spectrum_directory, "")
            self.assertEqual(view.scale, "Linear")

    def test_configuration_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pyXRF.ini"

            options, view = load_app_preferences(path)

            options.operator_name = "Test operator"
            options.tube_anode = "Rh"
            options.tube_maximum_energy_kev = 40.0
            view.grid_x = True
            view.scale = "Log"

            save_app_preferences(options, view, path)

            loaded_options, loaded_view = load_app_preferences(path)

            self.assertEqual(loaded_options.operator_name, "Test operator")
            self.assertEqual(loaded_options.tube_anode, "Rh")
            self.assertEqual(loaded_options.tube_maximum_energy_kev, 40.0)
            self.assertTrue(loaded_view.grid_x)
            self.assertEqual(loaded_view.scale, "Log")


if __name__ == "__main__":
    unittest.main()
