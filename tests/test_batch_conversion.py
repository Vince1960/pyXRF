import tempfile
import unittest
from pathlib import Path

from pyXRF import parse_spt_float, read_spt_spectrum_for_conversion


def write_spt(path, comma=False, scientific=False):
    decimal = "," if comma else "."
    def number(value):
        text = f"{value:.12g}"
        if scientific:
            text = f"{value:.6E}"
        return text.replace(".", decimal)

    lines = ["header\n"] * 9
    lines += [f"{number(0.0)} {number(0.0)}\n", f"{number(4094.0)} {number(10.0)}\n"]
    lines += ["metadata\n"] * 5
    lines += [number(1.23e4 if scientific else 12.345) + "\n"] * 4095
    path.write_text("".join(lines), encoding="utf-8")


class BatchConversionParsingTests(unittest.TestCase):
    def test_shared_parser_accepts_both_decimal_conventions_and_exponents(self):
        self.assertEqual(parse_spt_float("12.345"), 12.345)
        self.assertEqual(parse_spt_float("12,345"), 12.345)
        self.assertEqual(parse_spt_float("1.23E+04"), 12300.0)
        self.assertEqual(parse_spt_float("1,23E+04"), 12300.0)

    def test_multiple_files_detect_decimal_convention_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            dot_file = Path(directory) / "dot.spt"
            comma_file = Path(directory) / "comma.spt"
            write_spt(dot_file)
            write_spt(comma_file, comma=True, scientific=True)

            x_dot, y_dot, _ = read_spt_spectrum_for_conversion(dot_file)
            x_comma, y_comma, _ = read_spt_spectrum_for_conversion(comma_file)

            self.assertEqual(y_dot[0], 12.345)
            self.assertEqual(y_comma[0], 12300.0)
            self.assertAlmostEqual(x_dot[-1], 10.0, places=10)
            self.assertAlmostEqual(x_comma[-1], 10.0, places=10)
            self.assertEqual(len(y_dot), 4095)
            self.assertEqual(len(y_comma), 4095)


if __name__ == "__main__":
    unittest.main()
